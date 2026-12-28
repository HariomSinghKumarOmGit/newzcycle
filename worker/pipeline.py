"""Main Cycled Pipeline: Scrape -> Extract Images -> AI Copy & Character -> Render -> Music Reel -> IG Publish -> Repeat."""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

from ai_director import (
    _image_url_key,
    enrich_brief_for_edition,
    generate_post_brief,
    resolve_distinct_images,
    resolve_two_distinct_images,
)
from config import Settings, get_settings
from ig_publisher import (
    maybe_refresh_long_lived_token,
    publish_carousel_post,
    publish_image_post,
    publish_reel,
    resolve_ig_credentials,
)
from music_and_reel import build_reel_mp4
from news_extractor import (
    _story_tokens,
    classify_story_region,
    enrich_story_from_web_sources,
    scrape_news_profile,
)
from post_renderer import StudioRenderer, TEMPLATES
from news_intelligence import evaluate_story
from quality_control import run_post_qc
from reel_director import build_12s_multibeat_reel
from smart_scheduler import (
    DAILY_QUOTAS,
    MAX_RETRIES,
    get_scheduled_slot_id,
    is_quiet_hours,
    select_next_eligible_item,
)
from supabase_store import SupabaseStore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("ignews.pipeline")


def _now_local(cfg: Settings) -> datetime:
    try:
        return datetime.now(ZoneInfo(cfg.schedule_timezone))
    except Exception:
        return datetime.now(timezone(timedelta(hours=5, minutes=30)))


def _scheduled_slot(now_local: datetime, scheduled: bool, cfg: Settings) -> tuple[str, datetime]:
    """Map scheduled runs to spaced IST slots (e.g. every 2h 04..22) while absorbing small pre-slot jitter."""
    if not scheduled:
        return now_local.strftime("%Y-%m-%d-%H"), now_local
    return get_scheduled_slot_id(
        now_local,
        start_hour=cfg.schedule_start_hour,
        end_hour=cfg.schedule_end_hour,
        interval_hours=cfg.schedule_interval_hours,
    )


def _select_auto_template(
    picked: int,
    lang: str,
    now_local: datetime,
    cfg: Settings,
    state: dict[str, Any],
    story: dict[str, Any] | None = None,
    brief: dict[str, Any] | None = None,
    has_two_photos: bool = False,
) -> str:
    """Morning broadsheet at 7 AM; @thedearcrush-style viral cards for masala/drama; dark spotlight for hard news."""
    today_str = now_local.strftime("%Y-%m-%d")
    last_morning = state.get("last_morning_date") or {}
    if (
        cfg.morning_post_hour <= now_local.hour <= cfg.morning_post_hour + 1
        and picked == 0
        and last_morning.get(lang) != today_str
    ):
        return "morning_zennews"
    if brief and brief.get("is_comparison") and has_two_photos:
        return "viral_vs_split"
    if story and story.get("topic_bucket") == "masala":
        return "viral_tabloid"
    return "breaking_spotlight"


def _is_ig_fatal_error(exc: Exception) -> bool:
    low = str(exc).lower()
    return any(
        tok in low
        for tok in (
            "api access blocked",
            "oauthexception",
            "invalid oauth access token",
            "error_subcode",
            "application request limit",
            "rate limit",
        )
    )


def _normalize_title(title: str) -> str:
    cleaned = re.sub(r"\s*[-|]\s*(?:Times of India|Indian Express|NDTV|Aaj Tak|BBC.*|Hindustan Times|Amar Ujala|Dainik Jagran|Live Hindustan|News18).*$", "", title or "", flags=re.IGNORECASE)
    return re.sub(r"[^a-z0-9\u0900-\u097f\s]+", " ", cleaned.lower()).strip()


def _normalize_url(url: str | None) -> str:
    s = str(url or "").strip()
    if not s:
        return ""
    return s.split("?", 1)[0].split("#", 1)[0].rstrip("/").lower()


def _is_duplicate_title(title: str, seen_titles: list[str]) -> bool:
    norm = _normalize_title(title)
    if not norm:
        return False
    tokens = _story_tokens(norm) or set(norm.split())
    for prev in seen_titles:
        pnorm = _normalize_title(prev)
        if not pnorm:
            continue
        if norm == pnorm:
            return True
        ptokens = _story_tokens(pnorm) or set(pnorm.split())
        if tokens and ptokens:
            shared = len(tokens & ptokens)
            union = len(tokens | ptokens)
            min_len = min(len(tokens), len(ptokens))
            if (shared / max(union, 1)) >= 0.38 or shared >= 4 or (shared >= 3 and (shared / max(min_len, 1)) >= 0.55):
                return True
    return False


def _load_local_ledger(path: Path) -> set[str]:
    if not path.exists():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return set(data) if isinstance(data, list) else set()
    except Exception:
        return set()


def _save_local_ledger(path: Path, processed: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(processed)[-500:], indent=2), encoding="utf-8")


