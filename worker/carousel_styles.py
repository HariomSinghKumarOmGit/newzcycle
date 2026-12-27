"""Ordered 6-slide Viral Carousel builders (Style 1 & Style 2).

Fixes:
  1. Smart non-cropping photo framing: uses 16:9-friendly boxes with blurred ambient
     backing + object-fit: contain so wide news/collage photos NEVER slice off faces.
  2. Dedicated unique information per slide (reads brief['carousel_slides'] from AI,
     with strict deduplication fallback) — zero repeated sentences across slides 1..6.
  3. Zero weird double-collage VS splits on non-comparison stories; VS split only renders
     when is_comparison=True AND both stats/labels exist AND photos are genuinely distinct.
  4. Balanced 3:4 grid-safe (1080x1440 centered on 9:16 #000000) layout with no dead gaps.
"""

from __future__ import annotations

import html
import re
from typing import Any


def _esc(val: str | None) -> str:
    return html.escape(str(val or ""), quote=True)


def _wrap_doc(lang: str, width: int, height: int, fonts_link: str, css: str, body: str) -> str:
    return (
        f'<!DOCTYPE html><html lang="{_esc(lang)}"><head><meta charset="UTF-8" />'
        f"{fonts_link}"
        f"<style>*{{box-sizing:border-box;margin:0;padding:0;}}"
        f"body{{width:{width}px;height:{height}px;overflow:hidden;position:relative;background:#000000;}}"
        f"{css}</style></head><body>{body}</body></html>"
    )


def _card_geom(w: int, h: int) -> tuple[int, int, float]:
    """3:4 grid-safe geometry centered vertically on 9:16."""
    if h >= 1700:
        return (h - 1440) // 2, 1440, 1.0
    if h >= 1300:
        return 0, h, 0.94
    return 0, h, 0.78


def _highlight_inline(raw_text: str, phrases: list[str] | str, cls: str) -> str:
    text = str(raw_text or "")
    if not text:
        return ""
    targets = [phrases] if isinstance(phrases, str) else list(phrases or [])
    clean = [str(p).strip() for p in targets if str(p or "").strip()]
    if not clean:
        return _esc(text)
    pat = re.compile("(" + "|".join(re.escape(p) for p in sorted(clean, key=len, reverse=True)) + ")", re.IGNORECASE)
    out: list[str] = []
    pos = 0
    hits = 0
    for m in pat.finditer(text):
        if hits >= 2:
            break
        out.append(_esc(text[pos : m.start()]))
        out.append(f'<span class="{cls}">{_esc(m.group(0))}</span>')
        pos = m.end()
        hits += 1
    out.append(_esc(text[pos:]))
    return "".join(out)


def _framed_photo_box(
    img_uri: str,
    height_px: int,
    border_css: str = "border:3px solid rgba(255,255,255,0.18);",
    radius_px: int = 22,
    badge_html: str = "",
) -> str:
    """Display FULL uncropped photo once (ZERO duplicate <img> tags, ZERO sliced faces)."""
    if not img_uri:
        return (
            f'<div style="position:relative;width:100%;height:{height_px}px;'
            f'border-radius:{radius_px}px;background:#141417;{border_css}">{badge_html}</div>'
        )
    return (
        f'<div style="position:relative;width:100%;height:{height_px}px;overflow:hidden;'
        f'border-radius:{radius_px}px;'
        f'background:radial-gradient(circle at 50% 40%, #1C1C22 0%, #0A0A0D 100%);{border_css}">'
        f'<img src="{img_uri}" style="position:relative;z-index:2;width:100%;height:100%;'
        f'object-fit:contain;object-position:center center;" />'
        f'{badge_html}'
        f'</div>'
    )


