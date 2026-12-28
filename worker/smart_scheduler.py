"""Module 4: Smart Publishing Scheduler — Quotas, Quiet Hours, Spacing & Idempotent Slot Reservation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

# Daily quotas per language (EN & HI) — ZENNEWS 2.0: 4 Reels + 2 Posts + 1 Carousel + 10 Twitter Reels per day
DAILY_QUOTAS: dict[str, int] = {
    "reel": 4,
    "post": 2,
    "carousel": 1,
    "twitter_reel": 10,
}

POST_FORMATS = {"post", "carousel"}
REEL_FORMATS = {"reel", "twitter_reel"}

MIN_GAP_MINUTES = 75          # 60-90 min between normal feed uploads
TWITTER_REEL_GAP_MINUTES = 45 # Interleaved gap so +6 Twitter reels never shift normal reels
BREAKING_GAP_MINUTES = 30     # Controlled breaking-news exception
QUIET_HOURS_START = 0         # 12:00 AM
QUIET_HOURS_END = 4           # 04:00 AM (exclusive)
MAX_RETRIES = 3               # Move to failed queue after 3 failed attempts
TWITTER_SLOT_HOURS: tuple[int, ...] = (5, 7, 9, 11, 13, 15, 17, 19, 21, 23)  # 10 staggered IST slots


def _format_group(fmt: str) -> str:
    return "post" if fmt in POST_FORMATS else "reel"


@dataclass
class ScheduleDecision:
    eligible: bool
    reason: str
    item: dict[str, Any] | None = None


def is_quiet_hours(now_local: datetime) -> bool:
    """Return True during 12 AM - 4 AM quiet period."""
    return QUIET_HOURS_START <= now_local.hour < QUIET_HOURS_END


def is_scheduled_slot_hour(
    hour: int,
    start_hour: int = 4,
    end_hour: int = 22,
    interval_hours: int = 2,
) -> bool:
    """Return True when `hour` falls on a spaced Smart Scheduler slot (e.g. 4, 6, ..., 22)."""
    step = max(1, interval_hours)
    return start_hour <= hour <= end_hour and (hour - start_hour) % step == 0


def is_twitter_slot_hour(hour: int) -> bool:
    """Return True on the 10 staggered odd-hour IST Twitter/X reel slots (5, 7, ..., 23)."""
    return hour in TWITTER_SLOT_HOURS


def get_scheduled_slot_id(
    now_local: datetime,
    start_hour: int = 4,
    end_hour: int = 22,
    interval_hours: int = 2,
    jitter_minutes: int = 5,
) -> tuple[str, datetime]:
    """Compute the spaced slot ID (YYYY-MM-DD-HH) while absorbing small pre-slot trigger jitter."""
    effective = now_local + timedelta(minutes=jitter_minutes)
    if is_quiet_hours(effective):
        return effective.strftime("%Y-%m-%d-%H"), effective
    step = max(1, interval_hours)
    clamped = max(start_hour, min(end_hour, effective.hour))
    bucket_hour = start_hour + ((clamped - start_hour) // step) * step
    return f"{effective.strftime('%Y-%m-%d')}-{bucket_hour:02d}", effective


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def select_next_eligible_item(
    queue_items: list[dict[str, Any]],
    daily_counts: dict[str, int],
    last_published_at: datetime | None,
    now_local: datetime,
    last_published_format: str | None = None,
    format_filter: str | None = None,
) -> ScheduleDecision:
    """Select the highest-priority eligible item respecting quotas, quiet hours, alternation, and spacing."""
    if is_quiet_hours(now_local):
        return ScheduleDecision(eligible=False, reason="quiet_hours_12am_4am")

    now_utc = now_local.astimezone(timezone.utc)

    # Filter approved items that haven't exceeded retry limit (and optional format_filter)
    candidates = [
        item for item in queue_items
        if item.get("status") == "approved"
        and int(item.get("retry_count") or 0) < MAX_RETRIES
        and (format_filter is None or str(item.get("format") or "post") == format_filter)
    ]
    if not candidates:
        return ScheduleDecision(eligible=False, reason="queue_empty")

    last_group = _format_group(last_published_format) if last_published_format else None

    # Sort: breaking first, then alternate format group (reel vs post), then priority desc, then score desc
    candidates.sort(
        key=lambda x: (
            1 if x.get("is_breaking") else 0,
            1 if (last_group and _format_group(str(x.get("format") or "post")) != last_group) else 0,
            int(x.get("priority") or 0),
            int(x.get("score") or 0),
        ),
        reverse=True,
    )

    for item in candidates:
        fmt = str(item.get("format") or "post")
        quota = DAILY_QUOTAS.get(fmt, 0)
        used = int(daily_counts.get(fmt, 0))
        if used >= quota:
            continue

        # Check scheduled_at if set in the future
        sched_dt = _parse_iso(item.get("scheduled_at"))
        if sched_dt and sched_dt > now_utc:
            continue

        # Check spacing since last published item
        if last_published_at is not None:
            last_utc = last_published_at.astimezone(timezone.utc) if last_published_at.tzinfo else last_published_at.replace(tzinfo=timezone.utc)
            elapsed_min = (now_utc - last_utc).total_seconds() / 60.0
            if item.get("is_breaking") and int(item.get("score") or 0) >= 90:
                required_gap = BREAKING_GAP_MINUTES
            elif fmt == "twitter_reel" or last_published_format == "twitter_reel":
                required_gap = TWITTER_REEL_GAP_MINUTES
            else:
                required_gap = MIN_GAP_MINUTES
            if elapsed_min < required_gap:
                return ScheduleDecision(
                    eligible=False,
                    reason=f"spacing_wait_{int(required_gap - elapsed_min)}m_remaining",
                )

        return ScheduleDecision(eligible=True, reason="ready", item=item)

    return ScheduleDecision(eligible=False, reason="daily_quotas_reached")