def _load_local_titles(path: Path) -> dict[str, list[str]]:
    if not path.exists():
        return {"en": [], "hi": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {"en": list(data.get("en", [])), "hi": list(data.get("hi", []))}
    except Exception:
        pass
    return {"en": [], "hi": []}


def _save_local_titles(path: Path, titles_by_lang: dict[str, list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    trimmed = {k: v[-100:] for k, v in titles_by_lang.items()}
    path.write_text(json.dumps(trimmed, indent=2, ensure_ascii=False), encoding="utf-8")


def _load_automation_state(cfg: Settings, store: SupabaseStore) -> dict[str, Any]:
    default_state: dict[str, Any] = {
        "shayari_index": 0,
        "last_morning_date": {},
        "last_shayari_advance_date": "",
        "music_index": 0,
        "consecutive_error_runs": 0,
        "last_error_notified_at": "",
        "last_run_at": "",
        "last_run_status": "",
        "last_scheduled_slot": "",
        "last_region": {},
        "recent_stories": {"en": [], "hi": []},
        "recent_images": {"en": [], "hi": []},
    }
    local_path = cfg.output_dir / ".automation_state.json"
    local_state: dict[str, Any] = {}
    if local_path.exists():
        try:
            loaded = json.loads(local_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                local_state = loaded
        except Exception:
            pass
    remote_state = store.get_automation_state() if store.enabled else {}
    merged = {**default_state, **local_state, **remote_state}
    for key in ("last_morning_date", "last_region", "recent_stories", "recent_images"):
        if not isinstance(merged.get(key), dict):
            merged[key] = {}
    return merged


def _save_automation_state(cfg: Settings, store: SupabaseStore, state: dict[str, Any]) -> None:
    local_path = cfg.output_dir / ".automation_state.json"
    local_path.parent.mkdir(parents=True, exist_ok=True)
    local_path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    if store.enabled:
        store.save_automation_state(state)


def _record_local_alert(cfg: Settings, alert: dict[str, Any]) -> None:
    alert_path = cfg.output_dir / ".alerts.json"
    alert_path.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, Any]] = []
    if alert_path.exists():
        try:
            data = json.loads(alert_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                existing = data
        except Exception:
            pass
    existing.insert(0, alert)
    alert_path.write_text(json.dumps(existing[:50], indent=2, ensure_ascii=False), encoding="utf-8")


def _dispatch_persistent_error_alert(
    cfg: Settings,
    store: SupabaseStore,
    state: dict[str, Any],
    errors: list[str],
    languages: tuple[str, ...],
) -> None:
    streak = int(state.get("consecutive_error_runs", 0))
    title = f"ZENNEWS Automation Alert: {streak} Consecutive Error Run(s)"
    preview = " | ".join(errors[:3])[:400]
    message = (
        f"Persistent pipeline errors detected across {streak} consecutive run(s). "
        f"Languages: {', '.join(languages)}. Latest errors: {preview}"
    )
    meta = {
        "languages": list(languages),
        "error_count": len(errors),
        "errors": errors[:10],
        "consecutive_error_runs": streak,
    }
    sent_count = store.notify_admin_and_assigned_users(
        title=title,
        message=message,
        severity="critical" if streak >= 3 else "error",
        language=languages[0] if len(languages) == 1 else None,
        consecutive_errors=streak,
        metadata=meta,
    )
    _record_local_alert(
        cfg,
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "title": title,
            "message": message,
            "sent_to_supabase_users": sent_count,
            "metadata": meta,
        },
    )
    if cfg.admin_alert_webhook_url:
        try:
            requests.post(
                cfg.admin_alert_webhook_url,
                json={"title": title, "message": message, **meta},
                timeout=10,
            )
        except Exception as exc:
            log.warning("Admin alert webhook failed: %s", exc)
    state["last_error_notified_at"] = datetime.now(timezone.utc).isoformat()


def run_cycle(
    languages: tuple[str, ...] = ("en", "hi"),
    posts_per_language: int | None = None,
    publish: bool = True,
    use_cached_json: bool = False,
    settings: Settings | None = None,
    post_size: tuple[int, int] = (1080, 1920),
    force: bool = False,
    template_mode: str = "auto",
    carousel: bool = False,
    carousel_style: str = "style1",
    scheduled: bool = False,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    store = SupabaseStore(cfg)
    limit = posts_per_language or cfg.posts_per_cycle
    log.info("Starting cycle (supabase_enabled=%s, langs=%s, limit=%d, publish=%s, scheduled=%s)", store.enabled, languages, limit, publish, scheduled)

    ledger_path = cfg.output_dir / ".processed_ids.json"
    titles_path = cfg.output_dir / ".processed_titles.json"
    local_processed = _load_local_ledger(ledger_path)
    local_titles = _load_local_titles(titles_path)
    state = _load_automation_state(cfg, store)
    now_local = _now_local(cfg)
    slot_id, effective_local = _scheduled_slot(now_local, scheduled, cfg)

    if scheduled and not force and (is_quiet_hours(effective_local) or state.get("last_scheduled_slot") == slot_id):
        skip_reason = "quiet_hours_12am_4am" if is_quiet_hours(effective_local) else "slot_already_completed"
        log.info("Skipping scheduled cycle (%s) for slot %s.", skip_reason, slot_id)
        now_iso = datetime.now(timezone.utc).isoformat()
        return {
            "started_at": now_iso,
            "finished_at": now_iso,
            "processed_count": 0,
            "error_count": 0,
            "skipped": True,
            "reason": skip_reason,
            "slot": slot_id,
            "consecutive_error_runs": state.get("consecutive_error_runs", 0),
            "shayari_index": state.get("shayari_index", 0),
            "music_index": state.get("music_index", 0),
            "errors": [],
            "results": [],
        }

    run_started = datetime.now(timezone.utc).isoformat()
    run_id = store.start_pipeline_run(
        {
            "started_at": run_started,
            "languages": list(languages),
            "processed_count": 0,
            "error_count": 0,
            "status": "running",
            "details": {"template": template_mode, "publish": publish, "scheduled": scheduled, "slot": slot_id, "local_hour": effective_local.hour},
        }
    )
    results: list[dict[str, Any]] = []
    errors: list[str] = []

    try:
        _execute_cycle_languages(
            cfg=cfg,
            store=store,
            languages=languages,
            limit=limit,
            publish=publish,
            use_cached_json=use_cached_json,
            post_size=post_size,
            force=force,
            template_mode=template_mode,
            carousel=carousel,
            carousel_style=carousel_style,
            local_processed=local_processed,
            local_titles=local_titles,
            state=state,
            now_local=effective_local,
            results=results,
            errors=errors,
            scheduled=scheduled,
        )
    except Exception as exc:
        msg = f"Pipeline fatal error: {exc}"
        log.exception(msg)
        errors.append(msg)

    if not store.enabled:
        _save_local_ledger(ledger_path, local_processed)
    _save_local_titles(titles_path, local_titles)

    queue_published_count = 0
    if scheduled and publish and store.enabled:
        try:
            from twitter_video_reel import ingest_twitter_reels_to_queue

            tw_counts = ingest_twitter_reels_to_queue(
                store,
                languages=languages,
                daily_target=DAILY_QUOTAS["twitter_reel"],
                cfg=cfg,
            )
            if any(tw_counts.values()):
                log.info("Enqueued Twitter/X branded reels: %s", tw_counts)
        except Exception as tw_exc:
            log.warning("Twitter/X reel ingestion skipped: %s", tw_exc)

        try:
            pub_res = publish_next_from_queue(languages=languages, now_local=now_local)
            queue_published_count = int(pub_res.get("published", 0))
            if queue_published_count > 0:
                log.info("Smart queue published %d item(s): %s", queue_published_count, pub_res.get("items"))
            elif pub_res.get("skipped"):
                log.info("Smart queue status: %s", pub_res["skipped"])
        except Exception as pub_exc:
            log.warning("Smart queue publish step failed: %s", pub_exc)

    published_count = sum(1 for r in results if r.get("status") == "published") + queue_published_count
    if errors and (len(results) == 0 or len(errors) >= 2 or (publish and published_count == 0 and not scheduled)):
        state["consecutive_error_runs"] = int(state.get("consecutive_error_runs", 0)) + 1
    elif len(results) > 0 and not errors:
        state["consecutive_error_runs"] = 0

    if scheduled and (len(results) > 0 or queue_published_count > 0):
        state["last_scheduled_slot"] = slot_id
    if publish and any(str(r.get("template_name") or "").startswith("carousel_") for r in results):
        state["last_carousel_date"] = effective_local.strftime("%Y-%m-%d")

    state["last_run_at"] = datetime.now(timezone.utc).isoformat()
    state["last_run_status"] = "partial_error" if errors and results else ("failed" if errors else "success")

    has_ig_auth_block = any(
        tok in " ".join(errors).lower()
        for tok in ("api access blocked", "oauthexception", "invalid oauth access token", "error_subcode")
    )
    if errors and (has_ig_auth_block or int(state.get("consecutive_error_runs", 0)) >= cfg.persistent_error_threshold):
        _dispatch_persistent_error_alert(cfg, store, state, errors, languages)

    _save_automation_state(cfg, store, state)

    summary = {
        "started_at": run_started,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "processed_count": len(results),
        "published_count": published_count,
        "error_count": len(errors),
        "consecutive_error_runs": state.get("consecutive_error_runs", 0),
        "shayari_index": state.get("shayari_index", 0),
        "music_index": state.get("music_index", 0),
        "errors": errors,
        "results": results,
    }
    store.update_pipeline_run(
        run_id,
        {
            "started_at": summary["started_at"],
            "finished_at": summary["finished_at"],
            "languages": list(languages),
            "processed_count": len(results),
            "error_count": len(errors),
            "status": state["last_run_status"],
            "details": {"errors": errors[:10], "consecutive_error_runs": state.get("consecutive_error_runs", 0)},
        },
    )
    store.cleanup_old_data(retention_days=2)
    return summary


def _build_region_targets(limit: int, lang: str, state: dict[str, Any]) -> list[str]:
    """Guarantee 1 Global + 1 India per hour when limit >= 2; alternate when limit == 1."""
    if limit <= 1:
        last_reg = str((state.get("last_region") or {}).get(lang) or "")
        return ["india" if last_reg == "global" else "global"]
    return ["global" if i % 2 == 0 else "india" for i in range(limit)]


_BUCKET_PATTERN = ("masala", "masala", "news", "masala", "news")


def _build_bucket_targets(limit: int, lang: str, state: dict[str, Any]) -> list[str]:
    """Rolling 60% masala/viral/drama + 40% big breaking news sequence per language."""
    cursors = state.setdefault("bucket_cursor", {})
    start = int(cursors.get(lang, 0) or 0)
    targets = [_BUCKET_PATTERN[(start + i) % len(_BUCKET_PATTERN)] for i in range(limit)]
    cursors[lang] = (start + limit) % len(_BUCKET_PATTERN)
    return targets


def _merge_used_images(
    lang: str,
    state: dict[str, Any],
    store: SupabaseStore,
    cycle_used_images: list[dict[str, str]],
) -> list[dict[str, str]]:
    fps: list[dict[str, str]] = []
    seen_keys: set[str] = set()
    for item in [
        *((state.get("recent_images") or {}).get(lang) or []),
        *cycle_used_images,
    ]:
        if isinstance(item, dict):
            uk = str(item.get("url_key") or "")
            fps.append(
                {
                    "url_key": uk,
                    "sha256": str(item.get("sha256") or ""),
                    "dhash": str(item.get("dhash") or ""),
                    "ahash": str(item.get("ahash") or ""),
                    "cdhash": str(item.get("cdhash") or ""),
                    "luma12": str(item.get("luma12") or ""),
                }
            )
            if uk:
                seen_keys.add(uk)
    if store.enabled:
        for raw_url in store.get_recent_used_image_urls(lang, limit=120):
            uk = _image_url_key(raw_url)
            if uk and uk not in seen_keys:
                seen_keys.add(uk)
                fps.append({"url_key": uk, "sha256": "", "dhash": ""})
    return fps


def _record_story_history(
    *,
    lang: str,
    sid: str,
    story_title: str,
    story_url: str,
    region: str,
    resolved_meta: list[dict[str, str]],
    state: dict[str, Any],
    seen_titles: list[str],
    seen_urls: set[str],
    seen_story_ids: set[str],
    local_titles: dict[str, list[str]],
    cycle_used_images: list[dict[str, str]],
) -> None:
    if sid:
        seen_story_ids.add(sid)
    norm_u = _normalize_url(story_url)
    if norm_u:
        seen_urls.add(norm_u)
    if story_title:
        seen_titles.append(story_title)
        local_titles.setdefault(lang, []).append(story_title)

    recent_st = state.setdefault("recent_stories", {}).setdefault(lang, [])
    recent_st.append(
        {
            "story_id": sid,
            "title": story_title,
            "url": norm_u,
            "region": region,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    )
    state["recent_stories"][lang] = recent_st[-150:]

    recent_im = state.setdefault("recent_images", {}).setdefault(lang, [])
    for fp in resolved_meta:
        recent_im.append(fp)
        cycle_used_images.append(fp)
    state["recent_images"][lang] = recent_im[-200:]
    state.setdefault("last_region", {})[lang] = region


def _execute_cycle_languages(
    *,
    cfg: Settings,
    store: SupabaseStore,
    languages: tuple[str, ...],
    limit: int,
    publish: bool,
    use_cached_json: bool,
    post_size: tuple[int, int],
    force: bool,
    template_mode: str,
    carousel: bool,
    carousel_style: str,
    local_processed: set[str],
    local_titles: dict[str, list[str]],
    state: dict[str, Any],
    now_local: datetime,
    results: list[dict[str, Any]],
    errors: list[str],
    scheduled: bool = False,
) -> None:
    """Run scraping, AI generation, 9:16 rendering, and optional IG publishing per language."""
    today_str = now_local.strftime("%Y-%m-%d")
    cycle_used_images: list[dict[str, str]] = []

    with StudioRenderer() as renderer:
        for lang in languages:
            log.info("=== Starting cycle for language=%s ===", lang)
            remaining_slots: dict[str, int] | None = None
            if scheduled and publish and not force and store.enabled and template_mode == "auto" and not carousel:
                day_start_iso = now_local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
                d_counts = store.get_daily_publish_counts(lang, day_start_iso)
                q_items = store.get_approved_queue(lang)
                q_reels = sum(1 for q in q_items if q.get("format") == "reel")
                q_posts = sum(1 for q in q_items if q.get("format") == "post")
                remaining_slots = {
                    "reel": max(0, DAILY_QUOTAS["reel"] - int(d_counts.get("reel", 0)) - q_reels),
                    "post": max(0, DAILY_QUOTAS["post"] - int(d_counts.get("post", 0)) - q_posts),
                }
                if remaining_slots["reel"] == 0 and remaining_slots["post"] == 0:
                    log.info("[%s] Daily reel/post quota & queue already full (%s); skipping extra generation.", lang, d_counts)
                    continue

            try:
                cached_json = cfg.extracted_dir / f"news_{lang}_latest.json"
                if use_cached_json and cached_json.exists():
                    stories = json.loads(cached_json.read_text(encoding="utf-8"))
                    for st in stories:
                        st["language"] = lang
                        st.setdefault("region", classify_story_region(st.get("title", ""), st.get("summary", "")))
                    from news_extractor import enrich_story_images
                    enrich_story_images(stories, max_fetch=min(12, len(stories)))
                else:
                    stories = scrape_news_profile(language=lang, top_count=30)
                    cfg.extracted_dir.mkdir(parents=True, exist_ok=True)
                    (cfg.extracted_dir / f"news_{lang}_latest.json").write_text(
                        json.dumps(stories, indent=2, ensure_ascii=False),
                        encoding="utf-8",
                    )
            except Exception as exc:
                msg = f"[{lang}] Scrape failed: {exc}"
                log.error(msg)
                errors.append(msg)
                continue

            if not stories:
                msg = f"[{lang}] Scraped 0 stories (RSS feeds unreachable or empty)"
                log.warning(msg)
                errors.append(msg)
                continue

            ig_creds = resolve_ig_credentials(lang, cfg, store) if publish else {}
            ig_token = (
                maybe_refresh_long_lived_token(ig_creds, cfg, store)
                if publish and ig_creds.get("access_token")
                else ""
            )
            recent_stories_48h = store.get_recent_stories_48h(lang) if store.enabled else []
            cat_weights = store.get_latest_category_weights(lang) if store.enabled else {}

            seen_titles: list[str] = list(local_titles.get(lang, []))
            seen_urls: set[str] = set()
            seen_story_ids: set[str] = set()
            for prev_row in (state.get("recent_stories") or {}).get(lang) or []:
                if isinstance(prev_row, dict):
                    if prev_row.get("title"):
                        seen_titles.append(str(prev_row["title"]))
                    if prev_row.get("url"):
                        seen_urls.add(_normalize_url(str(prev_row["url"])))
                    if prev_row.get("story_id"):
                        seen_story_ids.add(str(prev_row["story_id"]))
            if store.enabled:
                seen_titles.extend(store.get_recent_post_titles(lang, limit=120))

            target_regions = _build_region_targets(limit, lang, state)
            target_buckets = _build_bucket_targets(limit, lang, state)
            attempted_ids: set[str] = set()
            picked_ids: set[str] = set()
            picked = 0
            skipped = 0
            ig_blocked = False

            for slot_idx, target_region in enumerate(target_regions):
                target_bucket = target_buckets[slot_idx]
                if ig_blocked:
                    break
                if remaining_slots is not None and remaining_slots["reel"] == 0 and remaining_slots["post"] == 0:
                    break
                # Track formats chosen in this cycle so Posts & Reels get distinct stories
                if slot_idx == 0:
                    cycle_formats: list[str] = []
                # Partition eligible stories: match 60/40 topic bucket first (and region for 'news'), fallback second
                preferred_pool: list[tuple[int, dict[str, Any]]] = []
                fallback_pool: list[tuple[int, dict[str, Any]]] = []
                for idx, st in enumerate(stories):
                    sid = str(st.get("story_id") or "")
                    if not sid or sid in attempted_ids or sid in picked_ids:
                        continue
                    story_title = str(st.get("title") or "")
                    story_url = _normalize_url(st.get("url"))
                    dedupe_key = f"{lang}:{sid}"
                    if not force:
                        if sid in seen_story_ids or (story_url and story_url in seen_urls):
                            skipped += 1
                            continue
                        if store.enabled and store.is_story_processed(sid, lang):
                            skipped += 1
                            continue
                        if not store.enabled and dedupe_key in local_processed:
                            skipped += 1
                            continue
                        if _is_duplicate_title(story_title, seen_titles):
                            log.info("[%s] Skipping duplicate news headline: %s", lang, story_title[:80])
                            skipped += 1
                            continue
                    intel = evaluate_story(st, recent_stories_48h, language=lang)
                    st["normalized_title"] = intel.normalized_title
                    st["normalized_url"] = intel.normalized_url
                    st["entities"] = intel.entities
                    st["category"] = intel.category
                    st["relevance_score"] = intel.score
                    st["verification_status"] = intel.verification_status
                    st["_intel"] = {
                        "score": intel.score,
                        "weighted_score": round(intel.score * cat_weights.get(intel.category, 1.0), 2),
                        "category": intel.category,
                        "is_breaking": intel.is_breaking,
                        "decision": intel.decision,
                    }
                    if not force:
                        if intel.is_duplicate:
                            log.info("[%s] Skipping 48h duplicate (%s): %s", lang, intel.duplicate_reason, story_title[:80])
                            skipped += 1
                            continue
                        if intel.decision == "reject":
                            log.info(
                                "[%s] Skipping story (score=%d, verification=%s): %s",
                                lang,
                                intel.score,
                                intel.verification_status,
                                story_title[:80],
                            )
                            skipped += 1
                            continue
                    st_bucket = str(st.get("topic_bucket") or "news")
                    if st_bucket == target_bucket and (target_bucket == "masala" or st.get("region") == target_region):
                        preferred_pool.append((idx, st))
                    elif st_bucket == target_bucket:
                        preferred_pool.append((idx, st))
                    else:
                        fallback_pool.append((idx, st))

                # Fresh stories (<= 48h) and highest analytics-weighted intelligence scores first
                preferred_pool.sort(
                    key=lambda pair: (
                        float(pair[1].get("hours_old", 6.0)) > 48.0,
                        not bool((pair[1].get("_intel") or {}).get("is_breaking")),
                        -float((pair[1].get("_intel") or {}).get("weighted_score", 0)),
                        pair[0],
                    )
                )
                fallback_pool.sort(
                    key=lambda pair: (
                        float(pair[1].get("hours_old", 6.0)) > 48.0,
                        not bool((pair[1].get("_intel") or {}).get("is_breaking")),
                        -float((pair[1].get("_intel") or {}).get("weighted_score", 0)),
                        pair[0],
                    )
                )
                ordered_candidates = [*preferred_pool, *fallback_pool]
                if not ordered_candidates:
                    log.warning("[%s] No non-duplicate stories left for slot %d (%s)", lang, slot_idx + 1, target_region)
                    continue

                slot_done = False
                slot_attempts = 0
                for idx, story in ordered_candidates:
                    if slot_attempts >= 6:
                        break
                    slot_attempts += 1
                    sid = str(story.get("story_id") or "")
                    story_title = str(story.get("title") or "")
                    dedupe_key = f"{lang}:{sid}"
                    attempted_ids.add(sid)

                    try:
                        tpl_override = (
                            template_mode
                            if template_mode in TEMPLATES
                            else _select_auto_template(picked, lang, now_local, cfg, state, story=story)
                        )
                        is_carousel = carousel or template_mode in (
                            "carousel",
                            "style1_carousel",
                            "style2_carousel",
                            "magazine_carousel",
                            "classic_carousel",
                        )
                        intel_meta = story.get("_intel") or {}

                        # Assign ONE format per story so Post & Reel never share the same news or fire together
                        if cfg.publish_mode == "post":
                            assigned_format = "carousel" if is_carousel else "post"
                        elif cfg.publish_mode == "reel":
                            assigned_format = "reel"
                        else:
                            if is_carousel:
                                assigned_format = "carousel"
                            elif remaining_slots is not None:
                                if tpl_override == "morning_zennews" and remaining_slots["post"] > 0:
                                    assigned_format = "post"
                                elif remaining_slots["reel"] > 0 and (remaining_slots["post"] == 0 or "reel" not in cycle_formats or slot_idx % 2 == 0):
                                    assigned_format = "reel"
                                elif remaining_slots["post"] > 0:
                                    assigned_format = "post"
                                else:
                                    assigned_format = "reel"
                                # Keep template aligned if post quota is already full
                                if assigned_format == "reel" and tpl_override == "morning_zennews":
                                    tpl_override = "regular_news"
                            elif tpl_override == "morning_zennews":
                                assigned_format = "post"
                            elif "reel" not in cycle_formats and (intel_meta.get("is_breaking") or slot_idx % 2 == 0):
                                assigned_format = "reel"
                            elif "post" not in cycle_formats and "carousel" not in cycle_formats:
                                assigned_format = "post"
                            else:
                                assigned_format = "reel" if cycle_formats.count("reel") <= cycle_formats.count("post") else "post"

                        needs_two_photos = (assigned_format in ("post", "carousel")) and (
                            is_carousel or tpl_override in ("morning_zennews", "regular_news", "viral_vs_split")
                        )

                        shayari_idx = int(state.get("shayari_index", 0))
                        music_idx = int(state.get("music_index", 0))

                        enrich_story_from_web_sources(story, language=lang, max_sources=5)
                        brief = generate_post_brief(story, language=lang, settings=cfg)
                        brief = enrich_brief_for_edition(
                            brief,
                            story,
                            stories,
                            language=lang,
                            cycle_index=idx + picked,
                            shayari_index=shayari_idx,
                            data_dir=cfg.data_dir,
                            exclude_story_ids=picked_ids | attempted_ids,
                        )
                        if tpl_override == "morning_zennews" and brief.get("shayari_text"):
                            sh_line = f"{brief.get('shayari_label', 'SHAYARI')}: {brief['shayari_text']}"
                            if sh_line not in str(brief.get("caption") or ""):
                                brief["caption"] = f"{brief['caption']}\n\n{sh_line}".strip()

                        char_uri = ""
                        char_provider = "extracted-web-images"
                        used_fps = _merge_used_images(lang, state, store, cycle_used_images)
                        resolved_meta: list[dict[str, str]] = []
                        # Resolve up to 4 strictly unique real photos for carousels (ZERO reuse across slides!), 2 for singles/Reels
                        desired_photos = 4 if is_carousel else 2
                        photo_uris = resolve_distinct_images(
                            story,
                            brief,
                            stories,
                            max_photos=desired_photos,
                            char_uri=char_uri,
                            used_fingerprints=used_fps,
                            prefer_companion_for_second=(tpl_override == "morning_zennews"),
                            language=lang,
                            resolved_meta=resolved_meta,
                        )
                        news_photo_uri = photo_uris[0] if len(photo_uris) >= 1 else ""
                        second_photo_uri = photo_uris[1] if len(photo_uris) >= 2 else ""
                        extra_photo_uris = photo_uris[2:] if len(photo_uris) >= 3 else []

                        if not news_photo_uri:
                            log.warning("[%s] Skipping %s (%s): no real non-repeated photo found", lang, sid, story_title[:55])
                            continue
                        if template_mode not in TEMPLATES:
                            tpl_override = _select_auto_template(
                                picked,
                                lang,
                                now_local,
                                cfg,
                                state,
                                story=story,
                                brief=brief,
                                has_two_photos=bool(second_photo_uri),
                            )
                        if needs_two_photos and not second_photo_uri and slot_attempts < 4 and len(ordered_candidates) > slot_attempts:
                            log.info("[%s] Retrying next story for %s: only 1 distinct real photo found for %s", lang, target_region, sid)
                            continue

                        store.upsert_story(story)

                        if template_mode == "style1_carousel":
                            c_style = "style1"
                        elif template_mode == "style2_carousel":
                            c_style = "style2"
                        elif template_mode == "classic_carousel":
                            c_style = "classic"
                        elif template_mode == "magazine_carousel":
                            c_style = "magazine"
                        else:
                            c_style = carousel_style

                        if assigned_format == "reel":
                            # Keep clean, non-duplicated Reel caption (avoid duplicating headline/summary twice!)
                            reel_hook = str(brief.get("reel_hook_line") or "").strip()
                            existing_cap = str(brief.get("caption") or "").strip()
                            if reel_hook and reel_hook[:28].lower() not in existing_cap.lower():
                                brief["caption"] = f"🎬 {reel_hook}\n\n{existing_cap}".strip()

                            render_out = {
                                "template": f"reel_{tpl_override}",
                                "post_png": None,
                                "reel_frame_png": None,
                                "carousel_slides": [],
                            }
                            reel_mp4_path = cfg.output_dir / lang / f"{lang}_{sid}_{render_out['template']}_reel.mp4"
                            reel_info = build_12s_multibeat_reel(
                                out_mp4=reel_mp4_path,
                                brief=brief,
                                photo_path=None,
                                photo_uri=news_photo_uri,
                                photo2_uri=second_photo_uri,
                                renderer=renderer,
                                music_dir=cfg.music_dir,
                                category=str(intel_meta.get("category") or story.get("category") or "national_news"),
                                is_breaking=bool(intel_meta.get("is_breaking", False)),
                                language=lang,
                                brand_name=cfg.brand_name,
                                cycle_index=music_idx,
                            )
                            state["music_index"] = music_idx + 1
                        else:
                            if is_carousel:
                                carousel_slides = renderer.render_carousel_assets(
                                    story=story,
                                    brief=brief,
                                    news_photo_uri=news_photo_uri,
                                    character_uri=char_uri,
                                    out_dir=cfg.output_dir / lang,
                                    settings=cfg,
                                    second_photo_uri=second_photo_uri,
                                    extra_photo_uris=extra_photo_uris,
                                    cycle_index=idx + picked,
                                    slide_size=post_size,
                                    style=c_style,
                                )
                                render_out = {
                                    "template": f"carousel_{c_style}",
                                    "post_png": carousel_slides[0],
                                    "reel_frame_png": carousel_slides[0],
                                    "carousel_slides": carousel_slides,
                                }
                            else:
                                render_out = renderer.render_story_assets(
                                    story=story,
                                    brief=brief,
                                    news_photo_uri=news_photo_uri,
                                    character_uri=char_uri,
                                    cycle_index=idx + picked,
                                    out_dir=cfg.output_dir / lang,
                                    settings=cfg,
                                    post_size=post_size,
                                    template_override=tpl_override,
                                    second_photo_uri=second_photo_uri,
                                )
                            reel_info = {"reel_mp4": None, "music_track": ""}

                        caption_path = cfg.output_dir / lang / f"{lang}_{sid}_{render_out['template']}_caption.txt"
                        caption_path.write_text(
                            (
                                f"FORMAT: {assigned_format.upper()} | TEMPLATE: {render_out['template']} | REGION: {story.get('region', 'india')} | PILLAR: {brief['pillar']} | AI: {brief.get('ai_provider', '')}\n"
                                f"SOURCE: {story.get('primary_source', '')} | SCORE: {story.get('psychology_score', '')}\n"
                                f"HEADLINE: {brief['headline_top']} // {brief['headline_highlight']}\n"
                                f"SUBHEADLINE: {brief['subheadline']}\n"
                                f"DEBATE CTA: {brief['debate_cta']}\n"
                                f"{'-' * 60}\n"
                                f"{brief['caption']}\n"
                            ),
                            encoding="utf-8",
                        )

                        qc = run_post_qc(
                            story=story,
                            brief=brief,
                            post_png=render_out.get("post_png") if assigned_format != "reel" else None,
                            reel_mp4=reel_info.get("reel_mp4") if assigned_format == "reel" else None,
                            expected_size=post_size,
                            resolved_meta=resolved_meta,
                        )
                        if not qc.passed:
                            log.warning("[%s] QC failed (%s) for %s: %s", lang, qc.action, sid, qc.failures)
                            errors.append(f"[{lang}] QC failed ({qc.action}) for {sid}: {', '.join(qc.failures)}")
                            if store.enabled:
                                store.enqueue_post({
                                    "story_id": sid,
                                    "language": lang,
                                    "category": intel_meta.get("category", "national_news"),
                                    "score": int(intel_meta.get("score", 70)),
                                    "format": assigned_format,
                                    "status": "held" if qc.action == "hold" else "failed",
                                    "is_breaking": bool(intel_meta.get("is_breaking", False)),
                                    "last_error": ", ".join(qc.failures)[:400],
                                })
                            continue

                        post_public_url = ""
                        reel_public_url = ""
                        carousel_public_urls: list[str] = []
                        temp_keys: list[str] = []
                        if store.enabled:
                            if assigned_format == "carousel":
                                for s_idx, s_path in enumerate(render_out["carousel_slides"], start=1):
                                    c_key = f"posts/{lang}/{sid}_carousel_{s_idx:02d}.png"
                                    carousel_public_urls.append(store.upload_media(s_path, c_key, "image/png"))
                                    temp_keys.append(c_key)
                                post_public_url = carousel_public_urls[0] if carousel_public_urls else ""
                            elif assigned_format == "post":
                                post_key = f"posts/{lang}/{sid}_{render_out['template']}.png"
                                post_public_url = store.upload_media(render_out["post_png"], post_key, "image/png")
                                temp_keys.append(post_key)
                            elif assigned_format == "reel" and reel_info.get("reel_mp4"):
                                reel_key = f"reels/{lang}/{sid}_{render_out['template']}.mp4"
                                reel_public_url = store.upload_media(reel_info["reel_mp4"], reel_key, "video/mp4")
                                temp_keys.append(reel_key)

                        ig_post_id = ""
                        ig_reel_id = ""
                        status = "generated"
                        can_publish = bool(
                            publish
                            and ig_creds.get("ig_user_id")
                            and ig_token
                            and ig_creds.get("auto_publish", True)
                        )

                        if can_publish and scheduled and store.enabled:
                            base_payload = {
                                "caption": brief["caption"],
                                "audio_name": f"{cfg.brand_name} • {reel_info.get('music_track') or 'Original Audio'}",
                                "temp_keys": temp_keys,
                            }
                            if assigned_format == "carousel" and len(carousel_public_urls) >= 2:
                                store.enqueue_post({
                                    "story_id": sid,
                                    "language": lang,
                                    "category": intel_meta.get("category", "national_news"),
                                    "score": int(intel_meta.get("score", 70)),
                                    "format": "carousel",
                                    "status": "approved",
                                    "is_breaking": bool(intel_meta.get("is_breaking", False)),
                                    "priority": 10 if intel_meta.get("is_breaking") else 0,
                                    "payload": {
                                        **base_payload,
                                        "post_public_url": post_public_url,
                                        "carousel_public_urls": carousel_public_urls,
                                    },
                                })
                            elif assigned_format == "post" and post_public_url:
                                store.enqueue_post({
                                    "story_id": sid,
                                    "language": lang,
                                    "category": intel_meta.get("category", "national_news"),
                                    "score": int(intel_meta.get("score", 70)),
                                    "format": "post",
                                    "status": "approved",
                                    "is_breaking": bool(intel_meta.get("is_breaking", False)),
                                    "priority": 10 if intel_meta.get("is_breaking") else 0,
                                    "payload": {
                                        **base_payload,
                                        "post_public_url": post_public_url,
                                        "carousel_public_urls": [],
                                    },
                                })
                            elif assigned_format == "reel" and reel_public_url:
                                store.enqueue_post({
                                    "story_id": sid,
                                    "language": lang,
                                    "category": intel_meta.get("category", "national_news"),
                                    "score": int(intel_meta.get("score", 70)),
                                    "format": "reel",
                                    "status": "approved",
                                    "is_breaking": bool(intel_meta.get("is_breaking", False)),
                                    "priority": 10 if intel_meta.get("is_breaking") else 0,
                                    "payload": {
                                        **base_payload,
                                        "reel_public_url": reel_public_url,
                                    },
                                })
                            status = "generated"
                        elif can_publish:
                            if not store.enabled:
                                raise RuntimeError(
                                    "Cannot publish to Instagram: SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY "
                                    "are required to host temporary public media URLs."
                                )
                            if assigned_format == "carousel" and len(carousel_public_urls) >= 2:
                                ig_post_id = publish_carousel_post(
                                    ig_creds["ig_user_id"],
                                    ig_token,
                                    carousel_public_urls,
                                    brief["caption"],
                                )
                            elif assigned_format == "post" and post_public_url:
                                ig_post_id = publish_image_post(
                                    ig_creds["ig_user_id"],
                                    ig_token,
                                    post_public_url,
                                    brief["caption"],
                                )
                            elif assigned_format == "reel" and reel_public_url:
                                ig_reel_id = publish_reel(
                                    ig_creds["ig_user_id"],
                                    ig_token,
                                    reel_public_url,
                                    brief["caption"],
                                    audio_name=f"{cfg.brand_name} • {reel_info.get('music_track') or 'Original Audio'}",
                                    share_to_feed=True,
                                )
                            if not (ig_post_id or ig_reel_id):
                                raise RuntimeError("Instagram Graph API publish produced no media ID")
                            status = "published"
                            if cfg.cleanup_storage_after_publish and temp_keys:
                                store.delete_media(temp_keys)
                                post_public_url = ""
                                reel_public_url = ""

                        record = {
                            "story_id": sid,
                            "language": lang,
                            "template_name": render_out["template"],
                            "pillar": brief["pillar"],
                            "kicker": brief["kicker"],
                            "headline_top": brief["headline_top"],
                            "headline_highlight": brief["headline_highlight"],
                            "subheadline": brief["subheadline"],
                            "debate_cta": brief["debate_cta"],
                            "caption": brief["caption"],
                            "ai_provider": brief.get("ai_provider", ""),
                            "character_provider": char_provider,
                            "source_image_url": (resolved_meta[0].get("url") if resolved_meta and resolved_meta[0].get("url") else story.get("image_url", "")),
                            "music_track": reel_info.get("music_track", ""),
                            "post_image_url": post_public_url or (str(render_out["post_png"]) if render_out.get("post_png") else ""),
                            "reel_video_url": reel_public_url or (str(reel_info["reel_mp4"]) if reel_info.get("reel_mp4") else ""),
                            "ig_post_media_id": ig_post_id,
                            "ig_reel_media_id": ig_reel_id,
                            "status": status,
                            "published_at": datetime.now(timezone.utc).isoformat() if status == "published" else None,
                        }
                        cycle_formats.append(assigned_format)
                        if remaining_slots is not None and assigned_format in remaining_slots:
                            remaining_slots[assigned_format] = max(0, remaining_slots[assigned_format] - 1)
                        store.save_generated_post(record)
                        if not can_publish or status == "published":
                            local_processed.add(dedupe_key)
                        _record_story_history(
                            lang=lang,
                            sid=sid,
                            story_title=story_title,
                            story_url=str(story.get("url") or ""),
                            region=str(story.get("region") or target_region),
                            resolved_meta=resolved_meta,
                            state=state,
                            seen_titles=seen_titles,
                            seen_urls=seen_urls,
                            seen_story_ids=seen_story_ids,
                            local_titles=local_titles,
                            cycle_used_images=cycle_used_images,
                        )
                        picked_ids.add(sid)
                        if render_out["template"] == "morning_zennews":
                            state.setdefault("last_morning_date", {})[lang] = today_str
                            if state.get("last_shayari_advance_date") != today_str:
                                state["last_shayari_advance_date"] = today_str
                                state["shayari_index"] = shayari_idx + 1
                        results.append(record)
                        picked += 1
                        slot_done = True
                        log.info(
                            "[%s] Processed %s (region=%s, tpl=%s, photos=%d, music=%s, status=%s)",
                            lang,
                            sid,
                            story.get("region", target_region),
                            render_out["template"],
                            len(resolved_meta),
                            reel_info["music_track"],
                            status,
                        )
                        break
                    except Exception as exc:
                        msg = f"[{lang}] Story {sid} failed: {exc}"
                        log.error(msg)
                        errors.append(msg)
                        if _is_ig_fatal_error(exc):
                            log.error("[%s] Instagram API blocked/throttled; stopping retries for this cycle.", lang)
                            ig_blocked = True
                            break

                if not slot_done:
                    log.warning("[%s] Could not fill slot %d (%s)", lang, slot_idx + 1, target_region)

            log.info("[%s] Cycle loop done: scraped=%d skipped=%d picked=%d", lang, len(stories), skipped, picked)


def publish_next_from_queue(
    languages: tuple[str, ...] = ("en", "hi"),
    now_local: datetime | None = None,
    format_filter: str | None = None,
) -> dict[str, Any]:
    """Publish at most one eligible queued item per language using Smart Scheduler rules."""
    cfg = get_settings()
    store = SupabaseStore(cfg)
    if not store.enabled:
        return {"published": 0, "reason": "supabase_disabled"}

    now = now_local or _now_local(cfg)
    if is_quiet_hours(now):
        return {"published": 0, "reason": "quiet_hours_12am_4am"}

    day_start_local = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_start_utc_iso = day_start_local.astimezone(timezone.utc).isoformat()

    published_items: list[dict[str, Any]] = []
    skipped_reasons: dict[str, str] = {}

    for lang in languages:
        queue_items = store.get_approved_queue(lang)
        daily_counts = store.get_daily_publish_counts(lang, day_start_utc_iso)
        last_pub, last_fmt = store.get_last_published_info(lang)
        decision = select_next_eligible_item(
            queue_items,
            daily_counts,
            last_pub,
            now,
            last_published_format=last_fmt,
            format_filter=format_filter,
        )
        if not decision.eligible or not decision.item:
            skipped_reasons[lang] = decision.reason
            continue

        item = decision.item
        queue_id = str(item["id"])
        if not store.reserve_queue_item(queue_id):
            skipped_reasons[lang] = "reservation_conflict"
            continue

        ig_creds = resolve_ig_credentials(lang, cfg, store)
        ig_token = maybe_refresh_long_lived_token(ig_creds, cfg, store) if ig_creds.get("access_token") else ""
        if not (ig_creds.get("ig_user_id") and ig_token and ig_creds.get("auto_publish", True)):
            store.mark_queue_failed(queue_id, "IG credentials missing or auto_publish disabled", int(item.get("retry_count") or 0), MAX_RETRIES)
            skipped_reasons[lang] = "ig_creds_unavailable"
            continue

        payload = item.get("payload") or {}
        fmt = str(item.get("format") or "post")
        caption = str(payload.get("caption") or "")
        retries = int(item.get("retry_count") or 0)

        try:
            ig_media_id = ""
            if fmt in ("reel", "twitter_reel") and payload.get("reel_public_url"):
                ig_media_id = publish_reel(
                    ig_creds["ig_user_id"],
                    ig_token,
                    str(payload["reel_public_url"]),
                    caption,
                    audio_name=str(payload.get("audio_name") or f"{cfg.brand_name} • Original Audio"),
                    share_to_feed=True,
                )
            elif fmt == "carousel" and len(payload.get("carousel_public_urls") or []) >= 2:
                ig_media_id = publish_carousel_post(
                    ig_creds["ig_user_id"],
                    ig_token,
                    list(payload["carousel_public_urls"]),
                    caption,
                )
            elif payload.get("post_public_url"):
                ig_media_id = publish_image_post(
                    ig_creds["ig_user_id"],
                    ig_token,
                    str(payload["post_public_url"]),
                    caption,
                )
            else:
                raise RuntimeError(f"Missing media URL in queue payload for format={fmt}")

            if not ig_media_id:
                raise RuntimeError("Instagram Graph API returned empty media ID")

            store.mark_queue_published(
                queue_id,
                ig_media_id,
                story_id=str(item.get("story_id") or ""),
                language=lang,
                fmt=fmt,
            )
            if cfg.cleanup_storage_after_publish and payload.get("temp_keys"):
                store.delete_media(list(payload["temp_keys"]))

            published_items.append({"language": lang, "story_id": item.get("story_id"), "format": fmt, "ig_media_id": ig_media_id})
            log.info("[%s] Smart scheduler published %s (%s) -> ig_media_id=%s", lang, item.get("story_id"), fmt, ig_media_id)
        except Exception as exc:
            store.mark_queue_failed(queue_id, str(exc), retries, MAX_RETRIES)
            skipped_reasons[lang] = f"publish_error: {exc}"
            log.error("[%s] Smart scheduler failed %s (%s): %s", lang, item.get("story_id"), fmt, exc)

    return {"published": len(published_items), "items": published_items, "skipped": skipped_reasons}


def run_twitter_reel_cycle(
    languages: tuple[str, ...] = ("en", "hi"),
    publish: bool = True,
    settings: Settings | None = None,
    now_local: datetime | None = None,
) -> dict[str, Any]:
    """Ingest native-audio Twitter/X reels up to DAILY_QUOTAS['twitter_reel'] (10/day) and publish 1 per lang."""
    cfg = settings or get_settings()
    store = SupabaseStore(cfg)
    if not store.enabled:
        return {"enqueued": {}, "published": 0, "reason": "supabase_disabled"}

    enqueued: dict[str, int] = {}
    try:
        from twitter_video_reel import ingest_twitter_reels_to_queue

        enqueued = ingest_twitter_reels_to_queue(
            store,
            languages=languages,
            daily_target=DAILY_QUOTAS["twitter_reel"],
            cfg=cfg,
        )
        if any(enqueued.values()):
            log.info("Twitter-only cycle enqueued native-audio reels: %s", enqueued)
    except Exception as exc:
        log.warning("Twitter-only ingestion error: %s", exc)

    pub_res: dict[str, Any] = {"published": 0, "items": [], "skipped": {}}
    if publish:
        pub_res = publish_next_from_queue(
            languages=languages,
            now_local=now_local,
            format_filter="twitter_reel",
        )
    return {"enqueued": enqueued, **pub_res}


def main() -> int:
    parser = argparse.ArgumentParser(description="IGnews Automator Cycled Cloud Pipeline")
    parser.add_argument("--lang", default="all", choices=("all", "en", "hi"), help="Language profile to run")
    parser.add_argument("--count", type=int, default=2, help="Posts per language per cycle")
    parser.add_argument("--no-publish", action="store_true", help="Generate posts & Reels locally without IG Graph API upload")
    parser.add_argument("--cached", action="store_true", help="Use cached extracted_news JSON instead of scraping fresh RSS")
    parser.add_argument("--size", default="1080x1920", choices=("1080x1920", "1080x1350", "1080x1080"), help="Feed post dimensions (default 9:16)")
    parser.add_argument("--template", default="auto", choices=("auto", "carousel", "style1_carousel", "style2_carousel", "magazine_carousel", "classic_carousel", *TEMPLATES), help="Force specific template or carousel mode")
    parser.add_argument("--carousel", action="store_true", help="Generate multi-slide 9:16 carousel per story")
    parser.add_argument("--carousel-style", default="style1", choices=("style1", "style2", "magazine", "classic"), help="Carousel style (default style1 6-slide magazine)")
    parser.add_argument("--force", action="store_true", help="Re-render stories even if already processed")
    parser.add_argument("--scheduled", action="store_true", help="Mark as spaced Smart Scheduler run and deduplicate per IST slot")
    parser.add_argument("--twitter-only", action="store_true", help="Ingest up to DAILY_QUOTAS['twitter_reel'] (10/day) native-audio X reels and publish 1 per lang")
    args = parser.parse_args()

    pw, ph = (int(x) for x in args.size.split("x"))
    langs: tuple[str, ...] = ("en", "hi") if args.lang == "all" else (args.lang,)
    if args.twitter_only:
        tw_summary = run_twitter_reel_cycle(languages=langs, publish=not args.no_publish)
        print(json.dumps(tw_summary, indent=2))
        print(f"Twitter-only cycle enqueued={tw_summary.get('enqueued')} published={tw_summary.get('published', 0)}.")
        return 0
    summary = run_cycle(
        languages=langs,
        posts_per_language=args.count,
        publish=not args.no_publish,
        use_cached_json=args.cached,
        post_size=(pw, ph),
        force=args.force,
        template_mode=args.template,
        carousel=args.carousel,
        carousel_style=args.carousel_style,
        scheduled=args.scheduled,
    )
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))
    print(f"Generated {summary['processed_count']} post+reel bundle(s) ({summary.get('published_count', 0)} published).")
    if not args.no_publish and summary["error_count"] > 0 and summary.get("published_count", 0) == 0:
        return 1
    return 0 if summary["processed_count"] > 0 or summary["error_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
