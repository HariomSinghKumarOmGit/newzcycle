"""FastAPI Worker Server for Cloud Webhooks & Local ZENNEWS Studio."""

from __future__ import annotations

import hmac
import logging
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from config import Settings, get_settings
from music_and_reel import ensure_music_bank
from news_extractor import scrape_news_profile
from analytics_engine import sync_analytics_for_recent_posts
from pipeline import _load_automation_state, publish_next_from_queue, run_cycle, run_twitter_reel_cycle
from smart_scheduler import DAILY_QUOTAS, get_scheduled_slot_id, is_quiet_hours, is_scheduled_slot_hour, is_twitter_slot_hour
from twitter_video_reel import generate_local_twitter_reel_previews, ingest_twitter_reels_to_queue
from post_renderer import TEMPLATES
from supabase_store import SupabaseStore

log = logging.getLogger("ignews.server")

_run_lock = threading.Lock()
_scheduler_stop = threading.Event()
_scheduler_thread: threading.Thread | None = None
_scheduler_status: dict[str, Any] = {
    "enabled": False,
    "last_slot": "",
    "last_twitter_slot": "",
    "last_run_at": "",
    "last_error": "",
    "slot_attempts": {},
    "last_analytics_sync_at": "",
}


def _local_now(cfg: Settings) -> datetime:
    try:
        return datetime.now(ZoneInfo(cfg.schedule_timezone))
    except Exception:
        return datetime.now(timezone(timedelta(hours=5, minutes=30)))


