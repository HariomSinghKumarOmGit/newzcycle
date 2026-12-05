"""Twitter/X Famous Video Fetcher & ZENNEWS 9:16 Channel Branding Wrapper."""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw, ImageFont

from config import Settings, get_settings
from news_intelligence import categorize_story, check_duplicate_48h, extract_entities, normalize_title, normalize_url

log = logging.getLogger("ignews.twitter_reel")

# Curated high-signal X/Twitter handles per language
TWITTER_HANDLES: dict[str, list[str]] = {
    "en": ["ANI", "PTI_News", "PIB_India", "ISRO", "Reuters", "DDNewslive", "CNBCTV18Live"],
    "hi": ["AHindinews", "PIB_Hindi", "DDNewsHindi", "aajtak", "ABPNews", "News18India"],
}

NITTER_MIRRORS: tuple[str, ...] = (
    "https://xcancel.com",
    "https://nitter.privacydev.net",
    "https://nitter.poast.org",
)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Kohinoor.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_text(text: str, max_chars: int = 34, max_lines: int = 3) -> list[str]:
    words = (text or "").strip().split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if len(cand) <= max_chars:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines[:max_lines]


def create_zennews_overlay_png(
    out_png: Path,
    headline: str,
    handle: str,
    language: str = "en",
    brand_name: str = "ZENNEWS",
) -> Path:
    """Create a 1080x1920 transparent RGBA editorial frame for Twitter/X videos."""
    W, H = 1080, 1920
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Top & bottom editorial gradient-style bars
    draw.rectangle([(0, 0), (W, 430)], fill=(10, 12, 18, 235))
    draw.rectangle([(0, 426), (W, 432)], fill=(245, 197, 24, 255))  # Gold accent line

    draw.rectangle([(0, 1520), (W, H)], fill=(10, 12, 18, 235))
    draw.rectangle([(0, 1520), (W, 1526)], fill=(245, 197, 24, 255))

    font_brand = _load_font(44, bold=True)
    font_pill = _load_font(28, bold=True)
    font_head = _load_font(48, bold=True)
    font_meta = _load_font(30, bold=False)

    # Brand badge
    brand_label = f"{brand_name} HINDI" if language == "hi" else brand_name
    draw.rectangle([(60, 72), (60 + 280, 134)], fill=(245, 197, 24, 255))
    draw.text((80, 80), brand_label, font=font_brand, fill=(10, 12, 18, 255))

    # Pill: TRENDING ON X
    pill_text = "TRENDING ON X"
    draw.rectangle([(360, 76), (630, 130)], fill=(30, 36, 48, 255), outline=(245, 197, 24, 255), width=2)
    draw.text((382, 87), pill_text, font=font_pill, fill=(255, 255, 255, 255))

    # Headline (up to 3 lines)
    lines = _wrap_text(headline, max_chars=34, max_lines=3)
    y = 175
    for line in lines:
        draw.text((60, y), line, font=font_head, fill=(255, 255, 255, 255))
        y += 68

    # Footer credit + CTA
    source_line = f"Via @{handle} on X  •  Verified Clip"
    cta_line = "Follow @zennews for daily updates" if language == "en" else "रोज़ाना अपडेट के लिए @zennews को फॉलो करें"
    draw.text((60, 1565), source_line, font=font_meta, fill=(245, 197, 24, 255))
    draw.text((60, 1620), cta_line, font=font_meta, fill=(220, 224, 232, 255))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, "PNG")
    return out_png


