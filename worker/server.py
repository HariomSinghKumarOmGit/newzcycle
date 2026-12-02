"""FastAPI Worker Server for Cloud Webhooks & Local ZENNEWS Studio."""

from __future__ import annotations

import hmac
import threading
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from config import get_settings
from news_extractor import scrape_news_profile
from pipeline import run_cycle
from post_renderer import TEMPLATES

app = FastAPI(title="IGnews Automator Worker", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
_run_lock = threading.Lock()


class TriggerRequest(BaseModel):
    languages: list[str] = ["en", "hi"]
    count: int = 2
    publish: bool = True
    template: str = "auto"
    carousel: bool = False
    carousel_style: str = "style1"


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
