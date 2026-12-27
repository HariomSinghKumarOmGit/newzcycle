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
        "'Inter', 'Montserrat', 'Noto Sans Devanagari', sans-serif"
        if language == "en"
        else "'Noto Sans Devanagari', 'Inter', sans-serif"
    )
    bg_css = "transparent" if transparent else "#000000"
    canvas_bg_css = "transparent" if transparent else "#000000"
    return f"""<!DOCTYPE html>
<html lang="{language}">
<head>
<meta charset="utf-8" />
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@600;700;800;900&family=Montserrat:wght@700;800;900&family=Noto+Sans+Devanagari:wght@600;700;800;900&family=Oswald:wght@700&display=swap');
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
  .top-accent {{
    position: absolute; top: 0; left: 0; right: 0; height: 10px;
    background: #F5E628; z-index: 20;
  }}
  /* Active 9:16 Reels safe zone (news-typography-system): top >= 220px, bottom >= 340px, side >= 64px */
  .hook-zone {{
    position: absolute; left: 64px; right: 64px; top: 278px; min-height: 170px;
    display: flex; flex-direction: column; align-items: center; justify-content: flex-end;
    text-align: center; gap: 14px; z-index: 12; padding-bottom: 20px;
  }}
  .hook-pill {{
    display: inline-block; background: #C8102E; color: #FFFFFF;
    font-family: 'Oswald', 'Noto Sans Devanagari', sans-serif;
    font-size: 22px; font-weight: 700; letter-spacing: 0.10em; text-transform: uppercase;
    padding: 6px 20px; border-radius: 999px;
  }}
  .hook-text {{
    font-size: 46px; line-height: 1.18; font-weight: 900; letter-spacing: -0.02em;
    color: #FFFFFF; text-wrap: balance;
  }}
  .hook-text .yh {{ color: #F5E628; }}
  .hook-text .rh {{ color: #FF4D5E; }}
  .media-stage {{
    position: absolute; left: 64px; right: 64px; top: 472px; height: 740px;
    display: flex; align-items: center; justify-content: center;
    overflow: hidden; border-radius: 22px; background: #0D0D10; z-index: 6;
    border: 2px solid rgba(255,255,255,0.16);
  }}
  .media-stage img {{
    width: 100%; height: 100%; object-fit: contain; object-position: center center;
    filter: contrast(1.05) saturate(1.06);
  }}
  .wm-strip {{
    position: absolute; left: 50%; transform: translateX(-50%); top: 1164px;
    font-family: 'Montserrat', sans-serif; font-size: 19px; font-weight: 800;
    letter-spacing: 0.24em; text-transform: uppercase;
    color: rgba(255,255,255,0.82); text-shadow: 0 2px 10px rgba(0,0,0,0.9); z-index: 14;
  }}
  .bot-zone {{
    position: absolute; left: 64px; right: 64px; top: 1244px; bottom: 340px;
    display: flex; flex-direction: column; align-items: center; justify-content: flex-start;
    text-align: center; gap: 18px; z-index: 12;
  }}
  .payoff-text {{
    font-size: 34px; line-height: 1.30; font-weight: 800; color: #FFFFFF;
  }}
  .payoff-text .yh {{ color: #F5E628; }}
  .cta-pill {{
    display: inline-block; background: #F5E628; color: #0A0A0A;
    font-size: 27px; font-weight: 900; padding: 14px 30px; border-radius: 999px;
    box-shadow: 0 12px 30px rgba(245,230,40,0.28);
  }}
  .brand-foot {{
    font-family: 'Montserrat', sans-serif; font-size: 20px; font-weight: 800;
    letter-spacing: 0.16em; text-transform: uppercase; color: rgba(255,255,255,0.68);
  }}
  .cta-card {{
    width: 100%; padding: 46px 40px; border-radius: 26px;
    background: #111115; border: 4px solid #F5E628;
    display: flex; flex-direction: column; align-items: center; text-align: center; gap: 26px;
    box-shadow: 0 24px 60px rgba(245,230,40,0.14);
  }}
  .poll-tag {{
    position: absolute; top: 220px; right: 64px;
    background: rgba(245,230,40,0.16); border: 2px solid #F5E628; color: #F5E628;
    font-family: 'Montserrat', 'Noto Sans Devanagari', sans-serif;
    font-size: 19px; font-weight: 900; letter-spacing: 0.08em; text-transform: uppercase;
    padding: 7px 18px; border-radius: 999px; z-index: 16;
  }}
  .poll-mini {{
    display: flex; align-items: center; justify-content: center; gap: 14px;
    width: 100%; margin-top: 4px;
  }}
  .pm-pill {{
    padding: 10px 22px; border-radius: 999px; font-size: 24px; font-weight: 900;
    letter-spacing: 0.03em; white-space: nowrap;
  }}
  .pm-a {{ background: #F5E628; color: #0A0A0A; }}
  .pm-b {{ background: #C8102E; color: #FFFFFF; }}
  .poll-q {{
    font-size: 46px; line-height: 1.18; font-weight: 900; color: #F5E628;
    text-wrap: balance;
  }}
  .poll-grid {{
    display: grid; grid-template-columns: 1fr 1fr; gap: 18px; width: 100%;
  }}
  .poll-btn {{
    padding: 28px 18px; border-radius: 20px;
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px;
    font-weight: 900; text-align: center;
  }}
  .poll-btn .key {{
    width: 48px; height: 48px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-family: 'Montserrat', sans-serif; font-size: 26px; font-weight: 900;
  }}
  .poll-btn .lbl {{ font-size: 30px; line-height: 1.18; }}
  .btn-a {{ background: #F5E628; color: #0A0A0A; }}
  .btn-a .key {{ background: #0A0A0A; color: #F5E628; }}
  .btn-b {{ background: #C8102E; color: #FFFFFF; }}
  .btn-b .key {{ background: #FFFFFF; color: #C8102E; }}
  .engage-row {{
    display: flex; align-items: center; justify-content: center; gap: 22px; flex-wrap: wrap;
    font-size: 24px; font-weight: 800; color: rgba(255,255,255,0.88);
    padding-top: 12px; border-top: 1px solid rgba(255,255,255,0.16); width: 100%;
  }}
</style>
</head>
<body>
  <div class="canvas">
    {"" if not include_top_bar else '<div class="top-accent"></div>'}
    {body_html}
  </div>
</body>
</html>"""