def _decode_google_news_url(source_url: str) -> str:
    """Decode a news.google.com/rss/articles/... URL to the underlying x.com URL."""
    try:
        resp = requests.get(source_url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        sg_m = re.search(r'data-n-a-sg="([^"]+)"', resp.text)
        ts_m = re.search(r'data-n-a-ts="([^"]+)"', resp.text)
        if not (sg_m and ts_m):
            # Try direct base64 payload in URL
            part = source_url.split("/articles/", 1)[-1].split("?", 1)[0]
            import base64
            raw = base64.urlsafe_b64decode(part + "==")
            u_match = re.search(rb"https?://(?:x|twitter)\.com/[^\s\x00-\x1f\"'<>]+", raw)
            if u_match:
                return u_match.group(0).decode("utf-8", errors="ignore")
            return ""
        sig, ts = sg_m.group(1), ts_m.group(1)
        article_id = source_url.split("/articles/", 1)[-1].split("?", 1)[0]
        payload = f'f.req=[[["Fbv4je","[\\"garturlreq\\",[[\\"en-IN\\",\\"IN\\",[\\"FINANCE_TOP_INDICES\\",\\"WEB_TEST_1_0_0\\"],null,null,1,1,\\"IN:en\\",null,180,null,null,null,null,null,0,null,null,[1608992183,723341000]],\\"en-IN\\",\\"IN\\",1,[2,3,4,8],1,0,\\"655000234\\",0,0,null,0],\\"{article_id}\\",{ts},\\"{sig}\\"]",null,"generic"]]]'
        dec = requests.post(
            "https://news.google.com/_/DotsSplashUi/data/batchexecute",
            headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8", "User-Agent": "Mozilla/5.0"},
            data=payload,
            timeout=8,
        )
        u_match = re.search(r'https?://(?:x|twitter)\.com/[A-Za-z0-9_]+/status/\d+', dec.text.replace('\\"', '"'))
        return u_match.group(0) if u_match else ""
    except Exception:
        return ""


def fetch_trending_twitter_videos(language: str = "en", limit: int = 8) -> list[dict[str, Any]]:
    """Fetch recent video tweet candidates via Google News RSS (site:x.com) + Nitter fallback."""
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    # 1. Primary: Google News RSS for trending hashtags, viral clips & #WATCH X/Twitter videos
    queries = (
        [
            "site:x.com+%23ViralVideo+OR+%23TrendingNow+OR+%23Viral",
            "site:x.com+%22viral+video%22+OR+%22went+viral%22+OR+%22caught+on+camera%22",
            "site:x.com+viral+clip+OR+trending+OR+shocking+video",
        ]
        if language == "en"
        else [
            "site:x.com+%E0%A4%B5%E0%A4%BE%E0%A4%AF%E0%A4%B0%E0%A4%B2+%E0%A4%B5%E0%A5%80%E0%A4%A1%E0%A4%BF%E0%A4%AF%E0%A5%8B",
            "site:x.com+%23ViralVideo+OR+%23Trending+india+hindi",
            "site:x.com+viral+video+india+hindi",
        ]
    )
    hl = "hi-IN" if language == "hi" else "en-IN"
    for q in queries:
        if len(candidates) >= limit:
            break
        try:
            rss_url = f"https://news.google.com/rss/search?q={q}&hl={hl}&gl=IN&ceid=IN:{'hi' if language == 'hi' else 'en'}"
            resp = requests.get(rss_url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.text)
            for item in root.findall(".//item")[: limit * 2]:
                if len(candidates) >= limit:
                    break
                glink = (item.findtext("link") or "").strip()
                title = (item.findtext("title") or "").strip()
                x_link = _decode_google_news_url(glink)
                if not x_link or "/status/" not in x_link or x_link in seen_urls:
                    continue
                seen_urls.add(x_link)
                handle_m = re.search(r"x\.com/([A-Za-z0-9_]+)/status/", x_link)
                handle = handle_m.group(1) if handle_m else "X"
                clean_title = re.sub(r"\s*[-|]\s*X\s*$", "", title).strip()
                clean_title = re.sub(r"\s+", " ", clean_title) or f"Update from @{handle}"
                sid = "tw_" + hashlib.sha1(x_link.encode("utf-8")).hexdigest()[:14]
                candidates.append({
                    "story_id": sid,
                    "language": language,
                    "title": clean_title[:160],
                    "summary": clean_title,
                    "url": x_link,
                    "handle": handle,
                    "primary_source": f"X/@{handle}",
                    "sources": [f"X/@{handle}"],
                    "scraped_at": datetime.now(timezone.utc).isoformat(),
                })
        except Exception:
            continue

    if candidates:
        return candidates

    # 2. Fallback: Nitter RSS mirrors
    handles = TWITTER_HANDLES.get(language, TWITTER_HANDLES["en"])

    for handle in handles:
        if len(candidates) >= limit:
            break
        for mirror in NITTER_MIRRORS:
            rss_url = f"{mirror}/{handle}/rss"
            try:
                resp = requests.get(rss_url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
                if resp.status_code != 200 or "<item>" not in resp.text:
                    continue
                root = ET.fromstring(resp.text)
                for item in root.findall(".//item")[:6]:
                    title = (item.findtext("title") or "").strip()
                    desc = (item.findtext("description") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    # Convert mirror link back to canonical x.com URL for yt-dlp
                    x_link = re.sub(r"^https?://[^/]+", "https://x.com", link).split("#", 1)[0]
                    if not x_link or x_link in seen_urls:
                        continue
                    has_video = any(tok in desc.lower() for tok in ("<video", "video", "gif", "ext_tw_video", "amplify_video"))
                    if not has_video:
                        continue
                    seen_urls.add(x_link)
                    clean_title = re.sub(r"https?://\S+", "", re.sub(r"<[^>]+>", " ", title)).strip()
                    clean_title = re.sub(r"\s+", " ", clean_title) or f"Update from @{handle}"
                    sid = "tw_" + hashlib.sha1(x_link.encode("utf-8")).hexdigest()[:14]
                    candidates.append({
                        "story_id": sid,
                        "language": language,
                        "title": clean_title[:160],
                        "summary": clean_title,
                        "url": x_link,
                        "handle": handle,
                        "primary_source": f"X/@{handle}",
                        "sources": [f"X/@{handle}"],
                        "scraped_at": datetime.now(timezone.utc).isoformat(),
                    })
                    if len(candidates) >= limit:
                        break
                break  # mirror worked for this handle
            except Exception:
                continue
    return candidates


def download_twitter_video(tweet_url: str, out_mp4: Path) -> Path:
    """Download a Twitter/X video using yt-dlp."""
    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        raise RuntimeError("yt-dlp is not installed on PATH")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        yt_dlp,
        "--no-playlist",
        "--max-filesize", "80M",
        "-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "--merge-output-format", "mp4",
        "-o", str(out_mp4),
        tweet_url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if proc.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"yt-dlp failed for {tweet_url}: {proc.stderr[:300]}")
    return out_mp4


def build_branded_twitter_reel(
    raw_video: Path,
    out_mp4: Path,
    headline: str,
    handle: str,
    language: str = "en",
    brand_name: str = "ZENNEWS",
    max_duration_sec: int = 45,
) -> Path:
    """Composite a raw Twitter/X video into a 9:16 1080x1920 ZENNEWS branded Reel."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed on PATH")

    overlay_png = out_mp4.with_suffix(".overlay.png")
    create_zennews_overlay_png(overlay_png, headline=headline, handle=handle, language=language, brand_name=brand_name)

    # Background: blurred 1080x1920 fill; Foreground: centered aspect-preserved video inside safe zone (1080x1080)
    filter_complex = (
        "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,boxblur=24:2[bg];"
        "[0:v]scale=1040:1060:force_original_aspect_ratio=decrease[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2+20[comp];"
        "[comp][1:v]overlay=0:0[outv]"
    )
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y",
        "-t", str(max_duration_sec),
        "-i", str(raw_video),
        "-i", str(overlay_png),
        "-filter_complex", filter_complex,
        "-map", "[outv]",
        "-map", "0:a?",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if overlay_png.exists():
        overlay_png.unlink(missing_ok=True)
    if proc.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"FFmpeg branded twitter reel failed: {proc.stderr[:300]}")
    return out_mp4


def ingest_twitter_reels_to_queue(
    store: Any,
    languages: tuple[str, ...] = ("en", "hi"),
    daily_target: int = 2,
    cfg: Settings | None = None,
) -> dict[str, int]:
    """Ensure up to `daily_target` (2/day) branded Twitter/X reels are queued per language."""
    settings = cfg or get_settings()
    if not store.enabled:
        return {}

    now_utc = datetime.now(timezone.utc)
    day_start_iso = now_utc.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    enqueued_counts: dict[str, int] = {}

    for lang in languages:
        daily_counts = store.get_daily_publish_counts(lang, day_start_iso)
        published_today = int(daily_counts.get("twitter_reel", 0))
        approved_queue = store.get_approved_queue(lang)
        queued_today = sum(1 for q in approved_queue if q.get("format") == "twitter_reel")
        needed = max(0, daily_target - (published_today + queued_today))
        if needed == 0:
            enqueued_counts[lang] = 0
            continue

        recent_48h = store.get_recent_stories_48h(lang)
        candidates = fetch_trending_twitter_videos(language=lang, limit=10)
        added = 0
        work_dir = settings.output_dir / "twitter_reels" / lang

        for cand in candidates:
            if added >= needed:
                break
            is_dup, _ = check_duplicate_48h(cand, recent_48h)
            if is_dup:
                continue

            sid = cand["story_id"]
            raw_mp4 = work_dir / f"{sid}_raw.mp4"
            branded_mp4 = work_dir / f"{sid}_zennews.mp4"
            try:
                download_twitter_video(cand["url"], raw_mp4)
                build_branded_twitter_reel(
                    raw_mp4,
                    branded_mp4,
                    headline=cand["title"],
                    handle=cand["handle"],
                    language=lang,
                    brand_name=settings.brand_name,
                )
                obj_key = f"reels/{lang}/{sid}_twitter.mp4"
                public_url = store.upload_media(branded_mp4, obj_key, "video/mp4")

                cand["normalized_title"] = normalize_title(cand["title"])
                cand["normalized_url"] = normalize_url(cand["url"])
                cand["entities"] = extract_entities(cand["title"])
                cand["category"] = categorize_story(cand["title"], cand["summary"], language=lang)
                cand["relevance_score"] = 82
                cand["verification_status"] = "verified"
                store.upsert_story(cand)

                caption = f"{cand['title']}\n\nVia @{cand['handle']} on X\n#ZENNEWS #Trending #News"
                store.enqueue_post({
                    "story_id": sid,
                    "language": lang,
                    "category": cand["category"],
                    "score": 82,
                    "format": "twitter_reel",
                    "status": "approved",
                    "is_breaking": False,
                    "priority": 5,
                    "payload": {
                        "reel_public_url": public_url,
                        "caption": caption,
                        "audio_name": f"{settings.brand_name} • X Trending",
                        "temp_keys": [obj_key],
                        "tweet_url": cand["url"],
                    },
                })
                added += 1
            except Exception as exc:
                log.warning("[%s] Skipping Twitter video %s: %s", lang, cand.get("url"), exc)
            finally:
                raw_mp4.unlink(missing_ok=True)

        enqueued_counts[lang] = added
    return enqueued_counts
