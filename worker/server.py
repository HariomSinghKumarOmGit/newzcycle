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
from pipeline import _load_automation_state, publish_next_from_queue, run_cycle
from twitter_video_reel import ingest_twitter_reels_to_queue
from post_renderer import TEMPLATES
from supabase_store import SupabaseStore

log = logging.getLogger("ignews.server")

_run_lock = threading.Lock()
_scheduler_stop = threading.Event()
_scheduler_thread: threading.Thread | None = None
_scheduler_status: dict[str, Any] = {
    "enabled": False,
    "last_slot": "",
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


def _in_schedule_window(hour: int, start_hour: int, end_hour: int) -> bool:
    if start_hour <= end_hour:
        return start_hour <= hour <= end_hour
    return hour >= start_hour or hour <= end_hour


def _scheduler_loop() -> None:
    """Run the news pipeline every hour from 4 AM to 12 AM / 00:00 (Asia/Kolkata)."""
    log.info("Hourly scheduler thread started (4 AM - 12 AM / 00:00).")
    warned_missing_supabase = False
    while not _scheduler_stop.is_set():
        wait_sec = 20.0
        try:
            cfg = get_settings()
            now_local = _local_now(cfg)
            slot = now_local.strftime("%Y-%m-%d-%H")
            in_window = _in_schedule_window(now_local.hour, cfg.schedule_start_hour, cfg.schedule_end_hour)

            if not (cfg.supabase_url and cfg.supabase_service_role_key):
                msg = (
                    "Local hourly auto-publish paused: SUPABASE_SERVICE_ROLE_KEY not set in .env "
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
                        log.info("Scheduler triggering hourly cycle for slot %s (attempt %d)", slot, attempts + 1)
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
                                tw_counts = ingest_twitter_reels_to_queue(SupabaseStore(cfg), languages=("en", "hi"), daily_target=2, cfg=cfg)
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
        _scheduler_thread = threading.Thread(target=_scheduler_loop, name="ignews-hourly-scheduler", daemon=True)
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
        "schedule_window": f"{cfg.schedule_start_hour:02d}:00-{cfg.schedule_end_hour:02d}:00 {cfg.schedule_timezone}",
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
        "templates": ["auto", "style1_carousel", "style2_carousel", "magazine_carousel", "classic_carousel", *TEMPLATES],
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
