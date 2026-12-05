"""Module 6: Performance Analytics & Feedback Engine (Instagram Graph API Insights)."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from config import Settings, get_settings
from ig_publisher import GRAPH_BASE, maybe_refresh_long_lived_token, resolve_ig_credentials

log = logging.getLogger("ignews.analytics")


def calculate_share_rate(shares: int, reach: int) -> float:
    """Share Rate = (Shares / Reach) * 100."""
    if reach <= 0:
        return 0.0
    return round((max(0, shares) / reach) * 100.0, 4)


def calculate_follow_conversion(followers_gained: int, profile_visits: int) -> float:
    """Follow Conversion = (Followers Gained / Profile Visits) * 100 (account/campaign level)."""
    if profile_visits <= 0:
        return 0.0
    return round((followers_gained / profile_visits) * 100.0, 4)


def fetch_media_insights(
    instagram_media_id: str,
    access_token: str,
    media_format: str = "reel",
) -> dict[str, int]:
    """Fetch available Instagram Graph API media insights for a published post or reel."""
    metrics_out = {
        "reach": 0,
        "plays": 0,
        "avg_watch_time_ms": 0,
        "shares": 0,
        "saves": 0,
        "likes": 0,
        "comments": 0,
    }
    if not (instagram_media_id and access_token):
        return metrics_out

    # 1. Basic likes & comments from media node
    try:
        node_resp = requests.get(
            f"{GRAPH_BASE}/{instagram_media_id}",
            params={"fields": "like_count,comments_count", "access_token": access_token},
            timeout=15,
        )
        if node_resp.status_code == 200:
            node_data = node_resp.json()
            metrics_out["likes"] = int(node_data.get("like_count") or 0)
            metrics_out["comments"] = int(node_data.get("comments_count") or 0)
    except Exception as exc:
        log.debug("Media node fetch failed for %s: %s", instagram_media_id, exc)

    # 2. Insights metrics (varies by reel vs image/carousel)
    metric_list = (
        "reach,plays,ig_reels_avg_watch_time,shares,saved"
        if media_format in ("reel", "twitter_reel")
        else "reach,shares,saved"
    )
    try:
        ins_resp = requests.get(
            f"{GRAPH_BASE}/{instagram_media_id}/insights",
            params={"metric": metric_list, "access_token": access_token},
            timeout=15,
        )
        if ins_resp.status_code == 200:
            for item in ins_resp.json().get("data") or []:
                name = str(item.get("name") or "")
                vals = item.get("values") or []
                val = int((vals[0].get("value") if vals else 0) or 0)
                if name == "reach":
                    metrics_out["reach"] = val
                elif name in ("plays", "views"):
                    metrics_out["plays"] = val
                elif name == "ig_reels_avg_watch_time":
                    metrics_out["avg_watch_time_ms"] = val
                elif name == "shares":
                    metrics_out["shares"] = val
                elif name == "saved":
                    metrics_out["saves"] = val
    except Exception as exc:
        log.debug("Media insights fetch failed for %s: %s", instagram_media_id, exc)

    return metrics_out


def fetch_account_insights(ig_user_id: str, access_token: str) -> dict[str, int]:
    """Fetch account-level followers_count and recent profile_views."""
    out = {"followers_count": 0, "profile_visits": 0}
    if not (ig_user_id and access_token):
        return out

    try:
        u_resp = requests.get(
            f"{GRAPH_BASE}/{ig_user_id}",
            params={"fields": "followers_count", "access_token": access_token},
            timeout=15,
        )
        if u_resp.status_code == 200:
            out["followers_count"] = int(u_resp.json().get("followers_count") or 0)
    except Exception as exc:
        log.debug("Account followers_count fetch failed: %s", exc)

    try:
        ins_resp = requests.get(
            f"{GRAPH_BASE}/{ig_user_id}/insights",
            params={"metric": "profile_views", "period": "day", "access_token": access_token},
            timeout=15,
        )
        if ins_resp.status_code == 200:
            for item in ins_resp.json().get("data") or []:
                if item.get("name") == "profile_views":
                    vals = item.get("values") or []
                    if vals:
                        out["profile_visits"] = int(vals[-1].get("value") or 0)
    except Exception as exc:
        log.debug("Account profile_views fetch failed: %s", exc)

    return out


def compute_weekly_category_weights(analytics_rows: list[dict[str, Any]]) -> dict[str, float]:
    """Adjust category weights every 7 days based on Share Rate + Save Rate (not raw views)."""
    if not analytics_rows:
        return {}

    cat_stats: dict[str, dict[str, float]] = defaultdict(lambda: {"reach": 0.0, "shares": 0.0, "saves": 0.0, "count": 0.0})
    for row in analytics_rows:
        cat = str(row.get("category") or "national_news")
        cat_stats[cat]["reach"] += float(row.get("reach") or 0)
        cat_stats[cat]["shares"] += float(row.get("shares") or 0)
        cat_stats[cat]["saves"] += float(row.get("saves") or 0)
        cat_stats[cat]["count"] += 1.0

    raw_scores: dict[str, float] = {}
    for cat, st in cat_stats.items():
        reach = max(1.0, st["reach"])
        # Prioritize shares & saves (which drive follower growth), not raw views
        engagement_index = ((st["shares"] * 2.0 + st["saves"] * 1.5) / reach) * 100.0
        raw_scores[cat] = engagement_index

    avg_idx = sum(raw_scores.values()) / max(1, len(raw_scores))
    weights: dict[str, float] = {}
    for cat, idx in raw_scores.items():
        if avg_idx <= 0:
            weights[cat] = 1.0
        else:
            ratio = idx / avg_idx
            weights[cat] = round(max(0.80, min(1.25, ratio)), 3)
    return weights


def sync_analytics_for_recent_posts(
    store: Any,
    cfg: Settings | None = None,
    languages: tuple[str, ...] = ("en", "hi"),
) -> dict[str, Any]:
    """Fetch IG insights for published posts in the last 7 days and update Supabase analytics."""
    settings = cfg or get_settings()
    if not store.enabled:
        return {"synced": 0, "reason": "supabase_disabled"}

    cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    synced = 0
    weights_by_lang: dict[str, dict[str, float]] = {}

    for lang in languages:
        ig_creds = resolve_ig_credentials(lang, settings, store)
        ig_token = maybe_refresh_long_lived_token(ig_creds, settings, store) if ig_creds.get("access_token") else ""
        ig_user_id = str(ig_creds.get("ig_user_id") or "")
        if not (ig_user_id and ig_token):
            continue

        published_rows = store.get_recent_published_queue(lang, cutoff_iso)
        for row in published_rows:
            media_id = str(row.get("instagram_media_id") or "")
            if not media_id:
                continue
            fmt = str(row.get("format") or "reel")
            m = fetch_media_insights(media_id, ig_token, media_format=fmt)
            share_rate = calculate_share_rate(m["shares"], m["reach"])
            store.upsert_post_analytics({
                "story_id": row.get("story_id", ""),
                "language": lang,
                "category": row.get("category", "national_news"),
                "format": fmt,
                "instagram_media_id": media_id,
                **m,
                "share_rate": share_rate,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
            })
            synced += 1

        recent_analytics = store.get_recent_post_analytics(lang, cutoff_iso)
        weights = compute_weekly_category_weights(recent_analytics)
        weights_by_lang[lang] = weights

        acct = fetch_account_insights(ig_user_id, ig_token)
        prev_followers = store.get_previous_followers_count(lang, today_str)
        gained = (acct["followers_count"] - prev_followers) if prev_followers > 0 and acct["followers_count"] > 0 else 0
        conv = calculate_follow_conversion(gained, acct["profile_visits"])
        store.upsert_account_analytics({
            "language": lang,
            "metric_date": today_str,
            "followers_count": acct["followers_count"],
            "followers_gained": gained,
            "profile_visits": acct["profile_visits"],
            "follow_conversion": conv,
            "category_weights": weights,
        })

    return {"synced": synced, "category_weights": weights_by_lang}
