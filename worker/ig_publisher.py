"""Official Meta Instagram Graph API Publisher + Auto Token Refresher.

Designed for months of unattended cloud publishing:
  - Publishes 4:5 Feed Image Posts AND 9:16 Reels (with baked-in auto-music)
  - Automatically refreshes 60-day long-lived Meta tokens when < 20 days remain
  - Cleans up temporary Supabase Storage files after publish to preserve free 1 GB quota
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from config import Settings
from supabase_store import SupabaseStore

log = logging.getLogger("ignews.instagram")

GRAPH_BASE = "https://graph.facebook.com/v21.0"


def resolve_ig_credentials(language: str, settings: Settings, store: SupabaseStore) -> dict[str, Any]:
    """Load IG User ID & Token from Supabase first, falling back to environment variables."""
    account_key = f"ig_news_{language}"
    db_row = store.get_ig_account(account_key)
    env_uid = settings.ig_hi_user_id if language == "hi" else settings.ig_en_user_id
    env_tok = settings.ig_hi_access_token if language == "hi" else settings.ig_en_access_token

    ig_user_id = (db_row or {}).get("ig_user_id") or env_uid
    access_token = (db_row or {}).get("access_token") or env_tok
    expires_at = (db_row or {}).get("token_expires_at")

    return {
        "account_key": account_key,
        "ig_user_id": ig_user_id,
        "access_token": access_token,
        "token_expires_at": expires_at,
        "auto_publish": bool((db_row or {}).get("auto_publish", True)),
    }


def _inspect_token_expiry(token: str, app_id: str, app_secret: str) -> datetime | None:
    """Query Meta /debug_token for exact expiration timestamp (returns None if unknown/never-expires)."""
    try:
        resp = requests.get(
            f"{GRAPH_BASE}/debug_token",
            params={"input_token": token, "access_token": f"{app_id}|{app_secret}"},
            timeout=12,
        )
        if resp.status_code == 200:
            data = resp.json().get("data") or {}
            exp_ts = int(data.get("expires_at") or data.get("data_access_expires_at") or 0)
            if exp_ts > 0:
                return datetime.fromtimestamp(exp_ts, tz=timezone.utc)
    except Exception as exc:
        log.debug("Meta debug_token lookup skipped: %s", exc)
    return None


def maybe_refresh_long_lived_token(
    creds: dict[str, Any],
    settings: Settings,
    store: SupabaseStore,
) -> str:
    """Refresh 60-day Instagram/Meta long-lived token automatically before it expires."""
    token = str(creds.get("access_token") or "").strip()
    if not token:
        return ""
    if not settings.meta_app_id or not settings.meta_app_secret:
        return token

    expires_raw = creds.get("token_expires_at")
    exp_dt: datetime | None = None
    if expires_raw:
        try:
            exp_dt = datetime.fromisoformat(str(expires_raw).replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
        except Exception:
            exp_dt = None
    else:
        # Bootstrap expiration tracking when credentials come from env secrets and DB expiry is null
        exp_dt = _inspect_token_expiry(token, settings.meta_app_id, settings.meta_app_secret)

    should_refresh = bool(exp_dt is not None and (exp_dt - datetime.now(timezone.utc)).days < 20)
    if not should_refresh:
        if not expires_raw and exp_dt is not None and creds.get("ig_user_id"):
            store.upsert_ig_account(
                creds["account_key"],
                {
                    "ig_user_id": creds["ig_user_id"],
                    "access_token": token,
                    "token_expires_at": exp_dt.isoformat(),
                },
            )
        return token

    try:
        resp = requests.get(
            f"{GRAPH_BASE}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": settings.meta_app_id,
                "client_secret": settings.meta_app_secret,
                "fb_exchange_token": token,
            },
            timeout=15,
        )
        if resp.status_code == 200:
            data = resp.json()
            new_tok = data.get("access_token")
            expires_in = int(data.get("expires_in", 5184000))
            if new_tok:
                new_exp = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()
                store.upsert_ig_account(
                    creds["account_key"],
                    {
                        "ig_user_id": creds["ig_user_id"],
                        "access_token": new_tok,
                        "token_expires_at": new_exp,
                        "last_refreshed_at": datetime.now(timezone.utc).isoformat(),
                    },
                )
                log.info("Auto-refreshed Meta long-lived token for %s", creds["account_key"])
                return new_tok
    except Exception as exc:
        log.warning("Meta token refresh skipped: %s", exc)
    return token


def _wait_for_container(creation_id: str, access_token: str, max_wait_sec: int = 120) -> None:
    deadline = time.time() + max_wait_sec
    while time.time() < deadline:
        resp = requests.get(
            f"{GRAPH_BASE}/{creation_id}",
            params={"fields": "status_code,status", "access_token": access_token},
            timeout=15,
        )
        if resp.status_code == 200:
            data = resp.json()
            code = str(data.get("status_code") or "").upper()
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram container {creation_id} failed: {data}")
        time.sleep(4)
    raise TimeoutError(f"Timed out waiting for Instagram container {creation_id}")


def publish_image_post(ig_user_id: str, access_token: str, image_url: str, caption: str) -> str:
    """Publish a 4:5 Feed image post via Instagram Graph API and return published media ID."""
    c_resp = requests.post(
        f"{GRAPH_BASE}/{ig_user_id}/media",
        data={
            "image_url": image_url,
            "caption": caption[:2200],
            "access_token": access_token,
        },
        timeout=25,
    )
    if c_resp.status_code != 200:
        raise RuntimeError(f"IG image container failed: {c_resp.text[:350]}")
    creation_id = c_resp.json()["id"]
    _wait_for_container(creation_id, access_token, max_wait_sec=60)

    p_resp = requests.post(
        f"{GRAPH_BASE}/{ig_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": access_token},
        timeout=25,
    )
    if p_resp.status_code != 200:
        raise RuntimeError(f"IG image publish failed: {p_resp.text[:350]}")
    return str(p_resp.json()["id"])


def publish_carousel_post(
    ig_user_id: str,
    access_token: str,
    image_urls: list[str],
    caption: str,
) -> str:
    """Publish a multi-slide 9:16 Carousel post via Instagram Graph API."""
    if len(image_urls) < 2:
        raise ValueError("Instagram Carousel requires at least 2 images")

    child_ids: list[str] = []
    for idx, img_url in enumerate(image_urls[:10]):
        c_resp = requests.post(
            f"{GRAPH_BASE}/{ig_user_id}/media",
            data={
                "image_url": img_url,
                "is_carousel_item": "true",
                "access_token": access_token,
            },
            timeout=25,
        )
        if c_resp.status_code != 200:
            raise RuntimeError(f"IG carousel item {idx + 1} failed: {c_resp.text[:300]}")
        cid = str(c_resp.json()["id"])
        _wait_for_container(cid, access_token, max_wait_sec=60)
        child_ids.append(cid)

    parent_resp = requests.post(
        f"{GRAPH_BASE}/{ig_user_id}/media",
        data={
            "media_type": "CAROUSEL",
            "children": ",".join(child_ids),
            "caption": caption[:2200],
            "access_token": access_token,
        },
        timeout=25,
    )
    if parent_resp.status_code != 200:
        raise RuntimeError(f"IG carousel container failed: {parent_resp.text[:350]}")
    parent_id = str(parent_resp.json()["id"])
    _wait_for_container(parent_id, access_token, max_wait_sec=90)

    p_resp = requests.post(
        f"{GRAPH_BASE}/{ig_user_id}/media_publish",
        data={"creation_id": parent_id, "access_token": access_token},
        timeout=25,
    )
    if p_resp.status_code != 200:
        raise RuntimeError(f"IG carousel publish failed: {p_resp.text[:350]}")
    return str(p_resp.json()["id"])


def publish_reel(
    ig_user_id: str,
    access_token: str,
    video_url: str,
    caption: str,
    audio_name: str = "The Unfiltered Desk Original Audio",
    share_to_feed: bool = True,
) -> str:
    """Publish a 9:16 Reel with baked-in background music via Instagram Graph API."""
    c_resp = requests.post(
        f"{GRAPH_BASE}/{ig_user_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption[:2200],
            "share_to_feed": "true" if share_to_feed else "false",
            "audio_name": audio_name[:60],
            "access_token": access_token,
        },
        timeout=30,
    )
    if c_resp.status_code != 200:
        raise RuntimeError(f"IG Reel container failed: {c_resp.text[:350]}")
    creation_id = c_resp.json()["id"]
    _wait_for_container(creation_id, access_token, max_wait_sec=150)

    p_resp = requests.post(
        f"{GRAPH_BASE}/{ig_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": access_token},
        timeout=25,
    )
    if p_resp.status_code != 200:
        raise RuntimeError(f"IG Reel publish failed: {p_resp.text[:350]}")
    return str(p_resp.json()["id"])
