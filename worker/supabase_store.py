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