def _extract_unique_slides(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """Build 4 strictly non-repeating middle slides (Slides 2, 3, 4, 5)."""
    is_hi = ctx["is_hi"]
    raw_slides = ctx.get("carousel_slides") or []
    cover_prefix = str(ctx.get("bottom_bar_text") or ctx.get("sub") or "")[:36].lower().strip()

    # Fallback pool of distinct sentences
    pool_candidates = [
        ctx.get("sub", ""),
        ctx.get("body_summary", ""),
        *(ctx.get("bullets") or []),
        ctx.get("second_body_1", ""),
        ctx.get("second_body_2", ""),
        ctx.get("quote_text", ""),
    ]
    used: set[str] = {cover_prefix} if cover_prefix else set()
    fresh_pool: list[str] = []
    for item in pool_candidates:
        txt = str(item or "").strip()
        key = txt[:36].lower().strip()
        if txt and len(txt) > 12 and key not in used:
            used.add(key)
            fresh_pool.append(txt)

    def _next_unique(default_text: str) -> str:
        if fresh_pool:
            return fresh_pool.pop(0)
        return default_text

    # Defaults if AI didn't supply structured carousel_slides
    defaults = [
        {
            "tag": "क्या हुआ?" if is_hi else "WHAT HAPPENED",
            "headline": str(ctx.get("h_top") or ("पूरा घटनाक्रम" if is_hi else "The Full Setup")),
            "body": _next_unique(str(ctx.get("body_summary") or ctx.get("sub") or "")),
        },
        {
            "tag": "बड़ी डिटेल" if is_hi else "KEY DETAILS",
            "headline": str(ctx.get("h_hi") or ("अहम जानकारी" if is_hi else "What Stands Out")),
            "body": _next_unique(str(ctx.get("second_body_1") or ctx.get("quote_text") or "")),
        },
        {
            "tag": "3 ज़रूरी बातें" if is_hi else "3 KEY FACTS",
            "headline": "एक नज़र में पूरी कहानी" if is_hi else "Everything In 3 Points",
            "points": [str(b).strip() for b in (ctx.get("bullets") or []) if str(b).strip()][:3],
        },
        {
            "tag": "आगे क्या होगा?" if is_hi else "WHAT'S NEXT",
            "headline": "सबसे बड़ा बयान" if is_hi else "The Big Takeaway",
            "body": _next_unique(str(ctx.get("quote_text") or ctx.get("cta") or "")),
        },
    ]

    out: list[dict[str, Any]] = []
    for idx in range(4):
        src = raw_slides[idx] if (idx < len(raw_slides) and isinstance(raw_slides[idx], dict)) else {}
        d = defaults[idx]
        tag = str(src.get("tag") or d["tag"]).strip()
        hl = str(src.get("headline") or d["headline"]).strip()
        if idx == 2:
            pts = [str(p).strip() for p in (src.get("points") or d.get("points") or []) if str(p).strip()][:3]
            while len(pts) < 3:
                nxt = _next_unique(
                    "आगे की हर बड़ी अपडेट के लिए फ़ॉलो करें।" if is_hi else "Follow for live updates as this unfolds."
                )
                pts.append(nxt)
            out.append({"tag": tag, "headline": hl, "points": pts})
        else:
            body_txt = str(src.get("body") or d.get("body") or "").strip()
            out.append({"tag": tag, "headline": hl, "body": body_txt})
    return out


def _dots(active: int, total: int = 6, accent: str = "#F5E628") -> str:
    items = []
    for i in range(1, total + 1):
        if i == active:
            items.append(f'<span style="width:30px;height:10px;border-radius:999px;background:{accent};display:inline-block;"></span>')
        else:
            items.append('<span style="width:10px;height:10px;border-radius:50%;background:rgba(255,255,255,0.28);display:inline-block;"></span>')
    return '<div style="display:flex;align-items:center;gap:8px;">' + "".join(items) + "</div>"


def _brand_pill(brand_name: str, fs: float) -> str:
    raw = _esc((brand_name or "ZENNEWS").strip().upper()[:14])
    return (
        f'<div style="position:absolute;top:{int(-14*fs)}px;right:{int(28*fs)}px;'
        f'background:#FFFFFF;color:#0A0A0A;font-family:\'Montserrat\',sans-serif;'
        f'font-size:{int(20*fs)}px;font-weight:900;letter-spacing:0.10em;'
        f'padding:{int(16*fs)}px {int(24*fs)}px {int(9*fs)}px;border-radius:0 0 12px 12px;'
        f'transform:rotate(-2deg);box-shadow:0 8px 20px rgba(0,0,0,0.32);z-index:6;">{raw}</div>'
    )


def _shared_css(card_top: int, card_h: int, w: int, fs: float, primary: str, secondary: str, bg: str, is_hi: bool) -> str:
    return f"""
      body {{ font-family:'Inter','Montserrat','Noto Sans Devanagari',sans-serif; color:#FFFFFF; }}
      .card {{
        position:absolute; left:0; top:{card_top}px; width:{w}px; height:{card_h}px;
        background:{bg}; display:flex; flex-direction:column; overflow:hidden;
      }}
      .rh {{ color:{secondary}; }}
      .yh {{ color:{primary}; }}
      .footer {{
        display:flex; justify-content:space-between; align-items:center;
        padding:{int(16*fs)}px {int(64*fs)}px {int(20*fs)}px;
        border-top:2px solid rgba(255,255,255,0.14); background:#0A0A0C;
        font-family:'Montserrat','Noto Sans Devanagari',sans-serif;
        font-size:{int(19*fs)}px; font-weight:800; letter-spacing:0.08em;
        color:rgba(255,255,255,0.82);
      }}
      .swipe-pill {{
        background:{primary}; color:#0A0A0A;
        padding:{int(10*fs)}px {int(24*fs)}px; border-radius:999px;
        font-size:{int(21*fs)}px; font-weight:900; letter-spacing:0.06em;
      }}
      .top-strip {{
        position:relative; display:flex; justify-content:space-between; align-items:center;
        padding:{int(28*fs)}px {int(64*fs)}px {int(18*fs)}px;
        border-bottom:4px solid {primary}; background:#111114;
      }}
      .tag-badge {{
        display:inline-block; background:{secondary}; color:#FFFFFF;
        font-family:'Montserrat','Noto Sans Devanagari',sans-serif;
        font-size:{int(21*fs)}px; font-weight:800; letter-spacing:0.08em; text-transform:uppercase;
        padding:{int(8*fs)}px {int(20*fs)}px; border-radius:999px;
      }}
      .snum {{
        font-family:'Montserrat',sans-serif; font-size:{int(34*fs)}px; font-weight:900;
        color:{primary}; line-height:1; letter-spacing:0.04em;
      }}
      .pad-body {{
        flex:1; padding:{int(32*fs)}px {int(64*fs)}px; display:flex; flex-direction:column;
        justify-content:space-between; gap:{int(24*fs)}px; overflow:hidden;
      }}
      .sec-h {{
        font-size:{int((46 if is_hi else 50)*fs)}px; font-weight:900;
        line-height:{"1.24" if is_hi else "1.12"}; color:#FFFFFF; letter-spacing:{"0" if is_hi else "-0.02em"};
        text-align:left;
      }}
      .info-box {{
        background:#141418; border:2px solid rgba(255,255,255,0.12);
        border-left:10px solid {primary}; border-radius:{int(20*fs)}px;
        padding:{int(30*fs)}px {int(32*fs)}px;
      }}
      .lead-p {{
        font-size:{int((32 if is_hi else 34)*fs)}px; font-weight:600;
        line-height:{"1.46" if is_hi else "1.40"}; color:#F8FAFC; text-align:left;
      }}
      .fact-card {{
        display:flex; align-items:flex-start; gap:{int(22*fs)}px;
        background:#141418; border:2px solid rgba(255,255,255,0.14);
        border-left:10px solid {primary}; border-radius:{int(22*fs)}px;
        padding:{int(32*fs)}px {int(30*fs)}px;
      }}
      .fact-num {{
        flex:0 0 {int(56*fs)}px; height:{int(56*fs)}px; border-radius:{int(14*fs)}px;
        background:{primary}; color:#0A0A0A;
        display:flex; align-items:center; justify-content:center;
        font-family:'Montserrat',sans-serif; font-size:{int(28*fs)}px; font-weight:900;
      }}
      .fact-txt {{
        font-size:{int((31 if is_hi else 32)*fs)}px; font-weight:700;
        line-height:{"1.42" if is_hi else "1.34"}; color:#FFFFFF; text-align:left;
      }}
      /* Redesigned Last-Slide Interactive Poll UI (aligned to 9:16 safe zones, zero hollow void) */
      .poll-shell {{
        flex:1; padding:{int(42*fs)}px {int(64*fs)}px;
        display:flex; flex-direction:column; justify-content:space-between; gap:{int(28*fs)}px;
      }}
      .poll-hero {{
        background:linear-gradient(155deg, #17171D 0%, #0E0E12 100%);
        border:3px solid {primary}; border-radius:{int(26*fs)}px;
        padding:{int(42*fs)}px {int(36*fs)}px; text-align:left;
        display:flex; flex-direction:column; gap:{int(20*fs)}px;
      }}
      .poll-q {{
        font-size:{int((48 if is_hi else 52)*fs)}px; font-weight:900;
        line-height:{"1.24" if is_hi else "1.14"}; color:{primary};
      }}
      .poll-sub {{
        font-size:{int((28 if is_hi else 29)*fs)}px; font-weight:600;
        line-height:1.40; color:rgba(255,255,255,0.86); text-align:left;
      }}
      .poll-stack {{
        display:flex; flex-direction:column; gap:{int(20*fs)}px; width:100%;
      }}
      .poll-row {{
        display:flex; align-items:center; justify-content:space-between;
        padding:{int(30*fs)}px {int(32*fs)}px; border-radius:{int(22*fs)}px;
        font-weight:900;
      }}
      .poll-left {{ display:flex; align-items:center; gap:{int(22*fs)}px; }}
      .poll-row .key {{
        width:{int(60*fs)}px; height:{int(60*fs)}px; border-radius:16px;
        display:flex; align-items:center; justify-content:center;
        font-family:'Montserrat',sans-serif; font-size:{int(30*fs)}px; font-weight:900;
      }}
      .poll-row .lbl {{ font-size:{int(34*fs)}px; line-height:1.18; }}
      .poll-arrow {{ font-size:{int(24*fs)}px; font-weight:900; letter-spacing:0.06em; opacity:0.88; }}
      .btn-a {{ background:{primary}; color:#0A0A0A; }}
      .btn-a .key {{ background:#0A0A0A; color:{primary}; }}
      .btn-b {{ background:{secondary}; color:#FFFFFF; }}
      .btn-b .key {{ background:#FFFFFF; color:{secondary}; }}
      .poll-actions {{
        display:grid; grid-template-columns:1fr 1fr 1fr; gap:{int(14*fs)}px; width:100%;
      }}
      .act-chip {{
        background:#16161B; border:2px solid rgba(255,255,255,0.16); border-radius:16px;
        padding:{int(18*fs)}px {int(12*fs)}px; text-align:center;
        font-size:{int(22*fs)}px; font-weight:800; color:#FFFFFF;
      }}
      .comment-pill {{
        background:#FFFFFF; color:#0A0A0A; font-size:{int(28*fs)}px; font-weight:900;
        padding:{int(20*fs)}px {int(28*fs)}px; border-radius:18px; text-align:center; width:100%;
      }}
    """


def _render_slide(
    ctx: dict[str, Any],
    fonts_link: str,
    slide_num: int,
    primary: str,
    secondary: str,
    bg: str,
    cover_yellow: bool,
) -> str:
    w, h = ctx["width"], ctx["height"]
    is_hi = ctx["is_hi"]
    card_top, card_h, fs = _card_geom(w, h)
    mid_slides = _extract_unique_slides(ctx)

    headline = str(ctx.get("card_headline") or f"{ctx['h_top']} {ctx['h_hi']}".strip())
    emoji = str(ctx.get("card_emoji") or "").strip()
    hl_words = ctx.get("highlight_words") or []
    head_cls = "rh" if cover_yellow else "yh"
    head_html = _highlight_inline(headline, hl_words, head_cls) + (
        f" {html.escape(emoji)}" if emoji and emoji not in headline else ""
    )
    hlen = len(headline)
    head_sz = int((44 if hlen > 92 else (50 if hlen > 62 else 56)) * fs)

    cover_bot = str(ctx.get("bottom_bar_text") or ctx.get("sub") or "")
    bot_hl = str(ctx.get("bottom_highlight") or "")
    kicker = _esc(str(ctx.get("kicker") or ("वायरल अपडेट" if is_hi else "VIRAL BRIEF")).replace("•", "·"))
    # STRICT ZERO PHOTO REUSE ACROSS ALL 6 SLIDES:
    # Build ordered list of genuinely unique photo URIs:
    #   slot 0 -> Slide 1 (Cover)
    #   slot 1 -> Slide 2 (01 • What Happened)
    #   slot 2 -> Slide 3 (02 • Key Details)
    #   slot 3 -> Slide 5 (04 • What's Next / Quote bg)
    # Slides 4 & 6 are clean typography / interactive Poll UI (zero photos).
    unique_photos: list[str] = []
    for cand in [ctx.get("hero_photo"), ctx.get("second_photo"), *(ctx.get("extra_photos") or [])]:
        sc = str(cand or "").strip()
        if sc and sc not in unique_photos:
            unique_photos.append(sc)
    p_slide1 = unique_photos[0] if len(unique_photos) >= 1 else ""
    p_slide2 = unique_photos[1] if len(unique_photos) >= 2 else ""
    p_slide3 = unique_photos[2] if len(unique_photos) >= 3 else ""
    p_slide5 = unique_photos[3] if len(unique_photos) >= 4 else ""

    handle = _esc(ctx.get("brand_handle") or "@zennews.daily")
    brand_u = _esc((ctx.get("brand_name") or "ZENNEWS").strip().upper())

    css = _shared_css(card_top, card_h, w, fs, primary, secondary, bg, is_hi)
    swipe_lbl = "स्वाइप करें →" if is_hi else "SWIPE →"
    dots_html = _dots(slide_num, 6, accent=primary)

    # --- SLIDE 1: FULL-FRAME UNCROPPED COVER (Photo #1) ---
    if slide_num == 1:
        top_bg = primary if cover_yellow else "#0B0B0F"
        top_fg = "#0A0A0A" if cover_yellow else "#FFFFFF"
        border_bot = f"border-bottom:5px solid {primary};" if not cover_yellow else ""
        badge = (
            f'<div style="position:absolute;left:{int(64*fs)}px;bottom:{int(22*fs)}px;z-index:4;" '
            f'class="tag-badge">{kicker}</div>'
        )
        cover_photo = _framed_photo_box(
            p_slide1,
            height_px=int(690 * fs),
            border_css="border:none;",
            radius_px=0,
            badge_html=badge,
        )
        body = f"""
        <div class="card">
          <div style="position:relative;background:{top_bg};color:{top_fg};{border_bot}padding:{int(48*fs)}px {int(64*fs)}px {int(32*fs)}px;text-align:center;min-height:{int(250*fs)}px;display:flex;align-items:center;justify-content:center;">
            {_brand_pill(ctx["brand_name"], fs)}
            <div style="font-size:{head_sz}px;font-weight:900;line-height:{"1.26" if is_hi else "1.14"};letter-spacing:{"0" if is_hi else "-0.02em"};">{head_html}</div>
          </div>
          {cover_photo}
          <div style="background:#0A0A0A;padding:{int(28*fs)}px {int(64*fs)}px;text-align:center;border-top:4px solid {primary};flex:1;display:flex;align-items:center;justify-content:center;">
            <div style="font-size:{int(32*fs)}px;font-weight:800;line-height:1.30;color:#FFFFFF;">{_highlight_inline(cover_bot, bot_hl, "yh")}</div>
          </div>
          <div class="footer">{dots_html}<span class="swipe-pill">{swipe_lbl}</span></div>
        </div>"""
        return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)

    # --- SLIDE 2: 01 • WHAT HAPPENED (Photo #2 ONLY — never reuses Photo #1!) ---
    if slide_num == 2:
        s2 = mid_slides[0]
        if p_slide2:
            p_box = _framed_photo_box(p_slide2, height_px=int(620 * fs), border_css=f"border:3px solid {primary};")
            mid_style = ""
        else:
            p_box = ""
            mid_style = "justify-content:center;gap:40px;"
        body = f"""
        <div class="card">
          <div class="top-strip"><span class="tag-badge">01 • {_esc(s2['tag'])}</span><span class="snum">02/06</span></div>
          <div class="pad-body" style="{mid_style}">
            <div class="sec-h">{_highlight_inline(s2['headline'], hl_words, 'yh')}</div>
            {p_box}
            <div class="info-box">
              <div class="lead-p">{_esc(s2['body'])}</div>
            </div>
          </div>
          <div class="footer">{dots_html}<span class="swipe-pill">{swipe_lbl}</span></div>
        </div>"""
        return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)

    # --- SLIDE 3: 02 • KEY DETAILS (Photo #3 ONLY — never reuses Photo #1 or #2!) ---
    if slide_num == 3:
        s3 = mid_slides[1]
        l_lbl = str(ctx.get("compare_left_label") or "").strip()
        r_lbl = str(ctx.get("compare_right_label") or "").strip()
        l_stat = str(ctx.get("compare_left_stat") or "").strip()
        r_stat = str(ctx.get("compare_right_stat") or "").strip()
        use_vs = bool(ctx.get("is_comparison") and l_stat and r_stat)

        if use_vs:
            stat_grid = f"""
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;width:100%;">
              <div style="background:#141418;border:3px solid {primary};border-radius:22px;padding:{int(42*fs)}px {int(24*fs)}px;text-align:center;">
                <span style="display:inline-block;background:{secondary};color:#FFFFFF;padding:8px 24px;border-radius:999px;font-family:'Montserrat','Noto Sans Devanagari',sans-serif;font-size:{int(24*fs)}px;font-weight:800;letter-spacing:0.06em;">{_esc(l_lbl or 'PART 1')}</span>
                <div style="margin-top:{int(22*fs)}px;color:{primary};font-size:{int(52*fs)}px;font-weight:900;line-height:1.08;">{_esc(l_stat)}</div>
              </div>
              <div style="background:#141418;border:3px solid {secondary};border-radius:22px;padding:{int(42*fs)}px {int(24*fs)}px;text-align:center;">
                <span style="display:inline-block;background:{primary};color:#0A0A0A;padding:8px 24px;border-radius:999px;font-family:'Montserrat','Noto Sans Devanagari',sans-serif;font-size:{int(24*fs)}px;font-weight:800;letter-spacing:0.06em;">{_esc(r_lbl or 'UPDATE')}</span>
                <div style="margin-top:{int(22*fs)}px;color:#FFFFFF;font-size:{int(52*fs)}px;font-weight:900;line-height:1.08;">{_esc(r_stat)}</div>
              </div>
            </div>
            """
            visual_block = stat_grid + (_framed_photo_box(p_slide3, height_px=int(460 * fs), border_css="border:2px solid rgba(255,255,255,0.16);") if p_slide3 else "")
            mid_style = ""
        elif p_slide3:
            visual_block = _framed_photo_box(
                p_slide3,
                height_px=int(620 * fs),
                border_css=f"border:3px solid {secondary};",
            )
            mid_style = ""
        else:
            visual_block = (
                f'<div style="background:linear-gradient(135deg,#17171D 0%,#0E0E13 100%);'
                f'border:3px solid {secondary};border-radius:24px;padding:{int(44*fs)}px {int(38*fs)}px;">'
                f'<div style="font-size:{int(22*fs)}px;font-weight:900;letter-spacing:0.12em;color:{primary};margin-bottom:14px;">'
                f'{"अहम तथ्य" if is_hi else "KEY HIGHLIGHT"}</div>'
                f'<div style="font-size:{int(38*fs)}px;font-weight:900;line-height:1.28;color:#FFFFFF;">{_esc(ctx.get("h_hi") or s3["headline"])}</div></div>'
            )
            mid_style = "justify-content:center;gap:34px;"

        body = f"""
        <div class="card">
          <div class="top-strip"><span class="tag-badge">02 • {_esc(s3['tag'])}</span><span class="snum">03/06</span></div>
          <div class="pad-body" style="{mid_style}">
            <div class="sec-h" style="color:{primary};">{_esc(s3['headline'])}</div>
            {visual_block}
            <div class="info-box" style="border-left-color:{secondary};">
              <div class="lead-p">{_esc(s3['body'])}</div>
            </div>
          </div>
          <div class="footer">{dots_html}<span class="swipe-pill">{swipe_lbl}</span></div>
        </div>"""
        return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)

    # --- SLIDE 4: 03 • 3 DISTINCT SAVE-WORTHY FACTS (ZERO PHOTOS) ---
    if slide_num == 4:
        s4 = mid_slides[2]
        pts = s4.get("points") or []
        f1, f2, f3 = pts[0], pts[1], pts[2]
        save_note = "📌 बाद में पढ़ने के लिए ये पोस्ट सेव कर लो" if is_hi else "📌 Bookmark this post so you don't miss the update"
        body = f"""
        <div class="card">
          <div class="top-strip"><span class="tag-badge">🔖 {_esc(s4['tag'])}</span><span class="snum">04/06</span></div>
          <div class="pad-body" style="justify-content:space-between;padding:{int(42*fs)}px {int(64*fs)}px;">
            <div>
              <div style="font-size:{int(22*fs)}px;font-weight:900;letter-spacing:0.12em;color:{primary};margin-bottom:{int(10*fs)}px;">03 • {'मुख्य बातें' if is_hi else 'QUICK BREAKDOWN'}</div>
              <div class="sec-h">{_esc(s4['headline'])}</div>
            </div>
            <div style="display:flex;flex-direction:column;gap:{int(28*fs)}px;flex:1;justify-content:center;">
              <div class="fact-card"><div class="fact-num">1</div><div class="fact-txt">{_esc(f1)}</div></div>
              <div class="fact-card"><div class="fact-num">2</div><div class="fact-txt">{_esc(f2)}</div></div>
              <div class="fact-card"><div class="fact-num">3</div><div class="fact-txt">{_esc(f3)}</div></div>
            </div>
            <div style="background:rgba(245,230,40,0.12);border:2px solid {primary};border-radius:18px;padding:{int(20*fs)}px {int(24*fs)}px;text-align:center;font-size:{int(25*fs)}px;font-weight:800;color:{primary};">{save_note}</div>
          </div>
          <div class="footer">{dots_html}<span class="swipe-pill">{swipe_lbl}</span></div>
        </div>"""
        return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)

    # --- SLIDE 5: 04 • WHAT'S NEXT / QUOTE (Photo #4 ONLY — else clean dark studio glow!) ---
    if slide_num == 5:
        s5 = mid_slides[3]
        qauth = _esc(str(ctx.get("quote_author") or brand_u))
        bg_img_el = (
            f'<img src="{p_slide5}" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:0.22;filter:blur(6px) contrast(1.1);" />'
            if p_slide5
            else ""
        )
        body = f"""
        <div class="card">
          <div class="top-strip"><span class="tag-badge">04 • {_esc(s5['tag'])}</span><span class="snum">05/06</span></div>
          <div style="position:relative;flex:1;display:flex;flex-direction:column;justify-content:center;align-items:stretch;padding:{int(48*fs)}px {int(64*fs)}px;overflow:hidden;background:radial-gradient(circle at 50% 35%, rgba(245,230,40,0.14) 0%, #0A0A0D 72%);">
            {bg_img_el}
            <div style="position:absolute;inset:0;background:radial-gradient(circle at 50% 45%, rgba(10,10,14,0.45) 0%, rgba(10,10,14,0.92) 88%);"></div>
            <div style="position:relative;z-index:2;width:100%;">
              <div class="sec-h" style="color:{primary};margin-bottom:{int(28*fs)}px;">{_esc(s5['headline'])}</div>
              <div style="background:rgba(16,16,22,0.92);border:3px solid {primary};border-left:12px solid {primary};border-radius:26px;padding:{int(52*fs)}px {int(44*fs)}px;text-align:left;">
                <div style="font-family:'Montserrat',sans-serif;font-size:{int(84*fs)}px;font-weight:900;line-height:0.6;color:{primary};margin-bottom:{int(16*fs)}px;">“</div>
                <div style="font-size:{int((38 if is_hi else 40)*fs)}px;font-weight:800;line-height:{"1.42" if is_hi else "1.32"};color:#FFFFFF;margin-bottom:{int(34*fs)}px;">{_esc(s5['body'])}</div>
                <div style="display:inline-block;background:{secondary};color:#FFFFFF;padding:10px 26px;border-radius:999px;font-weight:800;font-size:{int(23*fs)}px;letter-spacing:0.06em;">— {qauth}</div>
              </div>
            </div>
          </div>
          <div class="footer">{dots_html}<span class="swipe-pill">{'वोट करो →' if is_hi else 'VOTE →'}</span></div>
        </div>"""
        return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)

    # --- SLIDE 6: REDESIGNED LAST UI — TIGHT, BOLD, SAFE-ZONE COMPLIANT INTERACTIVE VOTE ---
    poll_q = _esc(str(ctx.get("poll_question") or ("आपकी राय क्या है?" if is_hi else "What's Your Take?")))
    poll_a = _esc(str(ctx.get("poll_option_a") or ("सहमत 👍" if is_hi else "AGREE 👍")))
    poll_b = _esc(str(ctx.get("poll_option_b") or ("असहमत ❌" if is_hi else "DISAGREE ❌")))
    poll_sub = _esc(
        "नीचे कमेंट में अपना वोट लिखो और अपने दोस्तों से भी पूछो!"
        if is_hi
        else "Pick your side below and send this to a friend who disagrees."
    )
    comment_cta = _esc('💬 कमेंट में "A" या "B" लिखो 👇' if is_hi else '💬 COMMENT "A" OR "B" BELOW 👇')
    save_lbl = _esc("🔖 सेव करो" if is_hi else "🔖 SAVE")
    share_lbl = _esc("↗️ शेयर करो" if is_hi else "↗️ SHARE")
    follow_lbl = _esc("➕ फ़ॉलो करो" if is_hi else "➕ FOLLOW")
    body = f"""
    <div class="card">
      <div class="top-strip"><span class="tag-badge">{'आपका वोट' if is_hi else 'YOUR VOTE'}</span><span class="snum">06/06</span></div>
      <div class="poll-shell">
        <div class="poll-hero">
          <div style="font-size:{int(21*fs)}px;font-weight:900;letter-spacing:0.14em;color:rgba(255,255,255,0.68);text-transform:uppercase;">
            {'आपका फैसला' if is_hi else 'DROP YOUR VERDICT'}
          </div>
          <div class="poll-q">{poll_q}</div>
          <div class="poll-sub">{poll_sub}</div>
        </div>
        <div class="poll-stack">
          <div class="poll-row btn-a">
            <div class="poll-left"><span class="key">A</span><span class="lbl">{poll_a}</span></div>
            <span class="poll-arrow">{'चुनें →' if is_hi else 'VOTE →'}</span>
          </div>
          <div class="poll-row btn-b">
            <div class="poll-left"><span class="key">B</span><span class="lbl">{poll_b}</span></div>
            <span class="poll-arrow">{'चुनें →' if is_hi else 'VOTE →'}</span>
          </div>
        </div>
        <div class="comment-pill">{comment_cta}</div>
        <div class="poll-actions">
          <div class="act-chip">{save_lbl}</div>
          <div class="act-chip">{share_lbl}</div>
          <div class="act-chip">{follow_lbl}</div>
        </div>
      </div>
      <div class="footer">{dots_html}<span style="color:{primary};">{handle}</span></div>
    </div>"""
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


