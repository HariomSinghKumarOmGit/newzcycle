"""FastAPI Cloud Worker Server for Render / Railway one-click triggers from Vercel."""

from __future__ import annotations

import hmac
import threading
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from pydantic import BaseModel

from config import get_settings
from news_extractor import scrape_news_profile
from pipeline import run_cycle

app = FastAPI(title="IGnews Automator Worker", version="1.0.0")
_run_lock = threading.Lock()


class TriggerRequest(BaseModel):
    languages: list[str] = ["en", "hi"]
    count: int = 2
    publish: bool = True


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
            run_cycle(languages=langs, posts_per_language=req.count, publish=req.publish)

    background_tasks.add_task(_job)
    return {"ok": True, "status": "queued", "languages": list(langs), "count": req.count}
