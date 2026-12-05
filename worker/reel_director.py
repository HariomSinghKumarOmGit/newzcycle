"""Module 2: 12-Second Animated Multi-Beat Reel Renderer & Category Template Families."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from music_and_reel import DEFAULT_FFMPEG, select_music_track

log = logging.getLogger("ignews.reel_director")

CATEGORY_THEMES: dict[str, dict[str, Any]] = {
    "breaking_news": {
        "label": "BREAKING NEWS",
        "accent": (220, 38, 38),
        "bg": (11, 13, 20),
        "text": (255, 255, 255),
        "pillar": "breaking",
    },
    "indian_politics": {
        "label": "INDIAN POLITICS",
        "accent": (245, 158, 11),
        "bg": (15, 23, 42),
        "text": (255, 255, 255),
        "pillar": "politics",
    },
    "geopolitics": {
        "label": "GLOBAL GEOPOLITICS",
        "accent": (37, 99, 235),
        "bg": (9, 13, 22),
        "text": (255, 255, 255),
        "pillar": "global",
    },
    "finance_fintech": {
        "label": "FINANCE & FINTECH",
        "accent": (16, 185, 129),
        "bg": (10, 17, 16),
        "text": (255, 255, 255),
        "pillar": "finance",
    },
}


def resolve_template_family(category: str, is_breaking: bool = False) -> str:
    """Map story category to one of the 4 ZENNEWS visual template families."""
    if is_breaking:
        return "breaking_news"
    cat = (category or "").lower()
    if cat in ("indian_politics", "state_politics"):
        return "indian_politics"
    if cat in ("geopolitics",):
        return "geopolitics"
    if cat in ("finance", "fintech", "business"):
        return "finance_fintech"
    return "indian_politics" if "politic" in cat else "geopolitics"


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


def _wrap_lines(text: str, max_chars: int = 24, max_lines: int = 5) -> list[str]:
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


def _render_beat_frames(
    beat_dir: Path,
    brief: dict[str, Any],
    photo_path: Path | None,
    theme_key: str,
    language: str = "en",
    brand_name: str = "ZENNEWS",
) -> list[Path]:
    """Render 4 1080x1920 PNG cards for the 12s Reel beats (0-2s, 2-5s, 5-9s, 9-12s)."""
    W, H = 1080, 1920
    theme = CATEGORY_THEMES.get(theme_key, CATEGORY_THEMES["breaking_news"])
    accent = theme["accent"]
    bg = theme["bg"]
    txt_col = theme["text"]

    headline = f"{brief.get('headline_top', '')} {brief.get('headline_highlight', '')}".strip() or "ZENNEWS UPDATE"
    subhead = str(brief.get("subheadline") or brief.get("kicker") or "Key developments unfolding now.").strip()
    cta = str(brief.get("debate_cta") or ("Follow @zennews for daily verified updates" if language == "en" else "रोज़ाना अपडेट के लिए @zennews को फॉलो करें")).strip()

    f_badge = _load_font(34, bold=True)
    f_big = _load_font(74, bold=True)
    f_med = _load_font(54, bold=True)
    f_body = _load_font(44, bold=False)
    f_brand = _load_font(46, bold=True)

    beat_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    # Prepare background photo if available
    bg_photo: Image.Image | None = None
    if photo_path and photo_path.exists():
        try:
            with Image.open(photo_path) as im:
                bg_photo = ImageOps.fit(im.convert("RGB"), (W, H), method=Image.Resampling.LANCZOS)
        except Exception:
            bg_photo = None

    # Beat 1 (0-2s): Large Headline Hook
    b1 = Image.new("RGB", (W, H), bg)
    d1 = ImageDraw.Draw(b1)
    d1.rectangle([(0, 0), (W, 24)], fill=accent)
    d1.rectangle([(80, 220), (80 + 460, 290)], fill=accent)
    d1.text((104, 234), theme["label"], font=f_badge, fill=(10, 12, 18))
    y = 380
    for line in _wrap_lines(headline, max_chars=22, max_lines=6):
        d1.text((80, y), line, font=f_big, fill=txt_col)
        y += 96
    d1.text((80, 1700), f"{brand_name} {'HINDI' if language == 'hi' else ''}".strip(), font=f_brand, fill=accent)
    p1 = beat_dir / "beat_1.png"
    b1.save(p1, "PNG")
    paths.append(p1)

    # Beat 2 (2-5s): Main News Photograph + Lower-third
    b2 = bg_photo.copy() if bg_photo else Image.new("RGB", (W, H), bg)
    b2_rgba = b2.convert("RGBA")
    ov2 = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d2 = ImageDraw.Draw(ov2)
    d2.rectangle([(0, 1340), (W, H)], fill=(*bg, 225))
    d2.rectangle([(0, 1340), (W, 1348)], fill=(*accent, 255))
    y = 1390
    for line in _wrap_lines(headline, max_chars=30, max_lines=3):
        d2.text((70, y), line, font=f_med, fill=(*txt_col, 255))
        y += 72
    p2 = beat_dir / "beat_2.png"
    Image.alpha_composite(b2_rgba, ov2).convert("RGB").save(p2, "PNG")
    paths.append(p2)

    # Beat 3 (5-9s): Context / Key Stat
    b3_base = bg_photo.copy() if bg_photo else Image.new("RGB", (W, H), bg)
    b3_rgba = b3_base.convert("RGBA")
    ov3 = Image.new("RGBA", (W, H), (*bg, 210))
    d3 = ImageDraw.Draw(ov3)
    d3.rectangle([(80, 320), (80 + 380, 386)], fill=(*accent, 255))
    d3.text((104, 332), "KEY CONTEXT", font=f_badge, fill=(10, 12, 18, 255))
    y = 460
    for line in _wrap_lines(subhead, max_chars=28, max_lines=7):
        d3.text((80, y), line, font=f_med, fill=(*txt_col, 255))
        y += 78
    p3 = beat_dir / "beat_3.png"
    Image.alpha_composite(b3_rgba, ov3).convert("RGB").save(p3, "PNG")
    paths.append(p3)

    # Beat 4 (9-12s): Why It Matters + ZENNEWS Identity
    b4 = Image.new("RGB", (W, H), bg)
    d4 = ImageDraw.Draw(b4)
    d4.rectangle([(80, 420), (80 + 420, 486)], fill=accent)
    d4.text((104, 432), "WHY IT MATTERS", font=f_badge, fill=(10, 12, 18))
    y = 560
    for line in _wrap_lines(cta, max_chars=30, max_lines=5):
        d4.text((80, y), line, font=f_body, fill=txt_col)
        y += 66
    d4.rectangle([(80, 1500), (W - 80, 1506)], fill=accent)
    d4.text((80, 1550), f"{brand_name} {'HINDI' if language == 'hi' else ''}".strip(), font=f_brand, fill=accent)
    p4 = beat_dir / "beat_4.png"
    b4.save(p4, "PNG")
    paths.append(p4)

    return paths


def build_12s_multibeat_reel(
    out_mp4: Path,
    brief: dict[str, Any],
    photo_path: Path | None,
    music_dir: Path,
    category: str = "national_news",
    is_breaking: bool = False,
    language: str = "en",
    brand_name: str = "ZENNEWS",
    cycle_index: int = 0,
    ffmpeg_path: str = DEFAULT_FFMPEG,
) -> dict[str, Any]:
    """Assemble a 12-second 4-beat animated 1080x1920 Reel with mood-matched music."""
    theme_key = resolve_template_family(category, is_breaking=is_breaking)
    theme = CATEGORY_THEMES[theme_key]
    music_path, track_name = select_music_track(music_dir, theme["pillar"], cycle_index=cycle_index)

    beat_dir = out_mp4.parent / f"{out_mp4.stem}_beats"
    beats = _render_beat_frames(beat_dir, brief, photo_path, theme_key, language=language, brand_name=brand_name)

    # Durations: 0-2s (2.0s), 2-5s (3.0s with zoom), 5-9s (4.0s), 9-12s (3.0s) = 12.0s total
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")

    filter_complex = (
        "[0:v]scale=1080:1920,setsar=1,fps=30[v0];"
        "[1:v]scale=1140:2026,zoompan=z='min(1.06,1+0.0006*on)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=90:s=1080x1920:fps=30,setsar=1[v1];"
        "[2:v]scale=1080:1920,setsar=1,fps=30[v2];"
        "[3:v]scale=1080:1920,setsar=1,fps=30[v3];"
        "[v0][v1][v2][v3]concat=n=4:v=1:a=0,format=yuv420p[outv]"
    )

    cmd = [
        ffmpeg_path, "-y",
        "-loop", "1", "-t", "2.0", "-i", str(beats[0]),
        "-loop", "1", "-t", "3.0", "-i", str(beats[1]),
        "-loop", "1", "-t", "4.0", "-i", str(beats[2]),
        "-loop", "1", "-t", "3.0", "-i", str(beats[3]),
        "-stream_loop", "-1", "-i", str(music_path),
        "-t", "12.0",
        "-filter_complex", filter_complex,
        "-af", "afade=t=in:st=0:d=0.35,afade=t=out:st=11.15:d=0.85,volume=0.85",
        "-map", "[outv]",
        "-map", "4:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
        "-shortest", "-movflags", "+faststart",
        str(tmp_mp4),
    ]

    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=120)
    shutil.rmtree(beat_dir, ignore_errors=True)
    if res.returncode != 0 or not tmp_mp4.exists() or tmp_mp4.stat().st_size < 20_000:
        tmp_mp4.unlink(missing_ok=True)
        raise RuntimeError(f"FFmpeg 12s multibeat reel failed: {res.stderr[-400:]}")

    tmp_mp4.replace(out_mp4)
    return {
        "reel_mp4": out_mp4,
        "music_track": track_name,
        "duration_seconds": 12.0,
        "template_family": theme_key,
    }
