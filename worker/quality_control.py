"""Module 3: Automated Quality Control — Pre-Queue Validation for Text, Images, Video & Aspect Ratio."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image


@dataclass
class QCResult:
    passed: bool
    failures: list[str] = field(default_factory=list)
    action: str = "pass"  # "pass" | "regenerate" | "reject" | "hold"


def check_image_qc(
    image_path: Path,
    expected_size: tuple[int, int] = (1080, 1920),
    min_width: int = 720,
    min_height: int = 720,
) -> list[str]:
    """Verify image exists, is readable, meets resolution, and matches aspect ratio."""
    errors: list[str] = []
    if not image_path or not image_path.exists():
        return ["missing_rendered_image"]
    if image_path.stat().st_size < 10_000:
        return ["corrupt_or_empty_image"]

    try:
        with Image.open(image_path) as im:
            w, h = im.size
            if w < min_width or h < min_height:
                errors.append(f"low_resolution_image:{w}x{h}")
            exp_w, exp_h = expected_size
            exp_ratio = exp_w / max(1, exp_h)
            actual_ratio = w / max(1, h)
            if abs(actual_ratio - exp_ratio) > 0.05:
                errors.append(f"wrong_aspect_ratio:{w}x{h}_expected_{exp_w}x{exp_h}")
    except Exception as exc:
        errors.append(f"unreadable_image:{exc}")
    return errors


def check_video_qc(
    video_path: Path,
    expected_size: tuple[int, int] = (1080, 1920),
    min_duration_sec: float = 2.0,
) -> list[str]:
    """Verify MP4 exists, has valid video stream, expected 9:16 dimensions, and non-zero duration."""
    errors: list[str] = []
    if not video_path or not video_path.exists():
        return ["missing_video_file"]
    if video_path.stat().st_size < 25_000:
        return ["broken_or_empty_video"]

    try:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "stream=codec_type,width,height:format=duration",
                "-of", "json", str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            return ["broken_video_rendering:ffprobe_failed"]
        info = json.loads(proc.stdout or "{}")
        streams = info.get("streams") or []
        v_streams = [s for s in streams if s.get("codec_type") == "video"]
        if not v_streams:
            return ["broken_video_rendering:no_video_stream"]
        w = int(v_streams[0].get("width") or 0)
        h = int(v_streams[0].get("height") or 0)
        exp_w, exp_h = expected_size
        if w != exp_w or h != exp_h:
            errors.append(f"wrong_video_aspect_ratio:{w}x{h}_expected_{exp_w}x{exp_h}")
        dur = float((info.get("format") or {}).get("duration") or 0.0)
        if dur < min_duration_sec:
            errors.append(f"video_too_short:{dur:.1f}s")
    except Exception as exc:
        errors.append(f"video_qc_error:{exc}")
    return errors


_BAD_IMAGE_HINTS = (
    "placeholder", "default-logo", "site-logo", "favicon", "avatar", "blank.", "no-image", "1x1",
)


def check_duplicate_resolved_photos(resolved_meta: list[dict[str, str]] | None = None) -> list[str]:
    """Enforce zero exact or near-duplicate photo reuse within a single post, Reel, or carousel."""
    from ai_director import _is_image_fingerprint_duplicate

    meta = resolved_meta or []
    seen_fps: list[dict[str, str]] = []
    for m in meta:
        if seen_fps and _is_image_fingerprint_duplicate(m, seen_fps):
            uk = str(m.get("url_key") or "")
            sha = str(m.get("sha256") or "")
            if uk and any(uk == p.get("url_key") for p in seen_fps):
                return ["duplicate_photo_url_reused"]
            if sha and any(sha == p.get("sha256") for p in seen_fps):
                return ["duplicate_photo_sha_reused"]
            return ["duplicate_photo_perceptual_reused"]
        seen_fps.append(m)
    return []


def check_text_image_consistency(
    story: dict[str, Any],
    brief: dict[str, Any],
    resolved_meta: list[dict[str, str]] | None = None,
) -> list[str]:
    """Check for obvious placeholder/logo images, duplicate photos, or headline-vs-image mismatch."""
    errors: list[str] = check_duplicate_resolved_photos(resolved_meta)
    meta_list = resolved_meta or []
    for m in meta_list:
        url = str(m.get("url") or "").lower()
        if any(hint in url for hint in _BAD_IMAGE_HINTS):
            errors.append("placeholder_or_logo_image")
            break

    # If image metadata has explicit caption/alt text, check basic overlap when both have >=4 content words
    headline_text = f"{story.get('title', '')} {brief.get('headline_top', '')} {brief.get('headline_highlight', '')}".lower()
    h_tokens = {w for w in headline_text.split() if len(w) >= 4}
    for m in meta_list:
        alt = str(m.get("alt") or m.get("caption") or "").lower().strip()
        a_tokens = {w for w in alt.split() if len(w) >= 4}
        if len(h_tokens) >= 4 and len(a_tokens) >= 4 and not (h_tokens & a_tokens):
            # Only flag if neither entities nor any 4+ char content words overlap
            entities = {str(e).lower() for e in (story.get("entities") or []) if len(str(e)) >= 3}
            if not (entities & a_tokens):
                errors.append("text_image_mismatch")
                break
    return errors


def run_post_qc(
    story: dict[str, Any],
    brief: dict[str, Any],
    post_png: Path | None = None,
    reel_mp4: Path | None = None,
    expected_size: tuple[int, int] = (1080, 1920),
    resolved_meta: list[dict[str, str]] | None = None,
) -> QCResult:
    """Run Automated Quality Control checks before queueing/publishing."""
    failures: list[str] = []

    # 1. Text & Headline overflow
    headline = f"{brief.get('headline_top', '')} {brief.get('headline_highlight', '')}".strip()
    if not headline:
        failures.append("missing_headline")
    elif len(headline) > 135:
        failures.append(f"headline_overflow:{len(headline)}_chars")

    # 2. Caption check
    caption = str(brief.get("caption") or "").strip()
    if len(caption) < 15:
        failures.append("missing_caption")

    # 3. Source & Verification check
    primary_source = str(story.get("primary_source") or "").strip()
    sources = story.get("sources") or []
    if not primary_source and not sources:
        failures.append("missing_source")

    if story.get("verification_status") == "unverified":
        failures.append("unverified_claim")

    # 4. Photograph & text-image consistency check
    if not (story.get("image_url") or story.get("image_candidates")):
        failures.append("missing_photograph")
    failures.extend(check_text_image_consistency(story, brief, resolved_meta))

    # 5. Rendered Image QC
    if post_png is not None:
        failures.extend(check_image_qc(post_png, expected_size=expected_size))

    # 6. Rendered Video QC
    if reel_mp4 is not None:
        failures.extend(check_video_qc(reel_mp4, expected_size=expected_size))

    if not failures:
        return QCResult(passed=True, failures=[], action="pass")

    if any(f.startswith(("missing_source", "unverified_claim")) for f in failures):
        action = "hold"
    elif any(f.startswith(("missing_photograph", "low_resolution_image", "placeholder_or_logo_image", "text_image_mismatch")) for f in failures):
        action = "reject"
    else:
        action = "regenerate"

    return QCResult(passed=False, failures=failures, action=action)