def _scheduler_loop() -> None:
    """Run the spaced Smart Scheduler every 2h from 4 AM to 10 PM IST (quiet 12 AM - 4 AM)."""
    log.info("Spaced Smart Scheduler thread started (every 2h 4 AM - 10 PM IST; quiet 12 AM - 4 AM).")
    warned_missing_supabase = False
    while not _scheduler_stop.is_set():
        wait_sec = 20.0
        try:
            cfg = get_settings()
            now_local = _local_now(cfg)
            slot, _ = get_scheduled_slot_id(
                now_local,
                start_hour=cfg.schedule_start_hour,
                end_hour=cfg.schedule_end_hour,
                interval_hours=cfg.schedule_interval_hours,
            )
            in_window = not is_quiet_hours(now_local)
            on_slot_hour = is_scheduled_slot_hour(
                now_local.hour,
                start_hour=cfg.schedule_start_hour,
                end_hour=cfg.schedule_end_hour,
                interval_hours=cfg.schedule_interval_hours,
            )

            if not (cfg.supabase_url and cfg.supabase_service_role_key):
                msg = (
                    "Local auto-publish paused: SUPABASE_SERVICE_ROLE_KEY not set in .env "
                    "(Cloud Autopilot handles unattended IG publishing, or add key to .env)."
                )
                _scheduler_status["last_error"] = msg
                if not warned_missing_supabase:
                    log.warning(msg)
                    warned_missing_supabase = True
                _scheduler_stop.wait(60.0)
                continue

            warned_missing_supabase = False
            attempts_map: dict[str, int] = _scheduler_status["slot_attempts"]
            attempts = attempts_map.get(slot, 0)

            if (
                in_window
                and on_slot_hour
                and now_local.minute <= 20
                and _scheduler_status["last_slot"] != slot
                and attempts < 3
            ):
                if _run_lock.acquire(blocking=False):
                    try:
                        attempts_map.clear()
                        attempts_map[slot] = attempts + 1
                        _scheduler_status["last_run_at"] = now_local.isoformat()
                        _scheduler_status["last_error"] = ""
                        log.info("Scheduler triggering 2h cycle for slot %s (attempt %d)", slot, attempts + 1)
                        summary = run_cycle(
                            languages=("en", "hi"),
                            posts_per_language=cfg.posts_per_cycle,
                            publish=True,
                            template_mode="auto",
                            scheduled=True,
                        )
                        if summary.get("skipped") or summary.get("processed_count", 0) > 0:
                            _scheduler_status["last_slot"] = slot
                            try:
                                tw_counts = ingest_twitter_reels_to_queue(
                                    SupabaseStore(cfg),
                                    languages=("en", "hi"),
                                    daily_target=DAILY_QUOTAS["twitter_reel"],
                                    cfg=cfg,
                                )
                                if any(tw_counts.values()):
                                    log.info("Enqueued Twitter/X branded reels: %s", tw_counts)
                            except Exception as tw_exc:
                                log.warning("Twitter/X reel ingestion skipped: %s", tw_exc)
                        else:
                            err_preview = "; ".join(summary.get("errors") or [])[:250] or "No stories processed"
                            _scheduler_status["last_error"] = err_preview
                            if attempts + 1 >= 3:
                                _scheduler_status["last_slot"] = slot
                            else:
                                wait_sec = 60.0
                    except Exception as exc:
                        _scheduler_status["last_error"] = str(exc)
                        log.exception("Scheduled cycle failed for slot %s: %s", slot, exc)
                        if attempts + 1 >= 3:
                            _scheduler_status["last_slot"] = slot
                        else:
                            wait_sec = 60.0
                    finally:
                        _run_lock.release()

            # Daily 6:00 PM IST Magazine Carousel (1/day, alternating style1/style2 by IST day)
            if now_local.hour == 18 and now_local.minute <= 25 and _run_lock.acquire(blocking=False):
                try:
                    store = SupabaseStore(cfg)
                    today_str = now_local.strftime("%Y-%m-%d")
                    state = _load_automation_state(cfg, store)
                    if state.get("last_carousel_date") != today_str:
                        c_style = "style1" if (now_local.day % 2 == 1) else "style2"
                        log.info("Scheduler triggering daily 6 PM IST carousel (%s_carousel)", c_style)
                        run_cycle(
                            languages=("en", "hi"),
                            posts_per_language=1,
                            publish=True,
                            template_mode=f"{c_style}_carousel",
                            carousel=True,
                            carousel_style=c_style,
                            scheduled=False,
                        )
                except Exception as exc:
                    log.warning("Daily 6 PM carousel tick error: %s", exc)
                finally:
                    _run_lock.release()

            # Staggered odd-hour IST Twitter/X native-audio reel slots (05, 07, 09, 11, 13, 15, 17, 19, 21, 23 IST = 10/day)
            tw_slot_id = now_local.strftime("%Y-%m-%d-%H")
            if (
                in_window
                and is_twitter_slot_hour(now_local.hour)
                and now_local.minute <= 20
                and _scheduler_status["last_twitter_slot"] != tw_slot_id
                and _run_lock.acquire(blocking=False)
            ):
                try:
                    log.info("Scheduler triggering staggered Twitter/X native-audio reel slot %s", tw_slot_id)
                    tw_res = run_twitter_reel_cycle(languages=("en", "hi"), publish=True, settings=cfg, now_local=now_local)
                    _scheduler_status["last_twitter_slot"] = tw_slot_id
                    if tw_res.get("published", 0) > 0:
                        log.info("Twitter slot %s published %d reel(s): %s", tw_slot_id, tw_res["published"], tw_res.get("items"))
                except Exception as exc:
                    log.warning("Staggered Twitter reel tick error for %s: %s", tw_slot_id, exc)
                finally:
                    _run_lock.release()

            # Smart Publishing Scheduler: publish at most 1 eligible queued item per language
            if in_window and _run_lock.acquire(blocking=False):
                try:
                    pub_res = publish_next_from_queue(("en", "hi"), now_local=now_local)
                    if pub_res.get("published", 0) > 0:
                        log.info("Smart queue published %d item(s): %s", pub_res["published"], pub_res.get("items"))
                except Exception as exc:
                    log.warning("Smart queue publish tick error: %s", exc)
                finally:
                    _run_lock.release()

            # Periodic Analytics Sync (every 6 hours)
            last_sync_raw = _scheduler_status.get("last_analytics_sync_at") or ""
            should_sync = not last_sync_raw
            if last_sync_raw:
                try:
                    should_sync = (now_local - datetime.fromisoformat(last_sync_raw)) >= timedelta(hours=6)
                except Exception:
                    should_sync = True
            if should_sync and _run_lock.acquire(blocking=False):
                try:
                    sync_res = sync_analytics_for_recent_posts(SupabaseStore(cfg), cfg=cfg, languages=("en", "hi"))
                    _scheduler_status["last_analytics_sync_at"] = now_local.isoformat()
                    if sync_res.get("synced", 0) > 0:
                        log.info("Analytics sync updated %d post(s).", sync_res["synced"])
                except Exception as exc:
                    log.warning("Analytics sync tick error: %s", exc)
                finally:
                    _run_lock.release()
        except Exception as exc:
            _scheduler_status["last_error"] = str(exc)
            log.warning("Scheduler loop tick error: %s", exc)

        _scheduler_stop.wait(wait_sec)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _scheduler_thread
    cfg = get_settings()
    try:
        ensure_music_bank(cfg.music_dir)
    except Exception as exc:
        log.warning("Music bank pre-generation skipped: %s", exc)

    if cfg.auto_scheduler_enabled:
        _scheduler_status["enabled"] = True
        _scheduler_stop.clear()
        _scheduler_thread = threading.Thread(target=_scheduler_loop, name="ignews-smart-scheduler", daemon=True)
        _scheduler_thread.start()
    yield
    _scheduler_stop.set()


