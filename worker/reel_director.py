"""Module 2: 12-Second Animated Multi-Beat Reel Renderer & Category Template Families.

Renders 4 broadcast-grade 1080x1920 HTML/CSS beat frames via Playwright (for crisp
English + Hindi Devanagari typography, safe-zone padding, and editorial layouts),
then assembles them with FFmpeg smooth xfade transitions, supersampled Ken Burns
photo zoom, and mood-matched audio.
"""

from __future__ import annotations

import base64
import html
import io
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from music_and_reel import DEFAULT_FFMPEG, select_music_track

log = logging.getLogger("ignews.reel_director")

CATEGORY_THEMES: dict[str, dict[str, Any]] = {
    "breaking_news": {
        "label_en": "BREAKING NEWS",
        "label_hi": "ब्रेकिंग न्यूज़",
        "accent": (220, 38, 38),
        "accent_hex": "#DC2626",
        "accent_soft": "rgba(220, 38, 38, 0.22)",
        "bg": (11, 13, 20),
        "bg_hex": "#0B0D14",
        "text": (255, 255, 255),
        "pillar": "breaking",
    },
    "indian_politics": {
        "label_en": "INDIAN POLITICS",
        "label_hi": "भारतीय राजनीति",
        "accent": (245, 158, 11),
        "accent_hex": "#F59E0B",
        "accent_soft": "rgba(245, 158, 11, 0.20)",
        "bg": (15, 23, 42),
        "bg_hex": "#0F172A",
        "text": (255, 255, 255),
        "pillar": "politics",
    },
    "geopolitics": {
        "label_en": "GLOBAL GEOPOLITICS",
        "label_hi": "वैश्विक कूटनीति",
        "accent": (59, 130, 246),
        "accent_hex": "#3B82F6",
        "accent_soft": "rgba(59, 130, 246, 0.20)",
        "bg": (9, 13, 22),
        "bg_hex": "#090D16",
        "text": (255, 255, 255),
        "pillar": "global",
    },
    "finance_fintech": {
        "label_en": "FINANCE & FINTECH",
        "label_hi": "अर्थव्यवस्था और फिनटेक",
        "accent": (16, 185, 129),
        "accent_hex": "#10B981",
        "accent_soft": "rgba(16, 185, 129, 0.20)",
        "bg": (10, 17, 16),
        "bg_hex": "#0A1110",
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


def _path_to_data_uri(path: Path | None) -> str:
    if not path or not path.exists():
        return ""
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _decode_image(photo_uri: str = "", photo_path: Path | None = None) -> Image.Image | None:
    """Decode a local path or data URI into an EXIF-oriented RGB Pillow image."""
    try:
        if photo_path and photo_path.exists():
            with Image.open(photo_path) as im:
                return ImageOps.exif_transpose(im).convert("RGB")
        if photo_uri and photo_uri.startswith("data:") and ";base64," in photo_uri:
            raw = base64.b64decode(photo_uri.split(";base64,", 1)[1])
            with Image.open(io.BytesIO(raw)) as im:
                return ImageOps.exif_transpose(im).convert("RGB")
    except Exception as exc:
        log.debug("Could not decode image geometry: %s", exc)
    return None


def _compute_subject_focal_point(img: Image.Image) -> tuple[float, float]:
    """Estimate normalized (fx, fy) subject/face center using skin-tone + edge saliency."""
    sample = img.resize((72, 72), Image.Resampling.BILINEAR)
    ycc = list(sample.convert("YCbCr").getdata())
    w, h = sample.size
    total_w = 0.0
    sum_x = 0.0
    sum_y = 0.0

    for y in range(1, h - 1):
        row = y * w
        ny = y / h
        upper_bias = 1.35 if 0.10 <= ny <= 0.58 else 0.75
        for x in range(1, w - 1):
            lum, cb, cr = ycc[row + x]
            lum_r = ycc[row + x + 1][0]
            lum_d = ycc[row + w + x][0]
            edge = abs(lum - lum_r) + abs(lum - lum_d)
            is_skin = (77 <= cb <= 127) and (133 <= cr <= 173)
            score = (edge * 0.6 + (48.0 if is_skin else 0.0)) * upper_bias
            if score > 6.0:
                total_w += score
                sum_x += (x / w) * score
                sum_y += ny * score

    if total_w <= 1e-6:
        return 0.50, 0.35
    fx = max(0.15, min(0.85, sum_x / total_w))
    fy = max(0.15, min(0.75, sum_y / total_w))
    return fx, fy


def _fit_photo_box(img_w: int, img_h: int, max_w: int = 920, max_h: int = 920) -> tuple[int, int]:
    """Compute exact aspect-preserving display dimensions inside the safe photo stage."""
    if img_w <= 0 or img_h <= 0:
        return max_w, int(max_w * 9 / 16)
    scale = min(max_w / img_w, max_h / img_h)
    return max(1, round(img_w * scale)), max(1, round(img_h * scale))


def _base_html(
    theme: dict[str, Any],
    language: str,
    body_html: str,
    transparent: bool = False,
    include_top_bar: bool = True,
) -> str:
    font_family = (
        "'Noto Sans Devanagari', 'Inter', sans-serif"
        if language == "hi"
        else "'Inter', 'Noto Sans Devanagari', sans-serif"
    )
    display_font = (
        "'Noto Sans Devanagari', 'Playfair Display', serif"
        if language == "hi"
        else "'Playfair Display', 'Inter', serif"
    )
    bg_css = "transparent" if transparent else theme["bg_hex"]
    canvas_bg_css = (
        "transparent"
        if transparent
        else (
            f"radial-gradient(circle at 20% 15%, {theme['accent_soft']}, transparent 55%), "
            f"linear-gradient(170deg, {theme['bg_hex']} 0%, #05070B 100%)"
        )
    )
    return f"""<!DOCTYPE html>
<html lang="{language}">
<head>
<meta charset="utf-8" />
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@500;700;800;900&family=Noto+Sans+Devanagari:wght@500;700;800;900&family=Playfair+Display:wght@700;800;900&display=swap');
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px; height: 1920px; overflow: hidden;
    background: {bg_css}; color: #FFFFFF;
    font-family: {font_family};
  }}
  .canvas {{
    position: relative; width: 1080px; height: 1920px; overflow: hidden;
    background: {canvas_bg_css};
  }}
  .photo-stage {{
    position: absolute; left: 72px; right: 88px; top: 250px; height: 930px;
    display: flex; align-items: center; justify-content: center; z-index: 5;
  }}
  .photo-card {{
    display: flex; align-items: center; justify-content: center;
    max-width: 100%; max-height: 100%;
    border-radius: 26px; overflow: hidden;
    border: 4px solid rgba(255,255,255,0.22);
    box-shadow: 0 28px 72px rgba(0,0,0,0.60);
    background: rgba(10, 12, 18, 0.55);
  }}
  .photo-card img {{
    display: block; width: 100%; height: 100%; object-fit: contain;
  }}
  .bg-photo-blur {{
    position: absolute; inset: -30px; width: calc(100% + 60px); height: calc(100% + 60px);
    object-fit: cover; filter: blur(18px) brightness(0.32) saturate(1.1);
  }}
  .top-bar {{
    position: absolute; top: 0; left: 0; right: 0; height: 14px;
    background: {theme['accent_hex']}; z-index: 20;
  }}
  /* Safe zone: top >= 150px, bottom >= 340px, right >= 120px */
  .safe {{
    position: relative; z-index: 10; width: 100%; height: 100%;
    padding: 165px 125px 350px 76px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .brand-row {{
    display: flex; align-items: center; justify-content: space-between;
  }}
  .brand-pill {{
    display: inline-flex; align-items: center; gap: 14px;
    font-size: 26px; font-weight: 900; letter-spacing: 0.14em; text-transform: uppercase;
    color: #FFFFFF;
  }}
  .brand-dot {{
    width: 14px; height: 14px; border-radius: 50%;
    background: {theme['accent_hex']}; box-shadow: 0 0 18px {theme['accent_hex']};
  }}
  .cat-badge {{
    display: inline-block; padding: 14px 26px; border-radius: 999px;
    background: {theme['accent_hex']}; color: #090B10;
    font-size: 24px; font-weight: 900; letter-spacing: 0.08em; text-transform: uppercase;
  }}
  .headline {{
    font-family: {display_font};
    font-size: 74px; line-height: 1.12; font-weight: 900; letter-spacing: -0.02em;
    color: #FFFFFF; text-shadow: 0 8px 32px rgba(0,0,0,0.55);
  }}
  .headline .hl {{ color: {theme['accent_hex']}; }}
  .subhead {{
    font-size: 38px; line-height: 1.38; font-weight: 600; color: rgba(255,255,255,0.88);
  }}
  .glass-card {{
    background: rgba(12, 16, 26, 0.78);
    border: 2px solid rgba(255,255,255,0.14);
    border-left: 10px solid {theme['accent_hex']};
    border-radius: 26px; padding: 42px 40px;
    backdrop-filter: blur(16px);
    box-shadow: 0 24px 60px rgba(0,0,0,0.45);
  }}
  .bullet-list {{ list-style: none; display: flex; flex-direction: column; gap: 28px; margin-top: 26px; }}
  .bullet-item {{
    display: flex; align-items: flex-start; gap: 18px;
    font-size: 35px; line-height: 1.35; font-weight: 600; color: #F8FAFC;
  }}
  .bullet-num {{
    flex: 0 0 42px; height: 42px; border-radius: 12px;
    background: {theme['accent_hex']}; color: #090B10;
    display: flex; align-items: center; justify-content: center;
    font-size: 22px; font-weight: 900; margin-top: 4px;
  }}
  .lower-third {{
    position: absolute; left: 0; right: 0; bottom: 0; z-index: 12;
    padding: 130px 125px 340px 76px;
    background: linear-gradient(180deg, rgba(6,8,13,0) 0%, rgba(6,8,13,0.78) 38%, rgba(6,8,13,0.96) 100%);
  }}
  .lt-bar {{
    width: 96px; height: 8px; border-radius: 4px;
    background: {theme['accent_hex']}; margin-bottom: 22px;
  }}
  .lt-title {{
    font-family: {display_font};
    font-size: 54px; line-height: 1.16; font-weight: 900; color: #FFFFFF;
  }}
  .footer-cue {{
    display: flex; align-items: center; justify-content: space-between;
    border-top: 1px solid rgba(255,255,255,0.18); padding-top: 26px;
    font-size: 25px; font-weight: 700; color: rgba(255,255,255,0.78);
  }}
  .cta-box {{
    margin-top: 32px; padding: 30px 34px; border-radius: 20px;
    background: {theme['accent_soft']}; border: 2px solid {theme['accent_hex']};
    font-size: 32px; line-height: 1.35; font-weight: 800; color: #FFFFFF;
  }}
</style>
</head>
<body>
  <div class="canvas">
    {"" if not include_top_bar else '<div class="top-bar"></div>'}
    {body_html}
  </div>
</body>
</html>"""


def _render_html_beat_frames(
    beat_dir: Path,
    brief: dict[str, Any],
    photo_uri: str,
    theme_key: str,
    renderer: Any,
    language: str = "en",
    brand_name: str = "ZENNEWS",
    photo_path: Path | None = None,
) -> tuple[list[Path], Path | None]:
    """Render 4 crisp 1080x1920 HTML/CSS beats (+ separate Beat 2 UI overlay) using Playwright."""
    theme = CATEGORY_THEMES.get(theme_key, CATEGORY_THEMES["breaking_news"])
    cat_label = theme["label_hi"] if language == "hi" else theme["label_en"]
    brand_label = f"{brand_name} {'HINDI' if language == 'hi' else ''}".strip()

    raw_h_top = str(brief.get("headline_top") or "").strip()
    raw_h_hl = str(brief.get("headline_highlight") or "").strip()
    plain_headline = f"{raw_h_top} {raw_h_hl}".strip() or "ZENNEWS UPDATE"
    h_top = html.escape(raw_h_top)
    h_hl = html.escape(raw_h_hl)
    full_headline = f"{h_top} <span class='hl'>{h_hl}</span>".strip() or "ZENNEWS UPDATE"
    lt_size = 46 if len(plain_headline) > 85 else 54
    subhead = html.escape(str(brief.get("subheadline") or brief.get("kicker") or "").strip())
    bullets = [html.escape(str(b).strip()) for b in (brief.get("bullets") or []) if str(b).strip()][:3]
    if not bullets and subhead:
        bullets = [subhead]
    cta = html.escape(
        str(brief.get("debate_cta") or ("Follow for daily verified updates" if language == "en" else "रोज़ाना अपडेट के लिए फॉलो करें")).strip()
    )

    decoded_img = _decode_image(photo_uri=photo_uri, photo_path=photo_path)
    if decoded_img is not None:
        fx, fy = _compute_subject_focal_point(decoded_img)
        disp_w, disp_h = _fit_photo_box(decoded_img.width, decoded_img.height, max_w=920, max_h=920)
        card_style = f"width:{disp_w}px;height:{disp_h}px;"
        img_style = f"object-fit:cover;object-position:{fx * 100:.0f}% {fy * 100:.0f}%;"
    else:
        fx, fy = 0.50, 0.35
        card_style = "width:920px;height:620px;"
        img_style = "object-fit:contain;"

    blur_pos = f"object-position:{fx * 100:.0f}% {fy * 100:.0f}%;"
    bg_blur_tag = f'<img class="bg-photo-blur" style="{blur_pos}" src="{photo_uri}" />' if photo_uri else ""
    photo_stage_tag = (
        f'<div class="photo-stage"><div class="photo-card" style="{card_style}">'
        f'<img src="{photo_uri}" style="{img_style}" />'
        f"</div></div>"
        if photo_uri
        else ""
    )

    ctx_label = "मुख्य बिंदु" if language == "hi" else "KEY DEVELOPMENTS"
    why_label = "यह क्यों महत्वपूर्ण है" if language == "hi" else "WHY IT MATTERS"
    watch_cue = "पूरी रिपोर्ट देखें →" if language == "hi" else "WATCH FULL BRIEF →"
    follow_cue = f"@{brand_name.lower()}.daily"

    # Beat 1: Headline Hook
    b1_body = f"""
    {bg_blur_tag}
    <div class="safe">
      <div class="brand-row">
        <div class="brand-pill"><span class="brand-dot"></span>{html.escape(brand_label)}</div>
        <div class="cat-badge">{html.escape(cat_label)}</div>
      </div>
      <div>
        <div class="headline">{full_headline}</div>
        {f'<p class="subhead" style="margin-top:34px;">{subhead}</p>' if subhead else ''}
      </div>
      <div class="footer-cue">
        <span>{watch_cue}</span>
        <span>{html.escape(follow_cue)}</span>
      </div>
    </div>"""

    # Beat 2 Photo Layer: Uncropped framed photo over blurred ambient backdrop (animated in FFmpeg)
    b2_photo_body = f"""
    {bg_blur_tag}
    {photo_stage_tag}"""

    # Beat 2 Fixed UI Overlay: Stationary header + lower-third headline (never clipped by zoompan)
    b2_ui_body = f"""
    <div class="safe" style="justify-content:flex-start;">
      <div class="brand-row">
        <div class="brand-pill"><span class="brand-dot"></span>{html.escape(brand_label)}</div>
        <div class="cat-badge">{html.escape(cat_label)}</div>
      </div>
    </div>
    <div class="lower-third">
      <div class="lt-bar"></div>
      <div class="lt-title" style="font-size:{lt_size}px;">{full_headline}</div>
    </div>"""

    # Beat 3: Key Developments / Context Bullets
    bullets_html = "".join(
        f'<li class="bullet-item"><span class="bullet-num">{idx}</span><span>{b}</span></li>'
        for idx, b in enumerate(bullets, start=1)
    )
    b3_body = f"""
    {bg_blur_tag}
    <div class="safe">
      <div class="brand-row">
        <div class="brand-pill"><span class="brand-dot"></span>{html.escape(brand_label)}</div>
        <div class="cat-badge">{ctx_label}</div>
      </div>
      <div class="glass-card">
        <div style="font-size:24px;font-weight:900;letter-spacing:0.1em;color:{theme['accent_hex']};text-transform:uppercase;">{ctx_label}</div>
        <ul class="bullet-list">{bullets_html}</ul>
      </div>
      <div class="footer-cue">
        <span>{html.escape(cat_label)}</span>
        <span>{html.escape(follow_cue)}</span>
      </div>
    </div>"""

    # Beat 4: Why It Matters + Brand Outro
    b4_body = f"""
    {bg_blur_tag}
    <div class="safe">
      <div class="brand-row">
        <div class="brand-pill"><span class="brand-dot"></span>{html.escape(brand_label)}</div>
        <div class="cat-badge">{why_label}</div>
      </div>
      <div class="glass-card">
        <div style="font-size:24px;font-weight:900;letter-spacing:0.1em;color:{theme['accent_hex']};text-transform:uppercase;">{why_label}</div>
        <p class="subhead" style="margin-top:24px;font-size:40px;color:#FFFFFF;">{subhead or full_headline}</p>
        <div class="cta-box">💬 {cta}</div>
      </div>
      <div class="footer-cue">
        <span>{html.escape(brand_label)}</span>
        <span>{html.escape(follow_cue)}</span>
      </div>
    </div>"""

    beat_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for idx, (body, include_bar) in enumerate(
        ((b1_body, True), (b2_photo_body, False), (b3_body, True), (b4_body, True)),
        start=1,
    ):
        out_p = beat_dir / f"beat_{idx}.png"
        renderer.render_html_to_png(
            _base_html(theme, language, body, include_top_bar=include_bar),
            out_p,
            1080,
            1920,
        )
        paths.append(out_p)

    beat_2_ui = beat_dir / "beat_2_ui.png"
    renderer.render_html_to_png(
        _base_html(theme, language, b2_ui_body, transparent=True, include_top_bar=True),
        beat_2_ui,
        1080,
        1920,
        omit_background=True,
    )
    return paths, beat_2_ui


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/Kohinoor.ttc",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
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


def _render_pillow_fallback_beats(
    beat_dir: Path,
    brief: dict[str, Any],
    photo_path: Path | None,
    theme_key: str,
    language: str = "en",
    brand_name: str = "ZENNEWS",
    photo_uri: str = "",
) -> tuple[list[Path], Path | None]:
    """Fallback Pillow renderer when no Playwright StudioRenderer is available."""
    W, H = 1080, 1920
    theme = CATEGORY_THEMES.get(theme_key, CATEGORY_THEMES["breaking_news"])
    accent, bg, txt_col = theme["accent"], theme["bg"], theme["text"]
    cat_label = theme["label_hi"] if language == "hi" else theme["label_en"]
    headline = f"{brief.get('headline_top', '')} {brief.get('headline_highlight', '')}".strip() or "ZENNEWS UPDATE"
    subhead = str(brief.get("subheadline") or brief.get("kicker") or "").strip()
    cta = str(brief.get("debate_cta") or "Follow @zennews").strip()

    f_badge, f_big, f_med, f_body = _load_font(32, True), _load_font(70, True), _load_font(48, True), _load_font(42, False)
    beat_dir.mkdir(parents=True, exist_ok=True)

    decoded = _decode_image(photo_uri=photo_uri, photo_path=photo_path)
    bg_blur = None
    if decoded is not None:
        fx, fy = _compute_subject_focal_point(decoded)
        fitted_blur = ImageOps.fit(decoded, (W, H), method=Image.Resampling.LANCZOS, centering=(fx, fy))
        blurred = fitted_blur.filter(ImageFilter.GaussianBlur(radius=18))
        bg_blur = Image.blend(blurred, Image.new("RGB", (W, H), bg), alpha=0.62)

    paths: list[Path] = []
    for idx, (label, text, font_use, is_photo_beat) in enumerate([
        (cat_label, headline, f_big, False),
        (cat_label, headline, f_med, True),
        ("KEY DEVELOPMENTS", subhead or headline, f_med, False),
        ("WHY IT MATTERS", cta, f_body, False),
    ], start=1):
        img = bg_blur.copy() if bg_blur is not None else Image.new("RGB", (W, H), bg)
        draw = ImageDraw.Draw(img)
        if is_photo_beat:
            if decoded is not None:
                disp_w, disp_h = _fit_photo_box(decoded.width, decoded.height, max_w=920, max_h=920)
                card = decoded.resize((disp_w, disp_h), Image.Resampling.LANCZOS)
                px = 532 - disp_w // 2
                py = 715 - disp_h // 2
                draw.rounded_rectangle(
                    [(px - 4, py - 4), (px + disp_w + 4, py + disp_h + 4)],
                    radius=22,
                    outline=(255, 255, 255),
                    width=4,
                )
                img.paste(card, (px, py))
        else:
            draw.rectangle([(0, 0), (W, 14)], fill=accent)
            y = 420
            draw.text((80, y - 90), label, font=f_badge, fill=accent)
            for line in _wrap_lines(text, max_chars=24, max_lines=5):
                draw.text((80, y), line, font=font_use, fill=txt_col)
                y += 82
        p = beat_dir / f"beat_{idx}.png"
        img.save(p, "PNG")
        paths.append(p)

    # Transparent stationary UI overlay for Beat 2
    ui_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ui_draw = ImageDraw.Draw(ui_img)
    ui_draw.rectangle([(0, 0), (W, 14)], fill=(*accent, 255))
    ui_draw.text((80, 170), cat_label, font=f_badge, fill=(*accent, 255))
    ui_draw.rectangle([(0, 1260), (W, H)], fill=(*bg, 235))
    ui_draw.rectangle([(76, 1300), (172, 1308)], fill=(*accent, 255))
    y = 1335
    for line in _wrap_lines(headline, max_chars=24, max_lines=4):
        ui_draw.text((76, y), line, font=f_med, fill=(*txt_col, 255))
        y += 66
    beat_2_ui = beat_dir / "beat_2_ui.png"
    ui_img.save(beat_2_ui, "PNG")
    return paths, beat_2_ui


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
    photo_uri: str = "",
    renderer: Any = None,
) -> dict[str, Any]:
    """Assemble a 12-second 4-beat animated 1080x1920 Reel with HTML/CSS beats, xfade transitions & music."""
    theme_key = resolve_template_family(category, is_breaking=is_breaking)
    theme = CATEGORY_THEMES[theme_key]
    music_path, track_name = select_music_track(music_dir, theme["pillar"], cycle_index=cycle_index)

    beat_dir = out_mp4.parent / f"{out_mp4.stem}_beats"
    resolved_uri = photo_uri or _path_to_data_uri(photo_path)

    if renderer is not None:
        beats, beat_2_ui = _render_html_beat_frames(
            beat_dir=beat_dir,
            brief=brief,
            photo_uri=resolved_uri,
            theme_key=theme_key,
            renderer=renderer,
            language=language,
            brand_name=brand_name,
            photo_path=photo_path,
        )
    else:
        beats, beat_2_ui = _render_pillow_fallback_beats(
            beat_dir=beat_dir,
            brief=brief,
            photo_path=photo_path,
            theme_key=theme_key,
            language=language,
            brand_name=brand_name,
            photo_uri=resolved_uri,
        )

    # Smooth 0.35s xfade transitions: 2.5 + 3.5 + 3.55 + 3.5 - 3*0.35 = 12.0s total
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")

    # Zoom Beat 2 photo layer gently (1.00 -> 1.05) around photo stage center (532, 715)
    # so all faces and subjects stay inside the reel while UI overlays remain locked.
    beat2_filter = (
        "[1:v]scale=2160:3840,"
        "zoompan=z='min(1.05,1+0.0005*on)':x='(iw*0.4926)*(1-1/zoom)':y='(ih*0.3724)*(1-1/zoom)':"
        "d=105:s=1080x1920:fps=30,setsar=1,format=yuva420p"
    )
    if beat_2_ui and beat_2_ui.exists():
        beat2_stage = f"{beat2_filter}[v1p];[v1p][5:v]overlay=0:0:shortest=1,setsar=1,fps=30,format=yuva420p[v1];"
    else:
        beat2_stage = f"{beat2_filter}[v1];"

    filter_complex = (
        "[0:v]scale=1080:1920,setsar=1,fps=30,format=yuva420p[v0];"
        + beat2_stage
        + "[2:v]scale=1080:1920,setsar=1,fps=30,format=yuva420p[v2];"
        "[3:v]scale=1080:1920,setsar=1,fps=30,format=yuva420p[v3];"
        "[v0][v1]xfade=transition=smoothleft:duration=0.35:offset=2.15[x01];"
        "[x01][v2]xfade=transition=fade:duration=0.35:offset=5.30[x02];"
        "[x02][v3]xfade=transition=smoothleft:duration=0.35:offset=8.50,format=yuv420p[outv]"
    )

    cmd = [
        ffmpeg_path, "-y",
        "-loop", "1", "-t", "2.50", "-i", str(beats[0]),
        "-i", str(beats[1]),
        "-loop", "1", "-t", "3.55", "-i", str(beats[2]),
        "-loop", "1", "-t", "3.50", "-i", str(beats[3]),
        "-stream_loop", "-1", "-i", str(music_path),
    ]
    if beat_2_ui and beat_2_ui.exists():
        cmd.extend(["-loop", "1", "-t", "3.50", "-i", str(beat_2_ui)])
    cmd.extend([
        "-t", "12.0",
        "-filter_complex", filter_complex,
        "-af", "afade=t=in:st=0:d=0.35,afade=t=out:st=11.15:d=0.85,volume=0.85",
        "-map", "[outv]",
        "-map", "4:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
        "-shortest", "-movflags", "+faststart",
        str(tmp_mp4),
    ])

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
