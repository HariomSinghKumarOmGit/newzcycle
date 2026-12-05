"""Supabase PostgREST + Storage helper for unattended cloud operation."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from config import Settings

log = logging.getLogger("ignews.supabase")


class SupabaseStore:
    """Lightweight Supabase REST & Storage client (zero extra SDK bloat)."""

    def __init__(self, settings: Settings) -> None:
        self.url = settings.supabase_url
        self.key = settings.supabase_service_role_key
        self.bucket = settings.supabase_storage_bucket or "ig-media"
        self.enabled = bool(self.url and self.key)

    def _is_opaque_api_key(self) -> bool:
        return self.key.startswith("sb_publishable_") or self.key.startswith("sb_secret_")

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        h = {
            "apikey": self.key,
            "Content-Type": "application/json",
        }
        # Legacy service_role JWT keys require Authorization: Bearer <jwt>;
        # modern opaque sb_secret_ keys must NOT be sent as a Bearer JWT.
        if not self._is_opaque_api_key():
            h["Authorization"] = f"Bearer {self.key}"
        if extra:
            h.update(extra)
        return h

    def is_story_processed(self, story_id: str, language: str) -> bool:
        if not self.enabled:
            return False
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/generated_posts",
                headers=self._headers(),
                params={
                    "story_id": f"eq.{story_id}",
                    "language": f"eq.{language}",
                    "select": "id,status",
                    "limit": "1",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                rows = resp.json()
                return bool(rows)
        except Exception as exc:
            log.warning("Supabase check failed: %s", exc)
        return False

    def upsert_story(self, story: dict[str, Any]) -> None:
        if not self.enabled:
            return
        payload = {
            "story_id": story["story_id"],
            "language": story.get("language", "en"),
            "title": story["title"],
            "summary": story.get("summary", ""),
            "url": story["url"],
            "primary_source": story.get("primary_source", ""),
            "sources": story.get("sources", []),
            "image_url": story.get("image_url", ""),
            "image_candidates": story.get("image_candidates", []),
            "psychology_score": int(story.get("psychology_score", 0)),
            "psychology_tags": story.get("psychology_tags", []),
            "age_label": story.get("age_label", "Recent"),
            "scraped_at": story.get("scraped_at") or datetime.now(timezone.utc).isoformat(),
            "normalized_title": story.get("normalized_title", ""),
            "normalized_url": story.get("normalized_url", ""),
            "entities": story.get("entities", []),
            "category": story.get("category", "national_news"),
            "relevance_score": int(story.get("relevance_score", 0)),
            "verification_status": story.get("verification_status", "unverified"),
        }
        try:
            resp = requests.post(
                f"{self.url}/rest/v1/stories",
                headers=self._headers({"Prefer": "resolution=merge-duplicates,return=minimal"}),
                params={"on_conflict": "story_id,language"},
                json=payload,
                timeout=10,
            )
            if resp.status_code >= 400:
                log.error("Supabase upsert_story HTTP %d: %s", resp.status_code, resp.text[:300])
        except Exception as exc:
            log.warning("Supabase upsert_story error: %s", exc)

    def upload_media(self, local_path: Path, object_key: str, content_type: str) -> str:
        """Upload file to Supabase public Storage bucket and return public URL."""
        if not self.enabled:
            return ""
        endpoint = f"{self.url}/storage/v1/object/{self.bucket}/{object_key}"
        headers = {
            "apikey": self.key,
            "Content-Type": content_type,
            "x-upsert": "true",
        }
        if not self._is_opaque_api_key():
            headers["Authorization"] = f"Bearer {self.key}"
        resp = requests.post(endpoint, headers=headers, data=local_path.read_bytes(), timeout=60)
        if resp.status_code not in (200, 201):
            raise RuntimeError(f"Supabase storage upload failed ({resp.status_code}): {resp.text[:300]}")
        return f"{self.url}/storage/v1/object/public/{self.bucket}/{object_key}"

    def delete_media(self, object_keys: list[str]) -> None:
        if not self.enabled or not object_keys:
            return
        try:
            resp = requests.delete(
                f"{self.url}/storage/v1/object/{self.bucket}",
                headers=self._headers(),
                json={"prefixes": object_keys},
                timeout=15,
            )
            if resp.status_code >= 400:
                log.error("Supabase storage cleanup HTTP %d: %s", resp.status_code, resp.text[:300])
        except Exception as exc:
            log.warning("Supabase storage cleanup failed: %s", exc)

    def save_generated_post(self, record: dict[str, Any]) -> None:
        if not self.enabled:
            return
        try:
            resp = requests.post(
                f"{self.url}/rest/v1/generated_posts",
                headers=self._headers({"Prefer": "resolution=merge-duplicates,return=minimal"}),
                params={"on_conflict": "story_id,language"},
                json=record,
                timeout=12,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
        except Exception as exc:
            log.error("Supabase save_generated_post failed: %s", exc)
            raise

    def get_ig_account(self, account_key: str) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/ig_accounts",
                headers=self._headers(),
                params={"account_key": f"eq.{account_key}", "limit": "1"},
                timeout=10,
            )
            if resp.status_code == 200 and resp.json():
                return resp.json()[0]
        except Exception as exc:
            log.warning("Supabase get_ig_account failed: %s", exc)
        return None

    def upsert_ig_account(self, account_key: str, fields: dict[str, Any]) -> None:
        if not self.enabled:
            return
        try:
            requests.post(
                f"{self.url}/rest/v1/ig_accounts",
                headers=self._headers({"Prefer": "resolution=merge-duplicates,return=minimal"}),
                params={"on_conflict": "account_key"},
                json={"account_key": account_key, **fields},
                timeout=10,
            )
        except Exception as exc:
            log.warning("Supabase upsert_ig_account failed: %s", exc)

    def start_pipeline_run(self, run_data: dict[str, Any]) -> str | None:
        """Claim an active queued run or insert a fresh 'running' row and return its id."""
        if not self.enabled:
            return None
        try:
            # Reuse recent 'running' row created by /api/trigger when dispatching via GitHub Actions
            recent_cutoff = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
            check = requests.get(
                f"{self.url}/rest/v1/pipeline_runs",
                headers=self._headers(),
                params={
                    "status": "eq.running",
                    "started_at": f"gte.{recent_cutoff}",
                    "select": "id",
                    "order": "started_at.desc",
                    "limit": "1",
                },
                timeout=10,
            )
            if check.status_code == 200 and check.json():
                existing_id = str(check.json()[0]["id"])
                return existing_id

            resp = requests.post(
                f"{self.url}/rest/v1/pipeline_runs",
                headers=self._headers({"Prefer": "return=representation"}),
                json=run_data,
                timeout=10,
            )
            if resp.status_code >= 400:
                log.error("Supabase start_pipeline_run HTTP %d: %s", resp.status_code, resp.text[:300])
                return None
            rows = resp.json()
            if isinstance(rows, list) and rows:
                return str(rows[0].get("id") or "") or None
        except Exception as exc:
            log.warning("Supabase start_pipeline_run failed: %s", exc)
        return None

    def update_pipeline_run(self, run_id: str | None, run_data: dict[str, Any]) -> None:
        if not self.enabled:
            return
        if not run_id:
            self.log_pipeline_run(run_data)
            return
        try:
            resp = requests.patch(
                f"{self.url}/rest/v1/pipeline_runs",
                headers=self._headers({"Prefer": "return=minimal"}),
                params={"id": f"eq.{run_id}"},
                json=run_data,
                timeout=10,
            )
            if resp.status_code >= 400:
                log.error("Supabase update_pipeline_run HTTP %d: %s", resp.status_code, resp.text[:300])
        except Exception as exc:
            log.warning("Supabase update_pipeline_run failed: %s", exc)

    def log_pipeline_run(self, run_data: dict[str, Any]) -> None:
        if not self.enabled:
            return
        try:
            resp = requests.post(
                f"{self.url}/rest/v1/pipeline_runs",
                headers=self._headers({"Prefer": "return=minimal"}),
                json=run_data,
                timeout=10,
            )
            if resp.status_code >= 400:
                log.error("Supabase log_pipeline_run HTTP %d: %s", resp.status_code, resp.text[:300])
        except Exception as exc:
            log.warning("Supabase log_pipeline_run failed: %s", exc)

    def cleanup_old_data(self, retention_days: int = 2) -> dict[str, int]:
        """Delete Supabase rows and public storage media older than `retention_days`."""
        if not self.enabled:
            return {}
        cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()
        stats: dict[str, int] = {}

        # Best-effort cleanup of any leftover media in ig-media bucket for expired posts
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/generated_posts",
                headers=self._headers(),
                params={
                    "created_at": f"lt.{cutoff}",
                    "select": "post_image_url,reel_video_url",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                prefix_marker = f"/storage/v1/object/public/{self.bucket}/"
                keys: list[str] = []
                for row in resp.json():
                    for col in ("post_image_url", "reel_video_url"):
                        val = str(row.get(col) or "")
                        if prefix_marker in val:
                            keys.append(val.split(prefix_marker, 1)[1])
                if keys:
                    self.delete_media(keys)
                    stats["storage_objects"] = len(keys)
        except Exception as exc:
            log.warning("Supabase expired storage lookup failed: %s", exc)

        targets = (
            ("stories", "scraped_at"),
            ("generated_posts", "created_at"),
            ("pipeline_runs", "started_at"),
        )
        for table, col in targets:
            try:
                resp = requests.delete(
                    f"{self.url}/rest/v1/{table}",
                    headers=self._headers({"Prefer": "return=representation"}),
                    params={col: f"lt.{cutoff}", "select": "id"},
                    timeout=12,
                )
                if resp.status_code in (200, 204):
                    deleted = len(resp.json()) if resp.text else 0
                    stats[table] = deleted
            except Exception as exc:
                log.warning("Supabase cleanup failed for %s: %s", table, exc)

        if any(stats.values()):
            log.info("Supabase %d-day retention cleanup: %s", retention_days, stats)
        return stats

    def get_automation_state(self, key: str = "scheduler_state") -> dict[str, Any]:
        """Fetch persistent automation state JSON from Supabase (returns {} if missing/disabled)."""
        if not self.enabled:
            return {}
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/automation_state",
                headers=self._headers(),
                params={"key": f"eq.{key}", "select": "value", "limit": "1"},
                timeout=10,
            )
            if resp.status_code == 200 and resp.json():
                val = resp.json()[0].get("value")
                return val if isinstance(val, dict) else {}
        except Exception as exc:
            log.warning("Supabase get_automation_state failed: %s", exc)
        return {}

    def save_automation_state(self, value: dict[str, Any], key: str = "scheduler_state") -> None:
        """Persist automation state JSON to Supabase."""
        if not self.enabled:
            return
        try:
            resp = requests.post(
                f"{self.url}/rest/v1/automation_state",
                headers=self._headers({"Prefer": "resolution=merge-duplicates,return=minimal"}),
                params={"on_conflict": "key"},
                json={
                    "key": key,
                    "value": value,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
                timeout=10,
            )
            if resp.status_code >= 400:
                log.warning("Supabase save_automation_state HTTP %d: %s", resp.status_code, resp.text[:300])
        except Exception as exc:
            log.warning("Supabase save_automation_state error: %s", exc)

    def get_recent_post_titles(self, language: str, limit: int = 120) -> list[str]:
        """Return recent posted story titles & generated headlines for cross-outlet deduplication."""
        if not self.enabled:
            return []
        titles: list[str] = []
        posted_story_ids: list[str] = []
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/generated_posts",
                headers=self._headers(),
                params={
                    "language": f"eq.{language}",
                    "select": "story_id,headline_top,headline_highlight,subheadline",
                    "order": "created_at.desc",
                    "limit": str(limit),
                },
                timeout=10,
            )
            if resp.status_code == 200:
                for row in resp.json():
                    sid = str(row.get("story_id") or "").strip()
                    if sid:
                        posted_story_ids.append(sid)
                    combined = f"{row.get('headline_top', '')} {row.get('headline_highlight', '')}".strip()
                    if combined:
                        titles.append(combined)

            # Also pull original RSS story titles from `stories` so raw-vs-raw title matching catches cross-outlet dupes
            if posted_story_ids:
                st_resp = requests.get(
                    f"{self.url}/rest/v1/stories",
                    headers=self._headers(),
                    params={
                        "language": f"eq.{language}",
                        "select": "story_id,title",
                        "order": "scraped_at.desc",
                        "limit": str(limit),
                    },
                    timeout=10,
                )
                if st_resp.status_code == 200:
                    posted_set = set(posted_story_ids)
                    for row in st_resp.json():
                        if str(row.get("story_id") or "") in posted_set and row.get("title"):
                            titles.append(str(row["title"]))
        except Exception as exc:
            log.warning("Supabase get_recent_post_titles failed: %s", exc)
        return titles

    def get_recent_used_image_urls(self, language: str, limit: int = 120) -> list[str]:
        """Return source_image_url values from recent generated_posts to prevent repeating photos."""
        if not self.enabled:
            return []
        urls: list[str] = []
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/generated_posts",
                headers=self._headers(),
                params={
                    "language": f"eq.{language}",
                    "select": "source_image_url",
                    "order": "created_at.desc",
                    "limit": str(limit),
                },
                timeout=10,
            )
            if resp.status_code == 200:
                for row in resp.json():
                    u = str(row.get("source_image_url") or "").strip()
                    if u:
                        urls.append(u)
        except Exception as exc:
            log.warning("Supabase get_recent_used_image_urls failed: %s", exc)
        return urls

    def notify_admin_and_assigned_users(
        self,
        *,
        title: str,
        message: str,
        severity: str = "error",
        language: str | None = None,
        consecutive_errors: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        """Send persistent error notifications to all admins and admin-assigned users."""
        if not self.enabled:
            return 0
        recipient_ids: set[str] = set()
        try:
            admin_resp = requests.get(
                f"{self.url}/rest/v1/profiles",
                headers=self._headers(),
                params={"role": "eq.admin", "select": "id"},
                timeout=10,
            )
            if admin_resp.status_code == 200:
                for row in admin_resp.json():
                    if row.get("id"):
                        recipient_ids.add(str(row["id"]))

            access_params: dict[str, str] = {
                "or": "(can_run.eq.true,can_publish.eq.true)",
                "select": "user_id,scraper_id",
            }
            if language in ("en", "hi"):
                access_params["scraper_id"] = f"eq.news_{language}"
            acc_resp = requests.get(
                f"{self.url}/rest/v1/scraper_access",
                headers=self._headers(),
                params=access_params,
                timeout=10,
            )
            if acc_resp.status_code == 200:
                for row in acc_resp.json():
                    if row.get("user_id"):
                        recipient_ids.add(str(row["user_id"]))
        except Exception as exc:
            log.warning("Failed resolving notification recipients: %s", exc)

        if not recipient_ids:
            return 0

        rows = [
            {
                "recipient_user_id": uid,
                "severity": severity,
                "title": title,
                "message": message,
                "language": language,
                "consecutive_errors": consecutive_errors,
                "metadata": metadata or {},
            }
            for uid in sorted(recipient_ids)
        ]
        try:
            resp = requests.post(
                f"{self.url}/rest/v1/notifications",
                headers=self._headers({"Prefer": "return=minimal"}),
                json=rows,
                timeout=10,
            )
            if resp.status_code >= 400:
                log.error("Supabase notifications insert HTTP %d: %s", resp.status_code, resp.text[:300])
                return 0
            log.info("Sent %d persistent error notification(s) to admin & assigned users.", len(rows))
            return len(rows)
        except Exception as exc:
            log.warning("Supabase notifications insert failed: %s", exc)
            return 0

    # --- ZENNEWS 2.0 Phase 1: 48h Dedup & Smart Publishing Queue ---

    def get_recent_stories_48h(self, language: str) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/stories",
                headers=self._headers(),
                params={
                    "language": f"eq.{language}",
                    "scraped_at": f"gte.{cutoff}",
                    "select": "story_id,title,url,normalized_title,normalized_url,entities,scraped_at",
                    "order": "scraped_at.desc",
                    "limit": "200",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception as exc:
            log.warning("get_recent_stories_48h failed: %s", exc)
        return []

    def enqueue_post(self, item: dict[str, Any]) -> None:
        if not self.enabled:
            return
        try:
            resp = requests.post(
                f"{self.url}/rest/v1/publishing_queue",
                headers=self._headers({"Prefer": "resolution=ignore-duplicates,return=minimal"}),
                params={"on_conflict": "story_id,language,format"},
                json=item,
                timeout=10,
            )
            if resp.status_code >= 400:
                log.error("enqueue_post HTTP %d: %s", resp.status_code, resp.text[:300])
        except Exception as exc:
            log.warning("enqueue_post error: %s", exc)

    def get_approved_queue(self, language: str) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/publishing_queue",
                headers=self._headers(),
                params={
                    "language": f"eq.{language}",
                    "status": "eq.approved",
                    "order": "is_breaking.desc,priority.desc,score.desc,created_at.asc",
                    "limit": "50",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception as exc:
            log.warning("get_approved_queue failed: %s", exc)
        return []

    def get_daily_publish_counts(self, language: str, day_start_utc_iso: str) -> dict[str, int]:
        counts: dict[str, int] = {"reel": 0, "post": 0, "twitter_reel": 0, "carousel": 0}
        if not self.enabled:
            return counts
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/publishing_queue",
                headers=self._headers(),
                params={
                    "language": f"eq.{language}",
                    "status": "eq.published",
                    "published_at": f"gte.{day_start_utc_iso}",
                    "select": "format",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                for row in resp.json():
                    fmt = str(row.get("format") or "")
                    if fmt in counts:
                        counts[fmt] += 1
        except Exception as exc:
            log.warning("get_daily_publish_counts failed: %s", exc)
        return counts

    def get_latest_category_weights(self, language: str) -> dict[str, float]:
        """Return the latest 7-day category performance weights for a language."""
        if not self.enabled:
            return {}
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/account_analytics",
                headers=self._headers(),
                params={
                    "language": f"eq.{language}",
                    "select": "category_weights",
                    "order": "metric_date.desc",
                    "limit": "1",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                rows = resp.json()
                raw = (rows[0].get("category_weights") if rows else {}) or {}
                if isinstance(raw, dict):
                    return {str(k): float(v) for k, v in raw.items()}
        except Exception as exc:
            log.warning("get_latest_category_weights failed: %s", exc)
        return {}

    def get_last_published_info(self, language: str) -> tuple[datetime | None, str | None]:
        """Return (published_at, format) of the most recently published queue item for a language."""
        if not self.enabled:
            return None, None
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/publishing_queue",
                headers=self._headers(),
                params={
                    "language": f"eq.{language}",
                    "status": "eq.published",
                    "select": "published_at,format",
                    "order": "published_at.desc",
                    "limit": "1",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                rows = resp.json()
                if rows and rows[0].get("published_at"):
                    dt = datetime.fromisoformat(str(rows[0]["published_at"]).replace("Z", "+00:00"))
                    return dt, str(rows[0].get("format") or "") or None
        except Exception as exc:
            log.warning("get_last_published_info failed: %s", exc)
        return None, None

    def get_last_published_at(self, language: str) -> datetime | None:
        dt, _ = self.get_last_published_info(language)
        return dt

    def reserve_queue_item(self, queue_id: str) -> bool:
        if not self.enabled:
            return False
        try:
            resp = requests.patch(
                f"{self.url}/rest/v1/publishing_queue",
                headers=self._headers({"Prefer": "return=representation"}),
                params={"id": f"eq.{queue_id}", "status": "eq.approved"},
                json={"status": "reserved", "reserved_at": datetime.now(timezone.utc).isoformat()},
                timeout=10,
            )
            return resp.status_code == 200 and bool(resp.json())
        except Exception as exc:
            log.warning("reserve_queue_item failed: %s", exc)
            return False

    def mark_queue_published(
        self,
        queue_id: str,
        instagram_media_id: str,
        story_id: str = "",
        language: str = "",
        fmt: str = "",
    ) -> None:
        if not self.enabled:
            return
        now_iso = datetime.now(timezone.utc).isoformat()
        try:
            requests.patch(
                f"{self.url}/rest/v1/publishing_queue",
                headers=self._headers({"Prefer": "return=minimal"}),
                params={"id": f"eq.{queue_id}"},
                json={
                    "status": "published",
                    "published_at": now_iso,
                    "instagram_media_id": instagram_media_id,
                },
                timeout=10,
            )
            if story_id and language:
                media_col = "ig_reel_media_id" if fmt in ("reel", "twitter_reel") else "ig_post_media_id"
                requests.patch(
                    f"{self.url}/rest/v1/generated_posts",
                    headers=self._headers({"Prefer": "return=minimal"}),
                    params={"story_id": f"eq.{story_id}", "language": f"eq.{language}"},
                    json={
                        "status": "published",
                        "published_at": now_iso,
                        media_col: instagram_media_id,
                    },
                    timeout=10,
                )
        except Exception as exc:
            log.warning("mark_queue_published failed: %s", exc)

    def mark_queue_failed(self, queue_id: str, error_msg: str, retry_count: int, max_retries: int = 3) -> None:
        if not self.enabled:
            return
        next_retries = retry_count + 1
        next_status = "failed" if next_retries >= max_retries else "approved"
        try:
            requests.patch(
                f"{self.url}/rest/v1/publishing_queue",
                headers=self._headers({"Prefer": "return=minimal"}),
                params={"id": f"eq.{queue_id}"},
                json={
                    "status": next_status,
                    "retry_count": next_retries,
                    "last_error": error_msg[:500],
                },
                timeout=10,
            )
        except Exception as exc:
            log.warning("mark_queue_failed failed: %s", exc)

    # --- ZENNEWS 2.0 Module 6: Analytics & Feedback ---

    def get_recent_published_queue(self, language: str, since_iso: str) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/publishing_queue",
                headers=self._headers(),
                params={
                    "language": f"eq.{language}",
                    "status": "eq.published",
                    "published_at": f"gte.{since_iso}",
                    "select": "story_id,category,format,instagram_media_id,published_at",
                    "limit": "50",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception as exc:
            log.warning("get_recent_published_queue failed: %s", exc)
        return []

    def upsert_post_analytics(self, row: dict[str, Any]) -> None:
        if not self.enabled:
            return
        try:
            resp = requests.post(
                f"{self.url}/rest/v1/post_analytics",
                headers=self._headers({"Prefer": "resolution=merge-duplicates,return=minimal"}),
                params={"on_conflict": "instagram_media_id"},
                json=row,
                timeout=10,
            )
            if resp.status_code >= 400:
                log.error("upsert_post_analytics HTTP %d: %s", resp.status_code, resp.text[:300])
        except Exception as exc:
            log.warning("upsert_post_analytics error: %s", exc)

    def get_recent_post_analytics(self, language: str, since_iso: str) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/post_analytics",
                headers=self._headers(),
                params={
                    "language": f"eq.{language}",
                    "recorded_at": f"gte.{since_iso}",
                    "select": "category,format,reach,plays,shares,saves,likes,comments,share_rate",
                    "limit": "200",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception as exc:
            log.warning("get_recent_post_analytics failed: %s", exc)
        return []

    def get_previous_followers_count(self, language: str, before_date_str: str) -> int:
        if not self.enabled:
            return 0
        try:
            resp = requests.get(
                f"{self.url}/rest/v1/account_analytics",
                headers=self._headers(),
                params={
                    "language": f"eq.{language}",
                    "metric_date": f"lt.{before_date_str}",
                    "select": "followers_count",
                    "order": "metric_date.desc",
                    "limit": "1",
                },
                timeout=10,
            )
            if resp.status_code == 200 and resp.json():
                return int(resp.json()[0].get("followers_count") or 0)
        except Exception as exc:
            log.warning("get_previous_followers_count failed: %s", exc)
        return 0

    def upsert_account_analytics(self, row: dict[str, Any]) -> None:
        if not self.enabled:
            return
        try:
            resp = requests.post(
                f"{self.url}/rest/v1/account_analytics",
                headers=self._headers({"Prefer": "resolution=merge-duplicates,return=minimal"}),
                params={"on_conflict": "language,metric_date"},
                json=row,
                timeout=10,
            )
            if resp.status_code >= 400:
                log.error("upsert_account_analytics HTTP %d: %s", resp.status_code, resp.text[:300])
        except Exception as exc:
            log.warning("upsert_account_analytics error: %s", exc)