app = FastAPI(title="IGnews Automator Worker", version="2.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class TriggerRequest(BaseModel):
    languages: list[str] = ["en", "hi"]
    count: int = 2
    publish: bool = True
    template: str = "auto"
    carousel: bool = False
    carousel_style: str = "style1"
    scheduled: bool = False


class LocalGenerateRequest(BaseModel):
    languages: list[str] = ["en", "hi"]
    count: int = 1
    template: str = "auto"
    carousel: bool = False
    carousel_style: str = "style1"
    use_cached: bool = True
    force: bool = True


def _verify_secret(x_worker_secret: str | None) -> None:
    expected = get_settings().worker_secret
    if not expected:
        return
    if not x_worker_secret or not hmac.compare_digest(x_worker_secret, expected):
        raise HTTPException(status_code=401, detail="Invalid X-Worker-Secret")


@app.get("/health")
def health() -> dict[str, Any]:
    cfg = get_settings()
    return {
        "ok": True,
        "brand_name": cfg.brand_name,
        "templates": list(TEMPLATES),
        "supabase_configured": bool(cfg.supabase_url and cfg.supabase_service_role_key),
        "gemini_configured": bool(cfg.gemini_api_key),
        "groq_configured": bool(cfg.groq_api_key),
        "busy": _run_lock.locked(),
        "scheduler_enabled": cfg.auto_scheduler_enabled,
        "schedule_window": f"{cfg.schedule_start_hour:02d}:00-{cfg.schedule_end_hour:02d}:00 every {cfg.schedule_interval_hours}h {cfg.schedule_timezone}",
        "quiet_hours": "00:00-04:00",
        "daily_quotas": DAILY_QUOTAS,
        "morning_post_hour": cfg.morning_post_hour,
    }


@app.get("/scheduler/status")
def scheduler_status() -> dict[str, Any]:
    cfg = get_settings()
    store = SupabaseStore(cfg)
    state = _load_automation_state(cfg, store)
    now_local = _local_now(cfg)
    return {
        "ok": True,
        "now_local": now_local.isoformat(),
        "scheduler": _scheduler_status,
        "schedule_start_hour": cfg.schedule_start_hour,
        "schedule_end_hour": cfg.schedule_end_hour,
        "schedule_interval_hours": cfg.schedule_interval_hours,
        "quiet_hours": "00:00-04:00",
        "daily_quotas": DAILY_QUOTAS,
        "morning_post_hour": cfg.morning_post_hour,
        "posts_per_cycle": cfg.posts_per_cycle,
        "automation_state": state,
    }


@app.post("/scrape")
def scrape_only(req: TriggerRequest, x_worker_secret: str | None = Header(default=None)) -> dict[str, Any]:
    _verify_secret(x_worker_secret)
    out: dict[str, Any] = {}
    for lang in req.languages:
        if lang in ("en", "hi"):
            out[lang] = scrape_news_profile(language=lang, top_count=12)
    return {"ok": True, "counts": {k: len(v) for k, v in out.items()}, "stories": out}


@app.post("/run-cycle")
def trigger_cycle(
    req: TriggerRequest,
    background_tasks: BackgroundTasks,
    x_worker_secret: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_secret(x_worker_secret)
    if _run_lock.locked():
        return {"ok": True, "status": "already_running"}

    langs = tuple(l for l in req.languages if l in ("en", "hi")) or ("en", "hi")

    def _job() -> None:
        with _run_lock:
            run_cycle(
                languages=langs,
                posts_per_language=req.count,
                publish=req.publish,
                template_mode=req.template,
                carousel=req.carousel,
                carousel_style=req.carousel_style,
                scheduled=req.scheduled,
            )

    background_tasks.add_task(_job)
    return {"ok": True, "status": "queued", "languages": list(langs), "count": req.count}


@app.get("/local/outputs")
def local_outputs() -> dict[str, Any]:
    """List locally rendered 9:16 PNGs, Magazine Carousels, and Reel MP4s for Local Studio."""
    cfg = get_settings()
    root = cfg.output_dir.resolve()
    items: list[dict[str, Any]] = []
    if root.exists():
        files = sorted(
            (
                p
                for p in root.rglob("*")
                if p.is_file() and p.suffix.lower() in (".png", ".mp4") and not p.name.endswith("_reel_frame.png")
            ),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for p in files[:120]:
            rel = p.relative_to(root).as_posix()
            items.append(
                {
                    "name": p.name,
                    "rel_path": rel,
                    "folder": p.parent.name,
                    "kind": "video" if p.suffix.lower() == ".mp4" else "image",
                    "mtime": p.stat().st_mtime,
                }
            )
    return {
        "ok": True,
        "brand_name": cfg.brand_name,
        "brand_handle": cfg.brand_handle,
        "templates": ["auto", "twitter_reel", "style1_carousel", "style2_carousel", "magazine_carousel", "classic_carousel", *TEMPLATES],
        "items": items,
    }


@app.get("/local/media/{rel_path:path}")
def local_media(rel_path: str) -> FileResponse:
    """Serve local rendered PNG or MP4 files safely from output_samples/."""
    cfg = get_settings()
    root = cfg.output_dir.resolve()
    target = (root / rel_path).resolve()
    if root not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")
    media_type = "video/mp4" if target.suffix.lower() == ".mp4" else "image/png"
    return FileResponse(path=target, media_type=media_type)


@app.post("/local/generate")
def local_generate(req: LocalGenerateRequest) -> dict[str, Any]:
    """Run a local no-publish generation cycle synchronously for instant Studio previews."""
    if _run_lock.locked():
        raise HTTPException(status_code=409, detail="Worker is currently busy with another generation")

    langs = tuple(l for l in req.languages if l in ("en", "hi")) or ("en", "hi")
    with _run_lock:
        if req.template == "twitter_reel":
            summary = generate_local_twitter_reel_previews(
                languages=langs,
                count_per_lang=max(1, min(3, req.count)),
            )
            return {"ok": True, **summary}
        summary = run_cycle(
            languages=langs,
            posts_per_language=max(1, min(4, req.count)),
            publish=False,
            use_cached_json=req.use_cached,
            post_size=(1080, 1920),
            force=req.force,
            template_mode=req.template,
            carousel=req.carousel,
            carousel_style=req.carousel_style,
        )
    return {"ok": True, **summary}
