"""Twitter/X Famous Video Fetcher & ZENNEWS 9:16 Channel Branding Wrapper."""

from __future__ import annotations

import hashlib
import html
import json
import logging
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw, ImageFont

from config import Settings, get_settings
from news_intelligence import categorize_story, check_duplicate_48h, extract_entities, normalize_title, normalize_url
from post_renderer import GOOGLE_FONTS_LINK, StudioRenderer

log = logging.getLogger("ignews.twitter_reel")

# Curated high-signal X/Twitter handles per language (60% pop-culture/Bollywood/cricket/viral + 40% breaking)
TWITTER_HANDLES: dict[str, list[str]] = {
    "en": [
        "PopCrave", "CultureCrave", "DiscussFilm", "pinkvilla", "Bollyhungama",
        "taran_adarsh", "CricCrazyJohns", "mufaddal_vohra",
        "ANI", "PTI_News", "TimesNow", "IndiaToday", "WIONews",
    ],
    "hi": [
        "Bollyhungama", "Live_Hindustan", "DainikBhaskar", "aajtak",
        "ABPNews", "News18India", "ZeeNews", "AHindinews",
    ],
}

NITTER_MIRRORS: tuple[str, ...] = (
    "https://xcancel.com",
    "https://nitter.privacydev.net",
    "https://nitter.poast.org",
)

CANVAS_W = 1080
CANVAS_H = 1920