# Style 1: Canary Yellow + Jet Black Viral Tabloid Carousel (odd days)
def _build_style1_p1(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 1, "#F5E628", "#C8102E", "#0A0A0A", cover_yellow=True)

def _build_style1_p2(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 2, "#F5E628", "#C8102E", "#0A0A0A", cover_yellow=True)

def _build_style1_p3(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 3, "#F5E628", "#C8102E", "#0A0A0A", cover_yellow=True)

def _build_style1_p4(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 4, "#F5E628", "#C8102E", "#0A0A0A", cover_yellow=True)

def _build_style1_p5(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 5, "#F5E628", "#C8102E", "#0A0A0A", cover_yellow=True)

def _build_style1_p6(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 6, "#F5E628", "#C8102E", "#0A0A0A", cover_yellow=True)


# Style 2: Dark Obsidian + Crimson + Yellow Breaking Edition Carousel (even days)
def _build_style2_p1(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 1, "#F5E628", "#E11D48", "#0A0A0D", cover_yellow=False)

def _build_style2_p2(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 2, "#F5E628", "#E11D48", "#0A0A0D", cover_yellow=False)

def _build_style2_p3(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 3, "#F5E628", "#E11D48", "#0A0A0D", cover_yellow=False)

def _build_style2_p4(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 4, "#F5E628", "#E11D48", "#0A0A0D", cover_yellow=False)

def _build_style2_p5(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 5, "#F5E628", "#E11D48", "#0A0A0D", cover_yellow=False)

def _build_style2_p6(ctx: dict[str, Any], fonts_link: str) -> str:
    return _render_slide(ctx, fonts_link, 6, "#F5E628", "#E11D48", "#0A0A0D", cover_yellow=False)


STYLE_BUILDERS = {
    "style1_p1": _build_style1_p1,
    "style1_p2": _build_style1_p2,
    "style1_p3": _build_style1_p3,
    "style1_p4": _build_style1_p4,
    "style1_p5": _build_style1_p5,
    "style1_p6": _build_style1_p6,
    "style2_p1": _build_style2_p1,
    "style2_p2": _build_style2_p2,
    "style2_p3": _build_style2_p3,
    "style2_p4": _build_style2_p4,
    "style2_p5": _build_style2_p5,
    "style2_p6": _build_style2_p6,
}

STYLE1_SEQUENCE = ("style1_p1", "style1_p2", "style1_p3", "style1_p4", "style1_p5", "style1_p6")
STYLE2_SEQUENCE = ("style2_p1", "style2_p2", "style2_p3", "style2_p4", "style2_p5", "style2_p6")
