"""Module 4: Smart Publishing Scheduler — Quotas, Quiet Hours, Spacing & Idempotent Slot Reservation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

# Daily quotas per language (EN & HI)
DAILY_QUOTAS: dict[str, int] = {
    "reel": 4,
    "post": 3,
    "twitter_reel": 2,
}

MIN_GAP_MINUTES = 75          # 60-90 min between feed uploads
BREAKING_GAP_MINUTES = 30     # Controlled breaking-news exception
QUIET_HOURS_START = 0         # 12:00 AM
QUIET_HOURS_END = 4           # 04:00 AM (exclusive)
MAX_RETRIES = 3               # Move to failed queue after 3 failed attempts


@dataclass
class ScheduleDecision:
    eligible: bool
    reason: str
    item: dict[str, Any] | None = None


def is_quiet_hours(now_local: datetime) -> bool:
    """Return True during 12 AM - 4 AM quiet period."""
    return QUIET_HOURS_START <= now_local.hour < QUIET_HOURS_END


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
) -> ScheduleDecision:
    """Select the highest-priority eligible item respecting quotas, quiet hours, and spacing."""
    if is_quiet_hours(now_local):
        return ScheduleDecision(eligible=False, reason="quiet_hours_12am_4am")

    now_utc = now_local.astimezone(timezone.utc)

    # Filter approved items that haven't exceeded retry limit
    candidates = [
        item for item in queue_items
        if item.get("status") == "approved" and int(item.get("retry_count") or 0) < MAX_RETRIES
    ]
    if not candidates:
        return ScheduleDecision(eligible=False, reason="queue_empty")

    # Sort: breaking first, then priority desc, then score desc, then oldest first
    candidates.sort(
        key=lambda x: (
            1 if x.get("is_breaking") else 0,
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
            required_gap = BREAKING_GAP_MINUTES if (item.get("is_breaking") and int(item.get("score") or 0) >= 90) else MIN_GAP_MINUTES
            if elapsed_min < required_gap:
                return ScheduleDecision(
                    eligible=False,
                    reason=f"spacing_wait_{int(required_gap - elapsed_min)}m_remaining",
                )

        return ScheduleDecision(eligible=True, reason="ready", item=item)

    return ScheduleDecision(eligible=False, reason="daily_quotas_reached")