def _highlight_snippet(raw_text: str, phrase: str, cls: str = "yh") -> str:
    txt = str(raw_text or "")
    target = str(phrase or "").strip()
    if not target or target.lower() not in txt.lower():
        return html.escape(txt)
    idx = txt.lower().find(target.lower())
    return (
        html.escape(txt[:idx])
        + f'<span class="{cls}">'
        + html.escape(txt[idx : idx + len(target)])
        + "</span>"
        + html.escape(txt[idx + len(target) :])
    )


def _render_html_beat_frames(
    beat_dir: Path,
    brief: dict[str, Any],
    photo_uri: str,
    theme_key: str,
    renderer: Any,
    language: str = "en",
    brand_name: str = "ZENNEWS",
    photo_path: Path | None = None,
    photo2_uri: str = "",
) -> tuple[list[Path], Path | None]:
    """Render 3 punchy @thedearcrush-style pure-black 1080x1920 Reel beats (+ stationary hook UI overlay)."""
    theme = CATEGORY_THEMES.get(theme_key, CATEGORY_THEMES["breaking_news"])
    kicker = html.escape(str(brief.get("kicker") or (theme["label_hi"] if language == "hi" else theme["label_en"])).replace("•", "·"))
    brand_upper = html.escape((brand_name or "ZENNEWS").strip().upper())
    follow_cue = html.escape(f"@{brand_name.lower().strip()}.daily")

    raw_hook = str(brief.get("reel_hook_line") or "").strip()
    if not raw_hook:
        ch = str(brief.get("card_headline") or f"{brief.get('headline_top', '')} {brief.get('headline_highlight', '')}".strip())
        em = str(brief.get("card_emoji") or "").strip()
        raw_hook = f"{ch} {em}".strip()
    hl_words = [str(w).strip() for w in (brief.get("highlight_words") or []) if str(w).strip()]
    hook_hl = next((w for w in hl_words if w.lower() in raw_hook.lower()), "")
    if not hook_hl:
        h_parts = raw_hook.split()
        hook_hl = " ".join(h_parts[:2]) if len(h_parts) >= 3 else ""
    hook_html = _highlight_snippet(raw_hook, hook_hl, cls="yh")
    hook_sz = 38 if len(raw_hook) > 78 else (42 if len(raw_hook) > 56 else 47)

    bot_raw = str(brief.get("bottom_bar_text") or brief.get("subheadline") or "").strip()
    bot_hl = str(brief.get("bottom_highlight") or "").strip()
    bot_html = _highlight_snippet(bot_raw, bot_hl, cls="yh")

    cta_raw = str(brief.get("debate_cta") or ("Send This To Your Group Chat 💀" if language == "en" else "अपने दोस्त को भेजो और राय बताओ 🔥")).strip()
    cta_esc = html.escape(cta_raw)

    poll_q = html.escape(str(brief.get("poll_question") or ("आपकी राय क्या है?" if language == "hi" else "What's Your Take?")).strip())
    raw_a = str(brief.get("poll_option_a") or ("सहमत 👍" if language == "hi" else "AGREE 👍")).strip()
    raw_b = str(brief.get("poll_option_b") or ("असहमत 👎" if language == "hi" else "DISAGREE 👎")).strip()
    # Avoid low-contrast same-color emojis (red ❌ on crimson #C8102E, yellow emojis on yellow #F5E628)
    raw_a = raw_a.replace("⚠", "").replace("💛", "").replace("⭐", "🔥").strip()
    raw_b = raw_b.replace("❌", "👎").replace("🔴", "👎").replace("🚫", "👎").strip()
    poll_a = html.escape(raw_a)
    poll_b = html.escape(raw_b)
    vote_hint = html.escape("वोट करो: A या B 👇" if language == "hi" else "VOTE A OR B 👇")
    comment_hint = html.escape("💬 कमेंट में \"A\" या \"B\" लिखो 👇" if language == "hi" else "💬 Comment \"A\" or \"B\" Below 👇")
    save_share_cue = html.escape("🔖 सेव करो  •  ↗️ दोस्त को भेजो" if language == "hi" else "🔖 Save This  •  ↗️ Send To Group Chat")

    # STRICT ZERO PHOTO REUSE: Beat 2 only displays photo2_uri if genuinely distinct from photo_uri!
    second_img = photo2_uri if (photo2_uri and photo2_uri != photo_uri) else ""
    bullets_clean = [html.escape(str(b).strip()) for b in (brief.get("bullets") or []) if str(b).strip()][:3]

    # Beat 1 Photo Layer (kinetic zoom in FFmpeg) — pure black background + centered uncropped photo
    b1_photo_body = f"""
    <div class="media-stage" style="border-color:rgba(245,230,40,0.42);">
      {f'<img src="{photo_uri}" />' if photo_uri else ''}
    </div>"""

    # Stationary UI Overlay (always visible at frame 0.0s — zero intro delay + interactive teaser!)
    b1_ui_body = f"""
    <div class="poll-tag">{vote_hint}</div>
    <div class="hook-zone">
      <div class="hook-pill">{kicker}</div>
      <div class="hook-text" style="font-size:{hook_sz}px;">{hook_html}</div>
    </div>
    <div class="wm-strip">— {brand_upper} —</div>
    <div class="bot-zone">
      <div class="payoff-text" style="font-size:31px;color:rgba(255,255,255,0.90);">{bot_html}</div>
      <div class="brand-foot">{follow_cue}</div>
    </div>"""

    # Beat 2: Distinct 2nd photo OR high-contrast Key Facts text card (NEVER reuse photo 1!)
    if second_img:
        b2_stage = f'<div class="media-stage"><img src="{second_img}" /></div><div class="wm-strip">— {brand_upper} —</div>'
    else:
        fact_items = "".join(
            f'<div style="display:flex;align-items:flex-start;gap:16px;background:#141418;border-left:8px solid #F5E628;border-radius:16px;padding:24px;text-align:left;">'
            f'<span style="flex:0 0 44px;height:44px;border-radius:12px;background:#F5E628;color:#0A0A0A;display:flex;align-items:center;justify-content:center;font-weight:900;font-size:24px;">{i}</span>'
            f'<span style="font-size:30px;font-weight:700;line-height:1.34;color:#FFFFFF;">{txt}</span></div>'
            for i, txt in enumerate(bullets_clean or [bot_raw], start=1)
        )
        b2_stage = (
            f'<div class="media-stage" style="background:#000000;border:none;flex-direction:column;gap:20px;padding:10px 4px;">'
            f'{fact_items}</div>'
        )
    b2_body = f"""
    <div class="poll-tag">{vote_hint}</div>
    <div class="hook-zone">
      <div class="hook-pill" style="background:#F5E628;color:#0A0A0A;">{kicker}</div>
      <div class="hook-text" style="font-size:{hook_sz}px;">{hook_html}</div>
    </div>
    {b2_stage}
    <div class="bot-zone">
      <div class="payoff-text" style="font-size:31px;">{bot_html}</div>
      <div class="poll-mini">
        <span class="pm-pill pm-a">A: {poll_a}</span>
        <span style="font-weight:900;font-size:22px;color:#FFFFFF;">VS</span>
        <span class="pm-pill pm-b">B: {poll_b}</span>
      </div>
    </div>"""

    # Beat 3: Full Interactive Vote A vs B Poll + Save/DM-Share Card on pure black
    b3_body = f"""
    <div class="hook-zone">
      <div class="hook-pill">{kicker}</div>
      <div class="hook-text" style="font-size:{hook_sz}px;">{hook_html}</div>
    </div>
    <div class="media-stage" style="background:#000000;border:none;padding:0 12px;">
      <div class="cta-card">
        <div class="poll-q">{poll_q}</div>
        <div class="poll-grid">
          <div class="poll-btn btn-a"><span class="key">A</span><span class="lbl">{poll_a}</span></div>
          <div class="poll-btn btn-b"><span class="key">B</span><span class="lbl">{poll_b}</span></div>
        </div>
        <div class="cta-pill">{comment_hint}</div>
        <div class="engage-row"><span>{save_share_cue}</span></div>
        <div class="brand-foot" style="font-size:22px;color:#F5E628;">— {brand_upper} —</div>
      </div>
    </div>
    <div class="bot-zone">
      <div class="brand-foot">{'रोज़ाना वायरल खबरों के लिए फॉलो करें ' + follow_cue if language == 'hi' else 'FOLLOW FOR DAILY BUZZ • ' + follow_cue}</div>
    </div>"""

    beat_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for idx, (body, include_bar) in enumerate(
        ((b1_photo_body, False), (b2_body, True), (b3_body, True)),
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

    beat_1_ui = beat_dir / "beat_1_ui.png"
    renderer.render_html_to_png(
        _base_html(theme, language, b1_ui_body, transparent=True, include_top_bar=True),
        beat_1_ui,
        1080,
        1920,
        omit_background=True,
    )
    return paths, beat_1_ui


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
    photo2_uri: str = "",
) -> dict[str, Any]:
    """Assemble a snappy 8-second 3-beat @thedearcrush-style pure-black Reel with hook pinned at frame 0."""
    theme_key = resolve_template_family(category, is_breaking=is_breaking)
    theme = CATEGORY_THEMES[theme_key]
    music_path, track_name = select_music_track(music_dir, theme["pillar"], cycle_index=cycle_index)

    beat_dir = out_mp4.parent / f"{out_mp4.stem}_beats"
    resolved_uri = photo_uri or _path_to_data_uri(photo_path)

    if renderer is not None:
        beats, beat_1_ui = _render_html_beat_frames(
            beat_dir=beat_dir,
            brief=brief,
            photo_uri=resolved_uri,
            theme_key=theme_key,
            renderer=renderer,
            language=language,
            brand_name=brand_name,
            photo_path=photo_path,
            photo2_uri=photo2_uri,
        )
        # Fast-cut 8.0s pacing: 2.9 + 2.8 + 2.8 - 2*0.25 = 8.0s (hook visible at 0.0s!)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")

        beat1_filter = (
            "[0:v]scale=2160:3840,"
            "zoompan=z='min(1.06,1+0.0007*on)':x='(iw*0.50)*(1-1/zoom)':y='(ih*0.45)*(1-1/zoom)':"
            "d=87:s=1080x1920:fps=30,setsar=1,format=yuva420p"
        )
        if beat_1_ui and beat_1_ui.exists():
            beat1_stage = f"{beat1_filter}[v0p];[v0p][4:v]overlay=0:0:shortest=1,setsar=1,fps=30,format=yuva420p[v0];"
        else:
            beat1_stage = f"{beat1_filter}[v0];"

        filter_complex = (
            beat1_stage
            + "[1:v]scale=1080:1920,setsar=1,fps=30,format=yuva420p[v1];"
            + "[2:v]scale=1080:1920,setsar=1,fps=30,format=yuva420p[v2];"
            + "[v0][v1]xfade=transition=fade:duration=0.25:offset=2.65[x01];"
            + "[x01][v2]xfade=transition=smoothleft:duration=0.25:offset=5.20,format=yuv420p[outv]"
        )

        cmd = [
            ffmpeg_path, "-y",
            "-i", str(beats[0]),
            "-loop", "1", "-t", "2.80", "-i", str(beats[1]),
            "-loop", "1", "-t", "2.80", "-i", str(beats[2]),
            "-stream_loop", "-1", "-i", str(music_path),
        ]
        if beat_1_ui and beat_1_ui.exists():
            cmd.extend(["-loop", "1", "-t", "2.95", "-i", str(beat_1_ui)])
        cmd.extend([
            "-t", "8.0",
            "-filter_complex", filter_complex,
            "-af", "afade=t=in:st=0:d=0.25,afade=t=out:st=7.25:d=0.75,volume=0.88",
            "-map", "[outv]",
            "-map", "3:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
            "-shortest", "-movflags", "+faststart",
            str(tmp_mp4),
        ])

        res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=120)
        shutil.rmtree(beat_dir, ignore_errors=True)
        if res.returncode != 0 or not tmp_mp4.exists() or tmp_mp4.stat().st_size < 20_000:
            tmp_mp4.unlink(missing_ok=True)
            raise RuntimeError(f"FFmpeg 8s black-frame reel failed: {res.stderr[-400:]}")

        tmp_mp4.replace(out_mp4)
        return {
            "reel_mp4": out_mp4,
            "music_track": track_name,
            "duration_seconds": 8.0,
            "template_family": "black_hook_reel",
        }

    beats, beat_2_ui = _render_pillow_fallback_beats(
        beat_dir=beat_dir,
        brief=brief,
        photo_path=photo_path,
        theme_key=theme_key,
        language=language,
        brand_name=brand_name,
        photo_uri=resolved_uri,
    )

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")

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