def _load_font(size: int, bold: bool = False, is_hi: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates: list[str] = []
    if is_hi:
        candidates.extend([
            "/System/Library/Fonts/Kohinoor.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        ])
    candidates.extend([
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Kohinoor.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ])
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


def _clean_tweet_headline(headline: str, max_chars: int = 135) -> str:
    txt = re.sub(r"https?://\S+", "", headline or "")
    txt = re.sub(r"\s*[-|]\s*(?:X|Twitter)\s*$", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s+", " ", txt).strip()
    if not txt:
        return "Trending video update on X"
    if len(txt) <= max_chars:
        return txt
    cut = txt[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,;:-–—")
    return f"{cut}…" if cut else txt[: max_chars - 1] + "…"


def _probe_video_dimensions(video_path: Path) -> tuple[int, int]:
    """Return display (width, height) of a video file, accounting for rotation metadata."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe or not video_path.exists():
        return 1280, 720
    try:
        proc = subprocess.run(
            [
                ffprobe, "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height:stream_tags=rotate:stream_side_data=rotation",
                "-of", "json",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            return 1280, 720
        info = json.loads(proc.stdout or "{}")
        streams = info.get("streams") or []
        if not streams:
            return 1280, 720
        st = streams[0]
        vw = int(st.get("width") or 1280)
        vh = int(st.get("height") or 720)
        rot = 0
        tags = st.get("tags") or {}
        if tags.get("rotate") is not None:
            rot = int(float(tags["rotate"]))
        for sd in st.get("side_data_list") or []:
            if sd.get("rotation") is not None:
                rot = int(float(sd["rotation"]))
        if abs(rot) % 180 == 90:
            vw, vh = vh, vw
        return max(64, vw), max(64, vh)
    except Exception:
        return 1280, 720


def _is_portrait_9x16(vw: int, vh: int) -> bool:
    """Return True when the source clip is tall portrait (e.g. 9:16, 9:19, 3:4)."""
    return (vh / max(1, vw)) >= 1.35


def _compute_video_slot(vw: int, vh: int) -> tuple[int, int, bool]:
    """Return (slot_w, slot_h, is_tall_portrait) with even pixel dimensions."""
    is_tall = _is_portrait_9x16(vw, vh)
    if is_tall:
        # 95% of 1080x1920 viewing canvas (1026x1824 for 9:16)
        max_w = int(round((CANVAS_W * 0.95) / 2) * 2)  # 1026
        max_h = int(round((CANVAS_H * 0.95) / 2) * 2)  # 1824
        scale = min(max_w / max(1, vw), max_h / max(1, vh))
        slot_w = max(360, int(round((vw * scale) / 2) * 2))
        slot_h = max(640, int(round((vh * scale) / 2) * 2))
        return slot_w, slot_h, True

    max_w = 968
    max_h = 760
    scale = min(max_w / max(1, vw), max_h / max(1, vh))
    slot_w = max(320, int(round((vw * scale) / 2) * 2))
    slot_h = max(240, int(round((vh * scale) / 2) * 2))
    return slot_w, slot_h, False


def _build_twitter_reel_overlay_html(
    headline: str,
    handle: str,
    language: str,
    brand_name: str,
    brand_handle: str,
    slot_w: int,
    slot_h: int,
    is_tall: bool,
) -> str:
    is_hi = language == "hi"
    clean_handle = (handle or "X").lstrip("@").strip() or "X"
    clean_head = _clean_tweet_headline(headline, max_chars=120 if is_tall else 135)
    initial_m = re.search(r"[A-Za-z0-9]", clean_handle)
    avatar_char = initial_m.group(0).upper() if initial_m else "X"

    brand_words = (brand_name or "ZENNEWS").strip().split()
    if len(brand_words) > 1:
        b_top, b_bot = brand_words[0], " ".join(brand_words[1:])
    elif len(brand_name or "") > 3 and (brand_name or "").upper().startswith("ZEN"):
        b_top, b_bot = (brand_name or "ZENNEWS")[:3], (brand_name or "ZENNEWS")[3:]
    else:
        b_top, b_bot = "ZEN", (brand_name or "NEWS")

    hlen = len(clean_head)
    if is_tall:
        head_sz = 30 if hlen <= 70 else (27 if hlen <= 105 else 25)
    else:
        if hlen <= 64:
            head_sz = 36 if is_hi else 38
        elif hlen <= 104:
            head_sz = 32 if is_hi else 34
        else:
            head_sz = 28 if is_hi else 30

    sub_meta = "X पर ट्रेंडिंग  •  वायरल वीडियो" if is_hi else "Trending on X  •  Verified Clip"
    via_text = f"X पर @{clean_handle}" if is_hi else f"Via @{clean_handle} on X"
    via_sub = " • वायरल क्लिप" if is_hi else " • Watch full clip"
    cta_text = f"फॉलो करें {brand_handle}" if is_hi else f"Follow {brand_handle}"
    hi_badge = '<span class="hi-pill">हिंदी</span>' if is_hi else ""

    x_svg = (
        '<svg viewBox="0 0 24 24" aria-hidden="true" fill="currentColor">'
        '<path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/>'
        "</svg>"
    )
    verified_svg = (
        '<svg viewBox="0 0 24 24" width="21" height="21" aria-hidden="true">'
        '<path fill="#1D9BF0" d="M22.25 12c0-1.43-.88-2.67-2.19-3.34.46-1.39.2-2.9-.81-3.91s-2.52-1.27-3.91-.81c-.66-1.31-1.91-2.19-3.34-2.19s-2.67.88-3.33 2.19c-1.4-.46-2.91-.2-3.92.81s-1.26 2.52-.8 3.91c-1.31.67-2.2 1.91-2.2 3.34s.89 2.67 2.2 3.34c-.46 1.39-.21 2.9.8 3.91s2.52 1.26 3.91.81c.67 1.31 1.91 2.19 3.34 2.19s2.68-.88 3.34-2.19c1.39.45 2.9.2 3.91-.81s1.27-2.52.81-3.91c1.31-.67 2.19-1.91 2.19-3.34z"/>'
        '<path fill="#FFFFFF" d="M10.54 16.2L6.8 12.46l1.41-1.42 2.33 2.33 5.25-5.25 1.41 1.42z"/>'
        "</svg>"
    )

    if is_tall:
        # 9:16 portrait clip: fills 95% of frame (1026x1824) with top-right ZENNEWS logo +
        # compact floating Tweet Card above the main action, and footer 20px above the clip bottom.
        fg_x = int(round((CANVAS_W - slot_w) / 2 / 2) * 2)
        fg_y = int(round((CANVAS_H - slot_h) / 2 / 2) * 2)
        bottom_margin = 290  # Keep footer clear of Instagram Reels caption/buttons safe zone

        css = f"""
          * {{ box-sizing: border-box; margin: 0; padding: 0; }}
          html, body {{
            width: {CANVAS_W}px;
            height: {CANVAS_H}px;
            overflow: hidden;
            position: relative;
            background: transparent;
            font-family: 'Inter', 'Noto Sans Devanagari', sans-serif;
          }}
          #video-slot {{
            position: absolute;
            left: {fg_x}px;
            top: {fg_y}px;
            width: {slot_w}px;
            height: {slot_h}px;
            border-radius: 26px;
            background: transparent;
            z-index: 1;
          }}
          #video-slot::after {{
            content: "";
            position: absolute;
            inset: -2px;
            border-radius: 28px;
            border: 2px solid rgba(255, 255, 255, 0.24);
            box-shadow: 0 24px 64px rgba(0, 0, 0, 0.55);
            pointer-events: none;
          }}
          .top-scrim {{
            position: absolute;
            left: {fg_x}px;
            top: {fg_y}px;
            width: {slot_w}px;
            height: 410px;
            border-top-left-radius: 26px;
            border-top-right-radius: 26px;
            background: linear-gradient(180deg, rgba(8,10,16,0.78) 0%, rgba(8,10,16,0.48) 55%, rgba(8,10,16,0.0) 100%);
            z-index: 2;
            pointer-events: none;
          }}
          .bot-scrim {{
            position: absolute;
            left: {fg_x}px;
            top: {fg_y + slot_h - 210}px;
            width: {slot_w}px;
            height: 210px;
            border-bottom-left-radius: 26px;
            border-bottom-right-radius: 26px;
            background: linear-gradient(0deg, rgba(8,10,16,0.84) 0%, rgba(8,10,16,0.42) 55%, rgba(8,10,16,0.0) 100%);
            z-index: 2;
            pointer-events: none;
          }}
          .top-overlay {{
            position: absolute;
            top: {max(fg_y + 42, 118)}px;
            left: {fg_x + 26}px;
            right: {fg_x + 26}px;
            display: flex;
            flex-direction: column;
            gap: 14px;
            z-index: 3;
          }}
          .bmark {{
            align-self: flex-end;
            display: flex;
            flex-direction: column;
            align-items: flex-end;
            background: rgba(10, 10, 14, 0.84);
            padding: 8px 16px 10px;
            border-radius: 12px;
            border: 1.5px solid rgba(255, 255, 255, 0.22);
            box-shadow: 0 10px 28px rgba(0, 0, 0, 0.55);
          }}
          .btop {{
            display: flex;
            align-items: center;
            gap: 7px;
          }}
          .bsm {{
            font-family: 'Montserrat', sans-serif;
            font-size: 14px;
            font-weight: 800;
            letter-spacing: 0.22em;
            color: #FACC15;
          }}
          .hi-pill {{
            background: #E11D48;
            color: #FFFFFF;
            font-family: 'Noto Sans Devanagari', sans-serif;
            font-size: 11px;
            font-weight: 800;
            padding: 2px 7px;
            border-radius: 5px;
          }}
          .bbg {{
            font-family: 'Playfair Display', Georgia, serif;
            font-size: 36px;
            font-weight: 900;
            line-height: 0.96;
            color: #FFFFFF;
            border-bottom: 4px solid #E11D48;
            padding-bottom: 3px;
            text-shadow: 0 4px 16px rgba(0, 0, 0, 0.55);
          }}
          .tweet-card {{
            width: 100%;
            background: rgba(255, 255, 255, 0.95);
            border-radius: 20px;
            padding: 18px 24px 20px;
            box-shadow: 0 18px 46px rgba(0, 0, 0, 0.42);
            position: relative;
            overflow: hidden;
          }}
          .accent-bar {{
            position: absolute;
            top: 0;
            right: 0;
            width: 36%;
            height: 6px;
            background: linear-gradient(90deg, #E11D48 0%, #F59E0B 100%);
          }}
          .t-head {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
          }}
          .t-author {{
            display: flex;
            align-items: center;
            gap: 12px;
            min-width: 0;
          }}
          .avatar {{
            width: 44px;
            height: 44px;
            border-radius: 50%;
            background: linear-gradient(135deg, #0F172A 0%, #334155 100%);
            color: #FFFFFF;
            font-family: 'Montserrat', sans-serif;
            font-size: 19px;
            font-weight: 800;
            display: flex;
            align-items: center;
            justify-content: center;
            border: 2px solid #E2E8F0;
            flex-shrink: 0;
          }}
          .handle-row {{
            display: flex;
            align-items: center;
            gap: 6px;
          }}
          .handle {{
            font-size: 22px;
            font-weight: 800;
            color: #0F172A;
            letter-spacing: -0.01em;
          }}
          .sub-meta {{
            font-size: 15px;
            font-weight: 600;
            color: #64748B;
            margin-top: 1px;
          }}
          .x-mark {{
            width: 23px;
            height: 23px;
            color: #0F172A;
            opacity: 0.85;
            flex-shrink: 0;
          }}
          .t-body {{
            margin-top: 11px;
            font-size: {head_sz}px;
            font-weight: 700;
            line-height: {"1.38" if is_hi else "1.28"};
            color: #0F172A;
            display: -webkit-box;
            -webkit-line-clamp: 3;
            -webkit-box-orient: vertical;
            overflow: hidden;
          }}
          .botbar {{
            position: absolute;
            bottom: {bottom_margin}px;
            left: {fg_x + 24}px;
            right: {fg_x + 24}px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 12px;
            padding: 12px 20px;
            border-radius: 14px;
            background: rgba(15, 20, 30, 0.82);
            border: 1px solid rgba(255, 255, 255, 0.18);
            box-shadow: 0 10px 28px rgba(0, 0, 0, 0.42);
            font-size: 19px;
            z-index: 3;
          }}
          .via-gold {{
            color: #FACC15;
            font-weight: 700;
          }}
          .via-sub {{
            color: #CBD5E1;
            font-weight: 500;
          }}
          .cta-txt {{
            color: #FFFFFF;
            font-weight: 700;
            white-space: nowrap;
          }}
        """

        return (
            f'<!DOCTYPE html><html lang="{html.escape(language)}"><head><meta charset="UTF-8" />'
            f"{GOOGLE_FONTS_LINK}<style>{css}</style></head><body>"
            f'<div id="video-slot"></div>'
            f'<div class="top-scrim"></div><div class="bot-scrim"></div>'
            f'<div class="top-overlay">'
            f'  <div class="bmark"><div class="btop"><span class="bsm">{html.escape(b_top)}</span>{hi_badge}</div>'
            f'  <div class="bbg">{html.escape(b_bot)}</div></div>'
            f'  <div class="tweet-card">'
            f'    <div class="accent-bar"></div>'
            f'    <div class="t-head">'
            f'      <div class="t-author">'
            f'        <div class="avatar">{html.escape(avatar_char)}</div>'
            f'        <div>'
            f'          <div class="handle-row"><span class="handle">@{html.escape(clean_handle)}</span>{verified_svg}</div>'
            f'          <div class="sub-meta">{html.escape(sub_meta)}</div>'
            f'        </div>'
            f'      </div>'
            f'      <div class="x-mark">{x_svg}</div>'
            f'    </div>'
            f'    <div class="t-body">{html.escape(clean_head)}</div>'
            f'  </div>'
            f'</div>'
            f'<div class="botbar">'
            f'  <div><span class="via-gold">{html.escape(via_text)}</span><span class="via-sub">{html.escape(via_sub)}</span></div>'
            f'  <div class="cta-txt">{html.escape(cta_text)}</div>'
            f'</div>'
            f"</body></html>"
        )

    # Non-9:16 layout (landscape 16:9, 4:3, square 1:1): @thedearcrush-inspired pure-black canvas
    # with bold white+yellow curiosity hook centered right above the crisp clip + subtle watermark.
    hook_sz = 44 if hlen <= 58 else (38 if hlen <= 92 else 34)
    hook_words = clean_head.split()
    if len(hook_words) >= 5:
        mid = len(hook_words) // 2
        hook_html = (
            f"{html.escape(' '.join(hook_words[:mid]))} "
            f'<span class="yh">{html.escape(" ".join(hook_words[mid:]))}</span>'
        )
    else:
        hook_html = html.escape(clean_head)
    brand_upper = html.escape((brand_name or "ZENNEWS").strip().upper())

    css = f"""
      * {{ box-sizing: border-box; margin: 0; padding: 0; }}
      html, body {{
        width: {CANVAS_W}px;
        height: {CANVAS_H}px;
        overflow: hidden;
        position: relative;
        background: transparent;
        font-family: 'Inter', 'Montserrat', 'Noto Sans Devanagari', sans-serif;
      }}
      .top-accent {{
        position: absolute; top: 0; left: 0; right: 0; height: 10px;
        background: #F5E628; z-index: 4;
      }}
      .safe {{
        position: absolute;
        top: 250px;
        bottom: 290px;
        left: 36px;
        right: 36px;
        display: flex;
        flex-direction: column;
        justify-content: center;
        align-items: center;
        gap: 28px;
        z-index: 2;
      }}
      .hook-wrap {{
        width: 100%;
        padding: 0 24px;
        text-align: center;
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 14px;
      }}
      .hook-pill {{
        display: inline-flex;
        align-items: center;
        gap: 8px;
        background: #C8102E;
        color: #FFFFFF;
        font-family: 'Oswald', 'Noto Sans Devanagari', sans-serif;
        font-size: 20px;
        font-weight: 700;
        letter-spacing: 0.08em;
        padding: 5px 18px;
        border-radius: 999px;
      }}
      .hook-title {{
        font-size: {hook_sz}px;
        font-weight: 900;
        line-height: {"1.26" if is_hi else "1.16"};
        letter-spacing: -0.02em;
        color: #FFFFFF;
        text-wrap: balance;
      }}
      .hook-title .yh {{ color: #F5E628; }}
      .video-wrap {{
        position: relative;
        display: flex;
        align-items: center;
        justify-content: center;
      }}
      #video-slot {{
        width: {slot_w}px;
        height: {slot_h}px;
        border-radius: 18px;
        background: transparent;
        position: relative;
        flex-shrink: 0;
      }}
      #video-slot::after {{
        content: "";
        position: absolute;
        inset: -2px;
        border-radius: 20px;
        border: 2px solid rgba(255, 255, 255, 0.18);
        pointer-events: none;
      }}
      .clip-wm {{
        position: absolute;
        bottom: 16px;
        left: 50%;
        transform: translateX(-50%);
        font-family: 'Montserrat', sans-serif;
        font-size: 18px;
        font-weight: 800;
        letter-spacing: 0.24em;
        color: rgba(255, 255, 255, 0.72);
        text-shadow: 0 2px 10px rgba(0,0,0,0.9);
        white-space: nowrap;
      }}
      .botbar {{
        width: 100%;
        max-width: {slot_w}px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 12px;
        padding: 12px 18px;
        border-top: 2px solid rgba(245, 230, 40, 0.45);
        font-size: 20px;
      }}
      .via-gold {{
        color: #F5E628;
        font-weight: 800;
      }}
      .via-sub {{
        color: #CBD5E1;
        font-weight: 500;
      }}
      .cta-txt {{
        color: #FFFFFF;
        font-weight: 800;
        white-space: nowrap;
      }}
    """

    return (
        f'<!DOCTYPE html><html lang="{html.escape(language)}"><head><meta charset="UTF-8" />'
        f"{GOOGLE_FONTS_LINK}<style>{css}</style></head><body>"
        f'<div class="top-accent"></div>'
        f'<div class="safe">'
        f'  <div class="hook-wrap">'
        f'    <div class="hook-pill">@{html.escape(clean_handle)} {hi_badge}</div>'
        f'    <div class="hook-title">{hook_html}</div>'
        f'  </div>'
        f'  <div class="video-wrap">'
        f'    <div id="video-slot"></div>'
        f'    <div class="clip-wm">— {brand_upper} —</div>'
        f'  </div>'
        f'  <div class="botbar">'
        f'    <div><span class="via-gold">{html.escape(via_text)}</span><span class="via-sub">{html.escape(via_sub)}</span></div>'
        f'    <div class="cta-txt">{html.escape(cta_text)}</div>'
        f'  </div>'
        f'</div>'
        f"</body></html>"
    )


def _render_overlay_pillow_fallback(
    out_png: Path,
    headline: str,
    handle: str,
    language: str,
    brand_name: str,
    brand_handle: str,
    slot_w: int,
    slot_h: int,
    is_tall: bool = False,
) -> tuple[Path, tuple[int, int, int, int]]:
    """Crisp safe-zone-compliant Pillow fallback if Chromium/Playwright is unavailable."""
    is_hi = language == "hi"
    clean_handle = (handle or "X").lstrip("@").strip() or "X"
    clean_head = _clean_tweet_headline(headline, max_chars=120 if is_tall else 135)

    img = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    f_brand = _load_font(34, bold=True, is_hi=False)
    f_handle = _load_font(22 if is_tall else 24, bold=True, is_hi=False)
    f_head = _load_font(28 if is_tall else 32, bold=True, is_hi=is_hi)
    f_meta = _load_font(19 if is_tall else 20, bold=False, is_hi=is_hi)

    brand_txt = f"{brand_name} हिंदी" if is_hi else brand_name

    if is_tall:
        fg_x = max(0, int(round((CANVAS_W - slot_w) / 2 / 2) * 2))
        fg_y = max(0, int(round((CANVAS_H - slot_h) / 2 / 2) * 2))
        draw.rounded_rectangle(
            [(fg_x - 2, fg_y - 2), (fg_x + slot_w + 2, fg_y + slot_h + 2)],
            radius=28,
            outline=(255, 255, 255, 70),
            width=3,
        )
        draw.text((730, max(fg_y + 42, 118)), brand_txt, font=f_brand, fill=(255, 255, 255, 255))
        draw.rectangle([(730, max(fg_y + 84, 160)), (1026, max(fg_y + 89, 165))], fill=(225, 29, 72, 255))

        card_top = max(fg_y + 105, 182)
        card_bot = card_top + 195
        draw.rounded_rectangle([(fg_x + 26, card_top), (CANVAS_W - fg_x - 26, card_bot)], radius=20, fill=(255, 255, 255, 244))
        draw.rectangle([(660, card_top), (CANVAS_W - fg_x - 46, card_top + 6)], fill=(225, 29, 72, 255))
        draw.ellipse([(fg_x + 48, card_top + 18), (fg_x + 92, card_top + 62)], fill=(15, 23, 42, 255))
        draw.text((fg_x + 62, card_top + 27), clean_handle[:1].upper(), font=f_handle, fill=(255, 255, 255, 255))
        draw.text((fg_x + 106, card_top + 27), f"@{clean_handle}", font=f_handle, fill=(15, 23, 42, 255))

        lines = _wrap_text(clean_head, max_chars=46, max_lines=3)
        ty = card_top + 76
        for ln in lines:
            draw.text((fg_x + 48, ty), ln, font=f_head, fill=(15, 23, 42, 255))
            ty += 38

        bot_y = fg_y + slot_h - 74
        draw.rounded_rectangle([(fg_x + 24, bot_y), (CANVAS_W - fg_x - 24, bot_y + 54)], radius=14, fill=(15, 20, 30, 225), outline=(255, 255, 255, 50), width=1)
        draw.text((fg_x + 46, bot_y + 15), f"Via @{clean_handle} on X", font=f_meta, fill=(250, 204, 21, 255))
        cta = f"फॉलो करें {brand_handle}" if is_hi else f"Follow {brand_handle}"
        draw.text((760, bot_y + 15), cta, font=f_meta, fill=(255, 255, 255, 255))
        out_png.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_png, "PNG")
        return out_png, (fg_x, fg_y, slot_w, slot_h)

    draw.rectangle([(0, 0), (CANVAS_W, 380)], fill=(10, 13, 20, 205))
    draw.rectangle([(0, 1500), (CANVAS_W, CANVAS_H)], fill=(10, 13, 20, 215))

    draw.text((730, 204), brand_txt, font=f_brand, fill=(255, 255, 255, 255))
    draw.rectangle([(730, 246), (1024, 251)], fill=(225, 29, 72, 255))

    card_top = 284
    card_bot = 524
    draw.rounded_rectangle([(56, card_top), (1024, card_bot)], radius=22, fill=(255, 255, 255, 248))
    draw.rectangle([(660, card_top), (1000, card_top + 7)], fill=(225, 29, 72, 255))
    draw.ellipse([(84, card_top + 24), (132, card_top + 72)], fill=(15, 23, 42, 255))
    draw.text((100, card_top + 34), clean_handle[:1].upper(), font=f_handle, fill=(255, 255, 255, 255))
    draw.text((148, card_top + 34), f"@{clean_handle}", font=f_handle, fill=(15, 23, 42, 255))

    lines = _wrap_text(clean_head, max_chars=44, max_lines=3)
    ty = card_top + 92
    for ln in lines:
        draw.text((84, ty), ln, font=f_head, fill=(15, 23, 42, 255))
        ty += 44

    avail_top = card_bot + 24
    avail_bot = 1492
    fg_x = max(56, int(round((CANVAS_W - slot_w) / 2 / 2) * 2))
    fg_y = max(avail_top, int(round((avail_top + (avail_bot - avail_top - slot_h) / 2) / 2) * 2))
    draw.rounded_rectangle(
        [(fg_x - 2, fg_y - 2), (fg_x + slot_w + 2, fg_y + slot_h + 2)],
        radius=26,
        outline=(255, 255, 255, 90),
        width=3,
    )

    draw.rounded_rectangle([(56, 1512), (1024, 1568)], radius=16, fill=(15, 20, 30, 225), outline=(255, 255, 255, 50), width=1)
    draw.text((78, 1528), f"Via @{clean_handle} on X", font=f_meta, fill=(250, 204, 21, 255))
    cta = f"फॉलो करें {brand_handle}" if is_hi else f"Follow {brand_handle}"
    draw.text((760, 1528), cta, font=f_meta, fill=(255, 255, 255, 255))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, "PNG")
    return out_png, (fg_x, fg_y, slot_w, slot_h)


def render_twitter_reel_overlay(
    out_png: Path,
    headline: str,
    handle: str,
    language: str = "en",
    brand_name: str = "ZENNEWS",
    brand_handle: str = "@zennews.daily",
    slot_w: int = 968,
    slot_h: int = 544,
    is_tall: bool = False,
) -> tuple[Path, tuple[int, int, int, int]]:
    """Render a 1080x1920 transparent RGBA editorial overlay & return (png_path, (x, y, w, h))."""
    html_doc = _build_twitter_reel_overlay_html(
        headline=headline,
        handle=handle,
        language=language,
        brand_name=brand_name,
        brand_handle=brand_handle,
        slot_w=slot_w,
        slot_h=slot_h,
        is_tall=is_tall,
    )
    try:
        with StudioRenderer() as renderer:
            _, box = renderer.render_html_to_png_with_box(
                html_doc,
                out_png,
                CANVAS_W,
                CANVAS_H,
                selector="#video-slot",
                omit_background=True,
            )
        if box:
            fg_x = max(0, int(round(box["x"])))
            fg_y = max(0, int(round(box["y"])))
            fg_w = max(2, int(round(box["width"] / 2) * 2))
            fg_h = max(2, int(round(box["height"] / 2) * 2))
            return out_png, (fg_x, fg_y, fg_w, fg_h)
        fg_x = int(round((CANVAS_W - slot_w) / 2))
        fg_y = int(round((CANVAS_H - slot_h) / 2))
        return out_png, (fg_x, fg_y, slot_w, slot_h)
    except Exception as exc:
        log.warning("Playwright twitter overlay failed (%s); falling back to Pillow.", exc)
        return _render_overlay_pillow_fallback(
            out_png,
            headline=headline,
            handle=handle,
            language=language,
            brand_name=brand_name,
            brand_handle=brand_handle,
            slot_w=slot_w,
            slot_h=slot_h,
            is_tall=is_tall,
        )


def create_zennews_overlay_png(
    out_png: Path,
    headline: str,
    handle: str,
    language: str = "en",
    brand_name: str = "ZENNEWS",
    brand_handle: str = "@zennews.daily",
    slot_w: int = 968,
    slot_h: int = 544,
    is_tall: bool = False,
) -> Path:
    """Create a 1080x1920 transparent RGBA editorial frame for Twitter/X videos."""
    path, _ = render_twitter_reel_overlay(
        out_png,
        headline=headline,
        handle=handle,
        language=language,
        brand_name=brand_name,
        brand_handle=brand_handle,
        slot_w=slot_w,
        slot_h=slot_h,
        is_tall=is_tall,
    )
    return path


def _create_rounded_mask_png(mask_path: Path, width: int, height: int, radius: int = 24) -> Path:
    """Create a smooth 2x anti-aliased grayscale rounded-rectangle mask for FFmpeg alphamerge."""
    scale = 2
    img = Image.new("L", (width * scale, height * scale), 0)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        [(0, 0), (width * scale - 1, height * scale - 1)],
        radius=radius * scale,
        fill=255,
    )
    resized = img.resize((width, height), Image.Resampling.LANCZOS)
    mask_path.parent.mkdir(parents=True, exist_ok=True)
    resized.save(mask_path, "PNG")
    return mask_path


def _decode_google_news_url(source_url: str) -> str:
    """Decode a news.google.com/rss/articles/... URL to the underlying x.com URL."""
    try:
        resp = requests.get(source_url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        sg_m = re.search(r'data-n-a-sg="([^"]+)"', resp.text)
        ts_m = re.search(r'data-n-a-ts="([^"]+)"', resp.text)
        if not (sg_m and ts_m):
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


_POLITICAL_KEYWORDS = (
    "pm ", "modi", "rahul", "trump", "biden", "putin", "bjp", "congress",
    "parliament", "lok sabha", "rajya sabha", "minister", "mp ", "mla ",
    "election", "rally", "senate", "white house", "government", "cm ",
    "opposition", "supreme court", "chief minister", "prime minister",
    "मोदी", "राहुल", "संसद", "लोकसभा", "राज्यसभा", "सरकार", "मंत्री",
    "चुनाव", "भाजपा", "कांग्रेस", "सियासी", "विपक्ष", "मुख्यमंत्री", "प्रधानमंत्री",
)

_SHOCK_OUTRAGE_KEYWORDS = (
    "shocking", "outrage", "outrageous", "furious", "slammed", "slams",
    "erupts", "chaos", "caught on camera", "viral", "clash", "heated",
    "scandal", "exposed", "arrested", "attack", "protest", "brawl",
    "unbelievable", "heated debate", "walks out", "scam", "controversy",
    "चौंकाने", "हंगामा", "बवाल", "भड़के", "वायरल", "मारपीट", "सनसनी",
    "गिरफ्तार", "विवाद", "प्रदर्शन", "घोटाला", "बेनकाब", "तमाचा", "आक्रोश",
)


_MASALA_KEYWORDS = (
    "bollywood", "srk", "shah rukh", "salman", "deepika", "alia", "ranbir", "prabhas",
    "bigg boss", "samay raina", "elvish", "munawar", "trailer", "teaser", "first look",
    "box office", "movie", "film", "meme", "funny", "roast", "troll", "cricket",
    "virat", "kohli", "rohit", "dhoni", "ipl", "concert", "song", "ott", "netflix",
    "बॉलीवुड", "शाहरुख", "सलमान", "बिग बॉस", "विराट", "कोहली", "आईपीएल", "टीज़र",
    "ट्रेलर", "मूवी", "फिल्म", "बॉक्स ऑफिस", "मीम", "ट्रोल",
)

_LIFESTYLE_DEBATE_KEYWORDS = (
    "dating", "relationship", "red flag", "breakup", "marriage", "nightlife", "party",
    "club", "luxury", "rich", "billionaire", "money", "salary", "hustle", "ambition",
    "lifestyle", "gen z", "podcast", "hot take", "unpopular opinion", "debate",
    "fitness", "travel", "cafe", "rent", "spending", "flex", "greed", "corporate",
    "रिलेशनशिप", "डेटिंग", "शादी", "ब्रेकअप", "लाइफस्टाइल", "पार्टी", "नाइटलाइफ",
    "पैसा", "सैलरी", "अमीर", "लक्ज़री", "पॉडकास्ट", "बहस", "युवा", "जॉब",
)

# Guardrail filter: skip extreme slurs or sexually explicit clips during automated X discovery
_BLOCKED_DISCOVERY_TERMS = (
    "porn", "xxx", "nsfw", "nude", "naked", "onlyfans", "sex tape", "leaked mms",
    "rape", "kill all", "death to", "behead", "hate speech", "racial slur",
    "अश्लील", "एमएमएस", "बलात्कार", "नग्न",
)


def _is_safe_candidate(title: str) -> bool:
    low = f" {(title or '').lower()} "
    return not any(term in low for term in _BLOCKED_DISCOVERY_TERMS)


def _score_twitter_candidate(title: str, handle: str, language: str) -> int:
    """Score X video candidates higher for high-retention news, drama, culture & lifestyle debates."""
    text = f" {(title or '').lower()} "
    score = 76
    masala_hits = sum(1 for kw in _MASALA_KEYWORDS if kw in text)
    pol_hits = sum(1 for kw in _POLITICAL_KEYWORDS if kw in text)
    shock_hits = sum(1 for kw in _SHOCK_OUTRAGE_KEYWORDS if kw in text)
    life_hits = sum(1 for kw in _LIFESTYLE_DEBATE_KEYWORDS if kw in text)
    score += min(14, masala_hits * 5)
    score += min(10, pol_hits * 3)
    score += min(12, shock_hits * 4)
    score += min(12, life_hits * 4)
    if (masala_hits > 0 or pol_hits > 0 or life_hits > 0) and shock_hits > 0:
        score += 4
    known_handles = {h.lower() for h in TWITTER_HANDLES.get(language, [])}
    if (handle or "").lower() in known_handles:
        score += 3
    return min(98, score)


def fetch_trending_twitter_videos(language: str = "en", limit: int = 16) -> list[dict[str, Any]]:
    """Fetch trending news, pop-culture, viral reactions, and safe lifestyle/debate X video tweets."""
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    pool_limit = max(limit * 3, 36)

    queries = (
        [
            "site:x.com+(bollywood+OR+SRK+OR+Salman+OR+Deepika+OR+%22Bigg+Boss%22+OR+teaser+OR+trailer)+(video+OR+viral+OR+reaction)",
            "site:x.com+(Samay+Raina+OR+meme+OR+roast+OR+controversy+OR+Kohli+OR+Dhoni+OR+IPL)+(video+OR+viral+OR+clip)",
            "site:x.com+(dating+OR+relationship+OR+%22red+flag%22+OR+nightlife+OR+luxury+OR+billionaire+OR+podcast+OR+hustle)+(video+OR+viral+OR+debate+OR+India)",
            "site:x.com+%22viral+video%22+OR+%22caught+on+camera%22+OR+%22Wait+for+the+end%22+India",
            "site:x.com+(parliament+OR+Modi+OR+Trump+OR+minister+OR+election+OR+breaking)+(video+OR+viral+OR+clash+OR+slams)",
        ]
        if language == "en"
        else [
            "site:x.com+(%E0%A4%AC%E0%A5%89%E0%A4%B2%E0%A5%80%E0%A4%B5%E0%A5%81%E0%A4%A1+OR+%E0%A4%B6%E0%A4%BE%E0%A4%B9%E0%A4%B0%E0%A5%81%E0%A4%96+OR+%E0%A4%B8%E0%A4%B2%E0%A4%AE%E0%A4%BE%E0%A4%A8+OR+%E0%A4%AC%E0%A4%BF%E0%A4%97+%E0%A4%AC%E0%A5%89%E0%A4%B8)+(%E0%A4%B5%E0%A5%80%E0%A4%A1%E0%A4%BF%E0%A4%AF%E0%A5%8B+OR+%E0%A4%B5%E0%A4%BE%E0%A4%AF%E0%A4%B0%E0%A4%B2)",
            "site:x.com+(%E0%A4%B5%E0%A4%BF%E0%A4%B0%E0%A4%BE%E0%A4%9F+OR+%E0%A4%A7%E0%A5%8B%E0%A4%A8%E0%A5%80+OR+%E0%A4%86%E0%A4%88%E0%A4%AA%E0%A5%80%E0%A4%8F%E0%A4%B2+OR+%E0%A4%AE%E0%A5%80%E0%A4%AE)+%E0%A4%B5%E0%A4%BE%E0%A4%AF%E0%A4%B0%E0%A4%B2+%E0%A4%B5%E0%A5%80%E0%A4%A1%E0%A4%BF%E0%A4%AF%E0%A5%8B",
            "site:x.com+(%E0%A4%B2%E0%A4%BE%E0%A4%87%E0%A4%AB%E0%A4%B8%E0%A5%8D%E0%A4%9F%E0%A4%BE%E0%A4%87%E0%A4%B2+OR+%E0%A4%B0%E0%A4%BF%E0%A4%B2%E0%A5%87%E0%A4%B6%E0%A4%A8%E0%A4%B6%E0%A4%BF%E0%A4%AA+OR+%E0%A4%B6%E0%A4%BE%E0%A4%A6%E0%A5%80+OR+%E0%A4%AA%E0%A5%88%E0%A4%B8%E0%A4%BE+OR+%E0%A4%AA%E0%A5%89%E0%A4%A1%E0%A4%95%E0%A4%BE%E0%A4%B8%E0%A5%8D%E0%A4%9F)+(%E0%A4%B5%E0%A5%80%E0%A4%A1%E0%A4%BF%E0%A4%AF%E0%A5%8B+OR+%E0%A4%B5%E0%A4%BE%E0%A4%AF%E0%A4%B0%E0%A4%B2)",
            "site:x.com+%E0%A4%B5%E0%A4%BE%E0%A4%AF%E0%A4%B0%E0%A4%B2+%E0%A4%B5%E0%A5%80%E0%A4%A1%E0%A4%BF%E0%A4%AF%E0%A5%8B",
            "site:x.com+(%E0%A4%AE%E0%A5%8B%E0%A4%A6%E0%A5%80+OR+%E0%A4%B0%E0%A4%BE%E0%A4%B9%E0%A5%81%E0%A4%B2+OR+%E0%A4%B8%E0%A4%82%E0%A4%B8%E0%A4%A6+OR+%E0%A4%B8%E0%A4%B0%E0%A4%95%E0%A4%BE%E0%A4%B0)+(%E0%A4%B5%E0%A5%80%E0%A4%A1%E0%A4%BF%E0%A4%AF%E0%A5%8B+OR+%E0%A4%B9%E0%A4%82%E0%A4%97%E0%A4%BE%E0%A4%AE%E0%A4%BE+OR+%E0%A4%AC%E0%A4%B5%E0%A4%BE%E0%A4%B2)",
        ]
    )
    hl = "hi-IN" if language == "hi" else "en-IN"
    per_query_cap = max(8, pool_limit // max(1, len(queries)))
    for q in queries:
        if len(candidates) >= pool_limit:
            break
        try:
            rss_url = f"https://news.google.com/rss/search?q={q}&hl={hl}&gl=IN&ceid=IN:{'hi' if language == 'hi' else 'en'}"
            resp = requests.get(rss_url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.text)
            added_this_query = 0
            for item in root.findall(".//item")[: limit * 2]:
                if len(candidates) >= pool_limit or added_this_query >= per_query_cap:
                    break
                glink = (item.findtext("link") or "").strip()
                title = (item.findtext("title") or "").strip()
                x_link = _decode_google_news_url(glink)
                if not x_link or "/status/" not in x_link or x_link in seen_urls:
                    continue
                seen_urls.add(x_link)
                handle_m = re.search(r"x\.com/([A-Za-z0-9_]+)/status/", x_link)
                handle = handle_m.group(1) if handle_m else "X"
                clean_title = _clean_tweet_headline(title, max_chars=135)
                if not _is_safe_candidate(clean_title):
                    continue
                # Keep Hindi Devanagari tweets out of the English channel
                if language == "en" and re.search(r"[\u0900-\u097F]", clean_title):
                    continue
                sid = "tw_" + hashlib.sha1(x_link.encode("utf-8")).hexdigest()[:14]
                candidates.append({
                    "story_id": sid,
                    "language": language,
                    "title": clean_title,
                    "summary": clean_title,
                    "url": x_link,
                    "handle": handle,
                    "primary_source": f"X/@{handle}",
                    "sources": [f"X/@{handle}"],
                    "viral_score": _score_twitter_candidate(clean_title, handle, language),
                    "scraped_at": datetime.now(timezone.utc).isoformat(),
                })
                added_this_query += 1
        except Exception:
            continue

    if candidates:
        candidates.sort(key=lambda c: int(c.get("viral_score") or 0), reverse=True)
        return candidates[:limit]

    handles = TWITTER_HANDLES.get(language, TWITTER_HANDLES["en"])
    for handle in handles:
        if len(candidates) >= pool_limit:
            break
        for mirror in NITTER_MIRRORS:
            rss_url = f"{mirror}/{handle}/rss"
            try:
                resp = requests.get(rss_url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
                if resp.status_code != 200 or "<item>" not in resp.text:
                    continue
                root = ET.fromstring(resp.text)
                for item in root.findall(".//item")[:8]:
                    title = (item.findtext("title") or "").strip()
                    desc = (item.findtext("description") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    x_link = re.sub(r"^https?://[^/]+", "https://x.com", link).split("#", 1)[0]
                    if not x_link or x_link in seen_urls:
                        continue
                    has_video = any(tok in desc.lower() for tok in ("<video", "video", "gif", "ext_tw_video", "amplify_video"))
                    if not has_video:
                        continue
                    seen_urls.add(x_link)
                    clean_title = _clean_tweet_headline(re.sub(r"<[^>]+>", " ", title), max_chars=135)
                    if not _is_safe_candidate(clean_title):
                        continue
                    sid = "tw_" + hashlib.sha1(x_link.encode("utf-8")).hexdigest()[:14]
                    candidates.append({
                        "story_id": sid,
                        "language": language,
                        "title": clean_title,
                        "summary": clean_title,
                        "url": x_link,
                        "handle": handle,
                        "primary_source": f"X/@{handle}",
                        "sources": [f"X/@{handle}"],
                        "viral_score": _score_twitter_candidate(clean_title, handle, language),
                        "scraped_at": datetime.now(timezone.utc).isoformat(),
                    })
                    if len(candidates) >= pool_limit:
                        break
                break
            except Exception:
                continue
    candidates.sort(key=lambda c: int(c.get("viral_score") or 0), reverse=True)
    return candidates[:limit]


def _probe_audio_stream(video_path: Path) -> dict[str, Any]:
    """Return metadata about the first audio stream in `video_path`, or {} if silent/missing."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe or not video_path.exists():
        return {}
    try:
        proc = subprocess.run(
            [
                ffprobe, "-v", "error",
                "-select_streams", "a:0",
                "-show_entries", "stream=codec_name,channels,sample_rate,duration",
                "-of", "json",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            return {}
        streams = (json.loads(proc.stdout or "{}").get("streams")) or []
        return streams[0] if streams else {}
    except Exception:
        return {}


def extract_native_audio(raw_video: Path, out_m4a: Path, max_duration_sec: int = 45) -> Path | None:
    """Extract and loudness-normalize the native audio track directly from a Twitter/X video."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not raw_video.exists():
        return None
    if not _probe_audio_stream(raw_video):
        return None

    out_m4a.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y",
        "-t", str(max_duration_sec),
        "-i", str(raw_video),
        "-vn",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-c:a", "aac",
        "-b:a", "160k",
        "-ar", "44100",
        "-ac", "2",
        str(out_m4a),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0 or not out_m4a.exists() or out_m4a.stat().st_size < 1024:
        out_m4a.unlink(missing_ok=True)
        return None
    return out_m4a


def download_twitter_video(tweet_url: str, out_mp4: Path) -> Path:
    """Download a Twitter/X video using yt-dlp, preserving its native audio track."""
    yt_dlp = shutil.which("yt-dlp")
    if not yt_dlp:
        raise RuntimeError("yt-dlp is not installed on PATH")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        yt_dlp,
        "--no-playlist",
        "--max-filesize", "80M",
        "-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[ext=mp4]/b",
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
    brand_handle: str = "@zennews.daily",
    max_duration_sec: int = 45,
    require_native_audio: bool = False,
) -> Path:
    """Composite a raw Twitter/X video into a 9:16 1080x1920 ZENNEWS Reel with extracted native audio."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed on PATH")

    vw, vh = _probe_video_dimensions(raw_video)
    slot_w, slot_h, is_tall = _compute_video_slot(vw, vh)

    overlay_png = out_mp4.with_suffix(".overlay.png")
    mask_png = out_mp4.with_suffix(".mask.png")
    native_audio_m4a = out_mp4.with_suffix(".native_audio.m4a")

    try:
        extracted_audio = extract_native_audio(raw_video, native_audio_m4a, max_duration_sec=max_duration_sec)
        if require_native_audio and not extracted_audio:
            raise RuntimeError(f"no_native_audio: clip {raw_video.name} has no native audio stream")

        _, (fg_x, fg_y, fg_w, fg_h) = render_twitter_reel_overlay(
            overlay_png,
            headline=headline,
            handle=handle,
            language=language,
            brand_name=brand_name,
            brand_handle=brand_handle,
            slot_w=slot_w,
            slot_h=slot_h,
            is_tall=is_tall,
        )
        _create_rounded_mask_png(mask_png, fg_w, fg_h, radius=26 if is_tall else 24)

        if is_tall:
            bg_src = (
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,boxblur=28:3,eq=brightness=-0.16:saturation=0.82[bg];"
            )
            filter_complex = (
                bg_src
                + f"[0:v]scale={fg_w}:{fg_h}:force_original_aspect_ratio=increase,crop={fg_w}:{fg_h},format=rgba[fg];"
                "[2:v]format=gray[mask];"
                "[fg][mask]alphamerge[fg_round];"
                f"[bg][fg_round]overlay={fg_x}:{fg_y}:shortest=1[comp];"
                "[comp][1:v]overlay=0:0:shortest=1[outv]"
            )
        else:
            # @thedearcrush-style pure black canvas for landscape/square clips (bounded to clip duration)
            clip_dur = float(max_duration_sec)
            try:
                ffp = shutil.which("ffprobe")
                if ffp:
                    pr = subprocess.run(
                        [ffp, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(raw_video)],
                        capture_output=True, text=True, timeout=10,
                    )
                    val = float((pr.stdout or "").strip() or 0.0)
                    if val > 0.2:
                        clip_dur = min(float(max_duration_sec), val)
            except Exception:
                pass
            filter_complex = (
                f"color=c=black:s=1080x1920:r=30:d={clip_dur:.3f}[bg];"
                f"[0:v]scale={fg_w}:{fg_h}:force_original_aspect_ratio=increase,crop={fg_w}:{fg_h},format=rgba[fg];"
                "[2:v]format=gray[mask];"
                "[fg][mask]alphamerge[fg_round];"
                f"[bg][fg_round]overlay={fg_x}:{fg_y}:shortest=1[comp];"
                "[comp][1:v]overlay=0:0:shortest=1[outv]"
            )

        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            ffmpeg, "-y",
            "-t", str(max_duration_sec),
            "-i", str(raw_video),
            "-loop", "1", "-i", str(overlay_png),
            "-loop", "1", "-i", str(mask_png),
        ]
        if extracted_audio:
            cmd.extend(["-i", str(extracted_audio)])
            audio_map = ["-map", "3:a:0", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2"]
        else:
            audio_map = ["-map", "0:a?", "-c:a", "aac", "-b:a", "128k"]

        cmd.extend([
            "-filter_complex", filter_complex,
            "-map", "[outv]",
            *audio_map,
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "22",
            "-pix_fmt", "yuv420p",
            "-shortest",
            "-movflags", "+faststart",
            str(out_mp4),
        ])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0 or not out_mp4.exists():
            raise RuntimeError(f"FFmpeg branded twitter reel failed: {proc.stderr[-350:]}")
        return out_mp4
    finally:
        overlay_png.unlink(missing_ok=True)
        mask_png.unlink(missing_ok=True)
        native_audio_m4a.unlink(missing_ok=True)


def _build_local_demo_clip(raw_mp4: Path, language: str = "en") -> Path:
    """Create a 5s 16:9 sample clip with motion from local news photos or testsrc for Studio previews."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed on PATH")
    raw_mp4.parent.mkdir(parents=True, exist_ok=True)

    cfg = get_settings()
    char_dir = cfg.assets_dir / "characters"
    photo_candidates = (
        [p for p in char_dir.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png")]
        if char_dir.exists()
        else []
    )
    if photo_candidates:
        src_img = sorted(photo_candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0]
        cmd = [
            ffmpeg, "-y",
            "-loop", "1", "-t", "5", "-i", str(src_img),
            "-f", "lavfi", "-t", "5", "-i", "anullsrc=r=44100:cl=stereo",
            "-vf", "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,zoompan=z='min(zoom+0.0012,1.12)':d=150:s=1280x720:fps=30",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
            str(raw_mp4),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode == 0 and raw_mp4.exists():
            return raw_mp4

    cmd = [
        ffmpeg, "-y",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=5",
        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
        str(raw_mp4),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=45)
    return raw_mp4


def generate_local_twitter_reel_previews(
    languages: tuple[str, ...] = ("en", "hi"),
    count_per_lang: int = 1,
    cfg: Settings | None = None,
) -> dict[str, Any]:
    """Generate local Twitter/X Viral Reel previews in output_samples/twitter_reels/ for Local Studio."""
    settings = cfg or get_settings()
    results: list[dict[str, Any]] = []
    errors: list[str] = []

    sample_fallbacks = {
        "en": {
            "story_id": "tw_demo_en",
            "title": "Massive crowd cheers as India clinches thrilling last-over victory in Mumbai",
            "handle": "ANI",
        },
        "hi": {
            "story_id": "tw_demo_hi",
            "title": "मुंबई में अंतिम ओवर के रोमांचक मुकाबले में जीत के बाद स्टेडियम में गूंजा जश्न",
            "handle": "AHindinews",
        },
    }

    for lang in languages:
        work_dir = settings.output_dir / "twitter_reels" / lang
        work_dir.mkdir(parents=True, exist_ok=True)
        try:
            candidates = fetch_trending_twitter_videos(language=lang, limit=max(3, count_per_lang * 3))
        except Exception:
            candidates = []

        made = 0
        for cand in candidates:
            if made >= count_per_lang:
                break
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
                    brand_handle=settings.brand_handle,
                )
                results.append({"language": lang, "story_id": sid, "mp4": str(branded_mp4), "live": True})
                made += 1
            except Exception as exc:
                log.info("[%s] Live Studio preview clip skipped (%s): %s", lang, cand.get("url"), exc)
            finally:
                raw_mp4.unlink(missing_ok=True)

        if made == 0:
            demo = sample_fallbacks.get(lang, sample_fallbacks["en"])
            sid = demo["story_id"]
            raw_mp4 = work_dir / f"{sid}_raw.mp4"
            branded_mp4 = work_dir / f"{sid}_zennews.mp4"
            try:
                _build_local_demo_clip(raw_mp4, language=lang)
                build_branded_twitter_reel(
                    raw_mp4,
                    branded_mp4,
                    headline=demo["title"],
                    handle=demo["handle"],
                    language=lang,
                    brand_name=settings.brand_name,
                    brand_handle=settings.brand_handle,
                )
                results.append({"language": lang, "story_id": sid, "mp4": str(branded_mp4), "live": False})
            except Exception as exc:
                errors.append(f"[{lang}] Twitter reel preview failed: {exc}")
            finally:
                raw_mp4.unlink(missing_ok=True)

    return {
        "processed_count": len(results),
        "error_count": len(errors),
        "results": results,
        "errors": errors,
    }


def ingest_twitter_reels_to_queue(
    store: Any,
    languages: tuple[str, ...] = ("en", "hi"),
    daily_target: int = 10,
    cfg: Settings | None = None,
) -> dict[str, int]:
    """Ensure up to `daily_target` (10/day) native-audio branded Twitter/X reels are queued per language."""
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
        candidates = fetch_trending_twitter_videos(language=lang, limit=max(24, daily_target * 3))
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
                    brand_handle=settings.brand_handle,
                    require_native_audio=True,
                )
                obj_key = f"reels/{lang}/{sid}_twitter.mp4"
                public_url = store.upload_media(branded_mp4, obj_key, "video/mp4")

                cand_score = int(cand.get("viral_score") or 82)
                cand["normalized_title"] = normalize_title(cand["title"])
                cand["normalized_url"] = normalize_url(cand["url"])
                cand["entities"] = extract_entities(cand["title"])
                cand["category"] = categorize_story(cand["title"], cand["summary"], language=lang)
                cand["relevance_score"] = cand_score
                cand["verification_status"] = "verified"
                store.upsert_story(cand)

                if lang == "hi":
                    caption = (
                        f"{cand['title']} 👀\n\n"
                        "आप किस साइड हैं? कमेंट में अपनी राय बताओ और अपने ग्रुप चैट में भेज दो 🔥\n\n"
                        f"Via @{cand['handle']} on X (Original Audio)\n"
                        "#TrendingIndia #ViralVideo #HindiNews #LifestyleIndia #ZenNews"
                    )
                else:
                    caption = (
                        f"{cand['title']} 👀\n\n"
                        "Agree or Disagree? Drop Your Take Below & Send This To Your Group Chat 🔥\n\n"
                        f"Via @{cand['handle']} on X (Original Audio)\n"
                        "#ViralVideo #TrendingIndia #PopCulture #LifestyleDebate #ZenNews"
                    )
                store.enqueue_post({
                    "story_id": sid,
                    "language": lang,
                    "category": cand["category"],
                    "score": cand_score,
                    "format": "twitter_reel",
                    "status": "approved",
                    "is_breaking": False,
                    "priority": 5,
                    "payload": {
                        "reel_public_url": public_url,
                        "caption": caption,
                        "audio_name": f"{settings.brand_name} • @{cand['handle']} Original Audio",
                        "has_native_audio": True,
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
