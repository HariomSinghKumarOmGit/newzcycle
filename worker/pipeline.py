"""Main Cycled Pipeline: Scrape -> Extract Images -> AI Copy & Character -> Render -> Music Reel -> IG Publish -> Repeat."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ai_director import (
    download_image_as_data_uri,
    enrich_brief_for_edition,
    generate_character_asset,
    generate_post_brief,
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
from news_extractor import scrape_news_profile
from post_renderer import StudioRenderer, TEMPLATES
from supabase_store import SupabaseStore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("ignews.pipeline")


def _select_auto_template(picked: int, cycle_index: int) -> str:
    """Morning IST (05:00-10:59) opens with ZENNEWS Broadsheet; later hours use Regular/Tweet/Spotlight."""
    ist_now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    if 5 <= ist_now.hour < 11 and picked == 0:
        return "morning_zennews"
    later_cycle = ("regular_news", "tweet_news", "breaking_spotlight")
    return later_cycle[cycle_index % len(later_cycle)]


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
) -> dict[str, Any]:
    cfg = settings or get_settings()
    store = SupabaseStore(cfg)
    limit = posts_per_language or cfg.posts_per_cycle
    log.info("Starting cycle (supabase_enabled=%s, langs=%s, limit=%d, publish=%s)", store.enabled, languages, limit, publish)

    ledger_path = cfg.output_dir / ".processed_ids.json"
    local_processed = _load_local_ledger(ledger_path)

    run_started = datetime.now(timezone.utc).isoformat()
    run_id = store.start_pipeline_run(
        {
            "started_at": run_started,
            "languages": list(languages),
            "processed_count": 0,
            "error_count": 0,
            "status": "running",
            "details": {"template": template_mode, "publish": publish},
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
            results=results,
            errors=errors,
        )
    except Exception as exc:
        msg = f"Pipeline fatal error: {exc}"
        log.exception(msg)
        errors.append(msg)

    if not store.enabled:
        _save_local_ledger(ledger_path, local_processed)

    summary = {
        "started_at": run_started,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "processed_count": len(results),
        "error_count": len(errors),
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
            "status": "partial_error" if errors and results else ("failed" if errors else "success"),
            "details": {"errors": errors[:10]},
        },
    )
    store.cleanup_old_data(retention_days=2)
    return summary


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
    results: list[dict[str, Any]],
    errors: list[str],
) -> None:
    """Run scraping, AI generation, 9:16 rendering, and optional IG publishing per language."""
    with StudioRenderer() as renderer:
        for lang in languages:
            log.info("=== Starting cycle for language=%s ===", lang)
            try:
                cached_json = cfg.extracted_dir / f"news_{lang}_latest.json"
                if use_cached_json and cached_json.exists():
                    stories = json.loads(cached_json.read_text(encoding="utf-8"))
                    for st in stories:
                        st["language"] = lang
                    # Still enrich images if cached JSON predates image extraction
                    from news_extractor import enrich_story_images
                    enrich_story_images(stories, max_fetch=min(10, len(stories)))
                else:
                    stories = scrape_news_profile(language=lang, top_count=12)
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

            ig_creds = resolve_ig_credentials(lang, cfg, store) if publish else {}
            ig_token = (
                maybe_refresh_long_lived_token(ig_creds, cfg, store)
                if publish and ig_creds.get("access_token")
                else ""
            )

            picked = 0
            skipped = 0
            for idx, story in enumerate(stories):
                if picked >= limit:
                    break

                sid = str(story.get("story_id") or "")
                dedupe_key = f"{lang}:{sid}"
                if not sid:
                    continue
                if not force:
                    if store.enabled and store.is_story_processed(sid, lang):
                        skipped += 1
                        continue
                    if not store.enabled and dedupe_key in local_processed:
                        skipped += 1
                        continue

                try:
                    store.upsert_story(story)
                    brief = generate_post_brief(story, language=lang, settings=cfg)
                    brief = enrich_brief_for_edition(
                        brief, story, stories, language=lang, cycle_index=idx + picked
                    )
                    news_photo_uri = download_image_as_data_uri(str(story.get("image_url") or ""))
                    second_photo_uri = download_image_as_data_uri(str(brief.get("second_image_url") or ""))
                    char_uri, char_provider = generate_character_asset(
                        story,
                        brief,
                        cfg,
                        cache_dir=cfg.assets_dir / "characters",
                    )

                    is_carousel = carousel or template_mode in (
                        "carousel",
                        "style1_carousel",
                        "style2_carousel",
                        "magazine_carousel",
                        "classic_carousel",
                    )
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
                    tpl_override = (
                        template_mode
                        if template_mode in TEMPLATES
                        else _select_auto_template(picked, idx + picked)
                    )

                    if is_carousel:
                        carousel_slides = renderer.render_carousel_assets(
                            story=story,
                            brief=brief,
                            news_photo_uri=news_photo_uri,
                            character_uri=char_uri,
                            out_dir=cfg.output_dir / lang,
                            settings=cfg,
                            second_photo_uri=second_photo_uri,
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

                    caption_path = cfg.output_dir / lang / f"{lang}_{sid}_{render_out['template']}_caption.txt"
                    caption_path.write_text(
                        (
                            f"TEMPLATE: {render_out['template']} | PILLAR: {brief['pillar']} | AI: {brief.get('ai_provider', '')}\n"
                            f"SOURCE: {story.get('primary_source', '')} | SCORE: {story.get('psychology_score', '')}\n"
                            f"HEADLINE: {brief['headline_top']} // {brief['headline_highlight']}\n"
                            f"SUBHEADLINE: {brief['subheadline']}\n"
                            f"DEBATE CTA: {brief['debate_cta']}\n"
                            f"{'-' * 60}\n"
                            f"{brief['caption']}\n"
                        ),
                        encoding="utf-8",
                    )

                    reel_mp4_path = cfg.output_dir / lang / f"{lang}_{sid}_{render_out['template']}_reel.mp4"
                    reel_info = build_reel_mp4(
                        frame_png=render_out["reel_frame_png"],
                        music_dir=cfg.music_dir,
                        out_mp4=reel_mp4_path,
                        pillar=brief["pillar"],
                        cycle_index=idx + picked,
                        duration_seconds=cfg.reel_duration_seconds,
                    )

                    post_public_url = ""
                    reel_public_url = ""
                    carousel_public_urls: list[str] = []
                    temp_keys: list[str] = []
                    if store.enabled:
                        if is_carousel:
                            for s_idx, s_path in enumerate(render_out["carousel_slides"], start=1):
                                c_key = f"posts/{lang}/{sid}_carousel_{s_idx:02d}.png"
                                carousel_public_urls.append(store.upload_media(s_path, c_key, "image/png"))
                                temp_keys.append(c_key)
                            post_public_url = carousel_public_urls[0] if carousel_public_urls else ""
                        else:
                            post_key = f"posts/{lang}/{sid}_{render_out['template']}.png"
                            post_public_url = store.upload_media(render_out["post_png"], post_key, "image/png")
                            temp_keys.append(post_key)
                        reel_key = f"reels/{lang}/{sid}_{render_out['template']}.mp4"
                        reel_public_url = store.upload_media(reel_info["reel_mp4"], reel_key, "video/mp4")
                        temp_keys.append(reel_key)

                    ig_post_id = ""
                    ig_reel_id = ""
                    status = "generated"

                    if publish and ig_creds.get("ig_user_id") and ig_token and ig_creds.get("auto_publish", True):
                        if cfg.publish_mode in ("post", "reel_and_post"):
                            if is_carousel and len(carousel_public_urls) >= 2:
                                ig_post_id = publish_carousel_post(
                                    ig_creds["ig_user_id"],
                                    ig_token,
                                    carousel_public_urls,
                                    brief["caption"],
                                )
                            elif post_public_url:
                                ig_post_id = publish_image_post(
                                    ig_creds["ig_user_id"],
                                    ig_token,
                                    post_public_url,
                                    brief["caption"],
                                )
                        if cfg.publish_mode in ("reel", "reel_and_post") and reel_public_url:
                            ig_reel_id = publish_reel(
                                ig_creds["ig_user_id"],
                                ig_token,
                                reel_public_url,
                                brief["caption"],
                                audio_name=f"{cfg.brand_name} • {reel_info['music_track']}",
                                share_to_feed=True,
                            )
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
                        "source_image_url": story.get("image_url", ""),
                        "music_track": reel_info["music_track"],
                        "post_image_url": post_public_url or str(render_out["post_png"]),
                        "reel_video_url": reel_public_url or str(reel_info["reel_mp4"]),
                        "ig_post_media_id": ig_post_id,
                        "ig_reel_media_id": ig_reel_id,
                        "status": status,
                        "published_at": datetime.now(timezone.utc).isoformat() if status == "published" else None,
                    }
                    store.save_generated_post(record)
                    local_processed.add(dedupe_key)
                    results.append(record)
                    picked += 1
                    log.info(
                        "[%s] Processed %s (%s, char=%s, music=%s, status=%s)",
                        lang,
                        sid,
                        render_out["template"],
                        char_provider,
                        reel_info["music_track"],
                        status,
                    )
                except Exception as exc:
                    msg = f"[{lang}] Story {sid} failed: {exc}"
                    log.error(msg)
                    errors.append(msg)
            log.info("[%s] Cycle loop done: scraped=%d skipped=%d picked=%d", lang, len(stories), skipped, picked)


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
    args = parser.parse_args()

    pw, ph = (int(x) for x in args.size.split("x"))
    langs: tuple[str, ...] = ("en", "hi") if args.lang == "all" else (args.lang,)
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
    )
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))
    print(f"Generated {summary['processed_count']} post+reel bundle(s).")
    return 0 if summary["processed_count"] > 0 or summary["error_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
