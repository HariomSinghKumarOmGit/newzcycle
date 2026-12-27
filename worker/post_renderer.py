"""HTML/CSS + Playwright ZENNEWS 9:16 Post, Carousel & Reel Card Renderer.

Generates 9:16 (1080x1920) IG/Reel-ready visuals (with graceful scaling if 4:5/1:1
is explicitly requested):
  Single-post cycle:
    - morning_zennews     : Formal ZENNEWS broadsheet with bottom-left 2nd photo & 1/3 Intl + 2/3 Shayari
    - regular_news        : Dynamic typography + accent circle + 2-image collage + large bottom news
    - tweet_news          : Minimal quote/tweet card over soft light-grey faded portrait
    - breaking_spotlight  : High-impact condensed headline & photo spotlight for urgent updates
  Carousel suite:
    - mag_cover           : Ceramica/Travel Guide espresso+cream framed cover with barcode & Swipe ->
    - mag_editorial_page  : Stampo Yellow condensed header + boxed Drop Cap + yellow framed photo & callout
    - mag_numbered_page   : Travel Guide gallery page with giant numeral + 1-2-3 numbered columns + stat
    - mag_feature_page    : Le Jardin / Ceramica split dark+cream feature spread with big quote & grid photos
    - mag_thankyou_page   : Ceramica dark back-cover closing page with debate prompt & barcode
    - carousel_cover      : Bold Slide 1 cover with Swipe -> cue
    - carousel_slide      : Left-bleeding photo + large colored header + high-readability bullet list
    - carousel_cta        : Closing takeaway recap + debate prompt + follow CTA

Both English and Hindi typography are sized generously for effortless mobile reading.
"""

from __future__ import annotations

import html
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, sync_playwright

from carousel_styles import STYLE1_SEQUENCE, STYLE2_SEQUENCE, STYLE_BUILDERS
from config import Settings

log = logging.getLogger("ignews.renderer")

SINGLE_TEMPLATES = (
    "viral_tabloid",
    "viral_vs_split",
    "morning_zennews",
    "regular_news",
    "tweet_news",
    "breaking_spotlight",
)
MAGAZINE_CAROUSEL_TEMPLATES = (
    "mag_cover",
    "mag_editorial_page",
    "mag_numbered_page",
    "mag_feature_page",
    "mag_thankyou_page",
)
CAROUSEL_TEMPLATES = (
    STYLE1_SEQUENCE
    + STYLE2_SEQUENCE
    + MAGAZINE_CAROUSEL_TEMPLATES
    + (
        "carousel_cover",
        "carousel_slide",
        "carousel_cta",
    )
)
TEMPLATES = SINGLE_TEMPLATES + CAROUSEL_TEMPLATES

# Dynamic studio accents rotated across regular_news & carousel templates
DYNAMIC_ACCENTS = {
    "politics": ("#FFD400", "#111111"),   # Vibrant Yellow + Ink
    "finance": ("#10B981", "#FFFFFF"),    # Emerald + Crisp White
    "global": ("#2563EB", "#FFFFFF"),     # Cobalt Blue + White
    "breaking": ("#DC2626", "#FFFFFF"),   # Crimson + White
    "viral": ("#F59E0B", "#111111"),      # Amber + Ink
}

GOOGLE_FONTS_LINK = (
    '<link rel="preconnect" href="https://fonts.googleapis.com" />'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />'
    '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&'
    'family=Lora:ital,wght@0,400;0,600;0,700;1,400;1,600&'
    'family=Montserrat:wght@300;400;600;700;800;900&'
    'family=Noto+Sans+Devanagari:wght@400;500;600;700;800;900&'
    'family=Oswald:wght@600;700&'
    'family=Playfair+Display:ital,wght@0,700;0,800;0,900;1,600&display=swap" rel="stylesheet" />'
)

HI_MONTHS = (
    "जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून",
    "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
)


def _esc(val: str | None) -> str:
    return html.escape(str(val or ""), quote=True)


def _format_date(is_hi: bool) -> str:
    now = datetime.now()
    if is_hi:
        return f"{now.day:02d} {HI_MONTHS[now.month - 1]}, {now.year}"
    return now.strftime("%d %B, %Y").upper()


def _safe_insets(width: int, height: int) -> tuple[int, int, int]:
    """Return (top_px, bottom_px, side_px) honoring IG Reels safe zones on 9:16."""
    if height >= 1700:
        return 210, 320, 62
    if height >= 1300:
        return 76, 84, 54
    return 56, 56, 48


def _wrap_html(lang: str, width: int, height: int, css: str, body: str) -> str:
    return (
        f'<!DOCTYPE html><html lang="{_esc(lang)}"><head><meta charset="UTF-8" />'
        f"{GOOGLE_FONTS_LINK}"
        f"<style>*{{box-sizing:border-box;margin:0;padding:0;}}"
        f"body{{width:{width}px;height:{height}px;overflow:hidden;position:relative;}}"
        f"{css}</style></head><body>{body}</body></html>"
    )


def _build_morning_zennews(ctx: dict[str, Any]) -> str:
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    brand = _esc(ctx["brand_name"])
    handle = _esc(ctx["brand_handle"])
    date_txt = _esc(_format_date(is_hi))
    edition = "प्रातःकालीन संस्करण" if is_hi else "MORNING EDITION"
    page_tag = "प्रातः समाचार • पृष्ठ 01" if is_hi else "MORNING BRIEF • PAGE 01"

    h1 = _esc(f"{ctx['h_top']} {ctx['h_hi']}".strip())
    s1 = _esc(ctx["sub"])
    b1 = _esc(ctx["body_summary"])

    h2 = _esc(ctx["second_headline"])
    s2 = _esc(ctx["second_subheadline"])
    b2_1 = _esc(ctx["second_body_1"])
    b2_2 = _esc(ctx["second_body_2"])

    intl_title = "अंतरराष्ट्रीय" if is_hi else "INTERNATIONAL"
    intl_line = _esc(ctx["intl_one_liner"])
    shayari_title = _esc(ctx["shayari_label"])
    shayari_text = _esc(ctx["shayari_text"])

    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] if (ctx["second_photo"] and ctx["second_photo"] != img1) else ""
    font_scale = 1.0 if h >= 1700 else 0.78

    body_font = "'Noto Sans Devanagari', 'Lora', serif" if is_hi else "'Lora', Georgia, serif"
    head_font = "'Noto Sans Devanagari', 'Playfair Display', serif" if is_hi else "'Playfair Display', Georgia, serif"

    lead_h_sz = int((52 if is_hi else 56) * font_scale)
    lead_sub_sz = int((26 if is_hi else 28) * font_scale)
    body_sz = int((24 if is_hi else 25) * font_scale)
    sec_h_sz = int((40 if is_hi else 44) * font_scale)
    sec_sub_sz = int((23 if is_hi else 25) * font_scale)
    strip_sz = int((22 if is_hi else 23) * font_scale)

    css = f"""
      body {{ background:#F8F6F1; color:#111111; font-family:{body_font}; }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; display:flex; flex-direction:column; }}
      .d-rule-top {{ height:5px; background:#111111; margin-bottom:5px; }}
      .d-rule-bot {{ height:2px; background:#111111; margin-bottom:12px; }}
      .mast {{ font-family:'Playfair Display',Georgia,serif; font-size:{int(98*font_scale)}px; font-weight:900; letter-spacing:0.08em; text-align:center; line-height:1.0; margin-bottom:12px; text-transform:uppercase; }}
      .meta {{ border-top:2px solid #111111; border-bottom:2px solid #111111; padding:9px 6px; display:flex; justify-content:space-between; align-items:center; font-family:'Montserrat','Noto Sans Devanagari',sans-serif; font-size:{int(19*font_scale)}px; font-weight:700; letter-spacing:0.05em; text-transform:uppercase; color:#27272A; margin-bottom:20px; }}
      .dot {{ width:8px; height:8px; border-radius:50%; background:#111111; display:inline-block; }}
      .lead {{ display:grid; grid-template-columns:1.12fr 0.88fr; gap:24px; padding-bottom:20px; border-bottom:2px solid #111111; margin-bottom:18px; }}
      .h1 {{ font-family:{head_font}; font-size:{lead_h_sz}px; font-weight:800; line-height:{"1.20" if is_hi else "1.08"}; margin-bottom:10px; }}
      .s1 {{ font-style:italic; font-size:{lead_sub_sz}px; line-height:1.28; color:#27272A; margin-bottom:12px; }}
      .copy {{ font-size:{body_sz}px; line-height:1.42; color:#18181B; text-align:left; }}
      .p1 {{ width:100%; height:{int(365*font_scale)}px; object-fit:cover; filter:contrast(1.06) saturate(0.9); border:1px solid #D4D0C8; background:#E5E2DA; }}
      .sec {{ padding-bottom:18px; border-bottom:2px solid #111111; margin-bottom:16px; }}
      .h2 {{ font-family:{head_font}; font-size:{sec_h_sz}px; font-weight:800; line-height:{"1.20" if is_hi else "1.10"}; margin-bottom:6px; }}
      .s2 {{ font-style:italic; font-size:{sec_sub_sz}px; color:#27272A; margin-bottom:12px; }}
      .sgrid {{ display:grid; grid-template-columns:0.90fr 1fr 1fr; gap:18px; align-items:start; }}
      .p2 {{ width:100%; height:{int(250*font_scale)}px; object-fit:cover; filter:contrast(1.06) saturate(0.88); border:1px solid #D4D0C8; background:#E5E2DA; }}
      .strip {{ display:grid; grid-template-columns:1fr 2fr; gap:0; flex:1; align-items:stretch; }}
      .strip-col {{ padding:4px 16px; border-right:1.5px solid #A1A1AA; }}
      .strip-col:first-child {{ padding-left:0; }}
      .strip-col:last-child {{ border-right:none; padding-right:0; }}
      .sk {{ font-family:'Montserrat','Noto Sans Devanagari',sans-serif; font-size:{int(18*font_scale)}px; font-weight:800; letter-spacing:0.07em; text-transform:uppercase; color:#111111; margin-bottom:6px; }}
      .st {{ font-size:{strip_sz}px; line-height:1.38; color:#27272A; }}
      .ptag {{ margin-top:8px; padding-top:8px; border-top:1px solid #D4D0C8; text-align:right; font-family:'Montserrat','Noto Sans Devanagari',sans-serif; font-size:{int(18*font_scale)}px; font-weight:700; letter-spacing:0.06em; color:#3F3F46; }}
    """

    p1_el = f'<img class="p1" src="{img1}" alt="" />' if img1 else '<div class="p1"></div>'
    p2_el = f'<img class="p2" src="{img2}" alt="" />' if img2 else '<div class="p2"></div>'

    body = f"""
      <div class="safe">
        <div class="d-rule-top"></div>
        <div class="d-rule-bot"></div>
        <div class="mast">{brand}</div>
        <div class="meta"><span>{date_txt}</span><span class="dot"></span><span>{handle}</span><span class="dot"></span><span>{edition}</span></div>
        <div class="lead">
          <div><div class="h1">{h1}</div><div class="s1">{s1}</div><div class="copy">{b1}</div></div>
          <div>{p1_el}</div>
        </div>
        <div class="sec">
          <div class="h2">{h2}</div><div class="s2">{s2}</div>
          <div class="sgrid"><div>{p2_el}</div><div class="copy">{b2_1}</div><div class="copy">{b2_2}</div></div>
        </div>
        <div class="strip">
          <div class="strip-col"><div class="sk">{intl_title}</div><div class="st">{intl_line}</div></div>
          <div class="strip-col"><div class="sk">{shayari_title}</div><div class="st">{shayari_text}</div></div>
        </div>
        <div class="ptag">{page_tag}</div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _build_regular_news(ctx: dict[str, Any], is_carousel_cover: bool = False) -> str:
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    accent_bg, accent_fg = ctx["accent_pair"]
    font_scale = 1.0 if h >= 1700 else 0.78

    # Rotate 3 approved typography mixtures for later-in-the-day dynamic regular posts
    mix_idx = ctx["cycle_index"] % 3
    if is_hi:
        top_font = "'Noto Sans Devanagari', sans-serif"
    elif mix_idx == 1:
        top_font = "'Oswald', 'Montserrat', sans-serif"
    elif mix_idx == 2:
        top_font = "'Playfair Display', Georgia, serif"
    else:
        top_font = "'Montserrat', sans-serif"

    k_parts = [p.strip() for p in ctx["kicker"].split("•") if p.strip()]
    clean_top = ctx["h_top"].strip("‘’'\"“” ")
    words_top = clean_top.split()
    t1_raw = k_parts[0] if k_parts else " ".join(words_top[:2])
    t2_raw = k_parts[1] if len(k_parts) > 1 else (" ".join(words_top[:2]) or "UPDATE")

    # Build a clean 2-word topic label for line 3 without dangling prepositions/stopwords
    _line3_skip = {
        "the", "a", "an", "for", "in", "on", "at", "to", "by", "of", "and", "or",
        "as", "with", "from", "says", "said", "will", "but", "not", "no", "sad",
        "के", "की", "का", "को", "में", "से", "पर", "ने", "और", "या", "है", "हैं", "एक",
    }
    full_head_words = [
        w.strip("‘’'\"“”,.:;!?()[]{}")
        for w in f"{ctx['h_top']} {ctx['h_hi']}".split()
    ]
    meaningful = [w for w in full_head_words if len(w) > 1 and w.lower() not in _line3_skip]
    if len(k_parts) > 1 and meaningful:
        t3_raw = " ".join(meaningful[:1])
    else:
        t3_raw = "बड़ी खबर" if is_hi else str(datetime.now().year)
    t1, t2, t3 = _esc(t1_raw), _esc(t2_raw), _esc(t3_raw)

    base_th = 98 if is_hi else 104
    if len(t1_raw) > 16:
        base_th -= 24
    elif len(t1_raw) > 11:
        base_th -= 14

    pill = _esc(ctx["kicker"])
    raw_bottom_head = f"{ctx['h_top']} {ctx['h_hi']}".strip()
    bottom_head = _esc(raw_bottom_head)
    bhead_sz = (42 if is_hi else 45) if len(raw_bottom_head) > 85 else (48 if is_hi else 52)
    bottom_detail = _esc(ctx["sub"])
    foot = _esc(f"{ctx['brand_handle']}  •  {'दैनिक बुलेटिन' if is_hi else 'Regular Brief'}")
    swipe_lbl = "स्वाइप करें" if is_hi else "Swipe"

    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] if (ctx["second_photo"] and ctx["second_photo"] != img1) else ""

    css = f"""
      body {{ background:#F5F5F5; color:#18181B; font-family:'Montserrat','Noto Sans Devanagari',sans-serif; }}
      .doodle {{ position:absolute; top:{top_p - 10}px; left:36px; width:{int(200*font_scale)}px; height:{int(200*font_scale)}px; opacity:0.85; }}
      .circle {{ position:absolute; width:{int(680*font_scale)}px; height:{int(680*font_scale)}px; border-radius:50%; background:{accent_bg}; right:-110px; top:{int(h*0.27)}px; z-index:1; }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; z-index:2; display:flex; flex-direction:column; justify-content:space-between; }}
      .tblock {{ text-align:right; padding-top:4px; }}
      .th {{ font-family:{top_font}; font-size:{int(base_th*font_scale)}px; font-weight:900; line-height:{"1.12" if is_hi else "0.96"}; letter-spacing:-0.02em; text-transform:uppercase; color:#111111; }}
      .tl {{ font-family:{top_font}; font-size:{int((68 if is_hi else 74)*font_scale)}px; font-weight:{"600" if is_hi else "300"}; line-height:{"1.14" if is_hi else "1.04"}; letter-spacing:0.02em; text-transform:uppercase; color:#18181B; }}
      .stage {{ position:relative; height:{int(580*font_scale)}px; width:100%; }}
      .pm {{ position:absolute; left:0; top:8px; width:{int(575*font_scale)}px; height:{int(480*font_scale)}px; border-radius:26px; overflow:hidden; box-shadow:0 26px 56px rgba(0,0,0,0.18); border:6px solid #FFFFFF; background:#E4E4E7; z-index:2; }}
      .pi {{ position:absolute; right:0; bottom:0; width:{int(425*font_scale)}px; height:{int(345*font_scale)}px; border-radius:24px; overflow:hidden; box-shadow:0 28px 60px rgba(0,0,0,0.24); border:6px solid #FFFFFF; background:#E4E4E7; z-index:3; }}
      .pm img, .pi img {{ width:100%; height:100%; object-fit:cover; }}
      .brow {{ padding-top:12px; }}
      .pill {{ display:inline-block; font-family:'Oswald','Noto Sans Devanagari',sans-serif; font-size:{int(28*font_scale)}px; font-weight:700; letter-spacing:0.06em; text-transform:uppercase; background:#111111; color:{accent_bg}; padding:9px 22px; margin-bottom:16px; }}
      .bhead {{ font-size:{int(bhead_sz*font_scale)}px; font-weight:800; line-height:{"1.25" if is_hi else "1.14"}; color:#111111; margin-bottom:14px; }}
      .bdet {{ font-size:{int((31 if is_hi else 33)*font_scale)}px; font-weight:500; line-height:1.38; color:#3F3F46; margin-bottom:14px; }}
      .foot-row {{ display:flex; justify-content:space-between; align-items:flex-end; }}
      .foot {{ font-size:{int(23*font_scale)}px; font-weight:700; letter-spacing:0.04em; color:#52525B; }}
      .swipe {{ text-align:right; font-size:{int(28*font_scale)}px; font-weight:800; color:#111111; }}
      .swipe span {{ display:block; font-size:{int(48*font_scale)}px; line-height:0.95; }}
    """

    pm_el = f'<div class="pm"><img src="{img1}" alt="" /></div>' if img1 else '<div class="pm"></div>'
    pi_el = f'<div class="pi"><img src="{img2}" alt="" /></div>' if img2 else ""
    swipe_el = f'<div class="swipe">{swipe_lbl}<span>→</span></div>' if is_carousel_cover else ""

    body = f"""
      <svg class="doodle" viewBox="0 0 200 200" fill="none">
        <path d="M10,30 C95,5 155,65 110,110 C65,155 15,95 65,60 C115,25 180,95 95,180" stroke="#18181B" stroke-width="3.5" stroke-linecap="round"/>
      </svg>
      <div class="circle"></div>
      <div class="safe">
        <div class="tblock">
          <div class="th">{t1}</div>
          <div class="tl">{t2}</div>
          <div class="tl">{t3}</div>
        </div>
        <div class="stage">{pm_el}{pi_el}</div>
        <div class="brow">
          <div class="pill">{pill}</div>
          <div class="bhead">{bottom_head}</div>
          <div class="bdet">{bottom_detail}</div>
          <div class="foot-row"><div class="foot">{foot}</div>{swipe_el}</div>
        </div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _build_tweet_news(ctx: dict[str, Any]) -> str:
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    font_scale = 1.0 if h >= 1700 else 0.78

    img = ctx["hero_photo"]
    quote = _esc(ctx["quote_text"])
    author = _esc(ctx["quote_author"])
    handle = _esc(ctx["quote_handle"])
    brand_words = ctx["brand_name"].split()
    b_top = _esc(brand_words[0] if len(brand_words) > 1 else "ZEN")
    b_bot = _esc(" ".join(brand_words[1:]) if len(brand_words) > 1 else "NEWS")

    css = f"""
      body {{ background:#111114; font-family:'Inter','Noto Sans Devanagari',sans-serif; }}
      .bg {{ position:absolute; inset:0; width:100%; height:100%; object-fit:cover; object-position:center 15%; filter:grayscale(100%) contrast(1.12) brightness(0.92); }}
      .fade {{ position:absolute; inset:0; background:linear-gradient(180deg, rgba(16,16,20,0.08) 0%, rgba(16,16,20,0.18) 42%, rgba(16,16,20,0.72) 72%, rgba(12,12,16,0.92) 100%); }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; display:flex; flex-direction:column; justify-content:space-between; }}
      .bmark {{ align-self:flex-end; background:rgba(255,255,255,0.92); padding:10px 18px 12px; border-radius:10px; box-shadow:0 10px 28px rgba(0,0,0,0.28); }}
      .bsm {{ font-size:{int(20*font_scale)}px; font-weight:800; letter-spacing:0.16em; color:#18181B; }}
      .bbg {{ font-family:'Playfair Display',serif; font-size:{int(50*font_scale)}px; font-weight:800; line-height:0.98; color:#111111; border-bottom:5px solid #B01C1C; padding-bottom:4px; }}
      .card {{ background:rgba(255,255,255,0.97); padding:{int(56*font_scale)}px {int(50*font_scale)}px {int(48*font_scale)}px; border-radius:16px; box-shadow:0 28px 72px rgba(0,0,0,0.42); position:relative; }}
      .cbar {{ position:absolute; top:0; right:0; width:44%; height:10px; background:#B01C1C; border-top-right-radius:16px; }}
      .qtxt {{ font-size:{int((41 if is_hi else 44)*font_scale)}px; font-weight:600; line-height:{"1.48" if is_hi else "1.40"}; color:#111114; margin-bottom:34px; }}
      .arow {{ display:flex; align-items:baseline; gap:18px; flex-wrap:wrap; }}
      .aname {{ font-family:'Oswald','Noto Sans Devanagari',sans-serif; font-size:{int(36*font_scale)}px; font-weight:700; letter-spacing:0.03em; text-transform:uppercase; color:#B01C1C; }}
      .ahandle {{ font-size:{int(27*font_scale)}px; font-weight:500; color:#52525B; }}
    """

    bg_el = f'<img class="bg" src="{img}" alt="" />' if img else ""
    body = f"""
      {bg_el}
      <div class="fade"></div>
      <div class="safe">
        <div class="bmark"><div class="bsm">{b_top}</div><div class="bbg">{b_bot}</div></div>
        <div class="card">
          <div class="cbar"></div>
          <div class="qtxt">“{quote}”</div>
          <div class="arow"><span class="aname">{author}</span><span class="ahandle">{handle}</span></div>
        </div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _apply_inline_highlight(
    raw_text: str,
    phrases: list[str] | str,
    span_class: str,
) -> str:
    """Safely HTML-escape text while wrapping 1-2 exact trigger phrases in a highlight span."""
    text = str(raw_text or "")
    if not text:
        return ""
    targets = [phrases] if isinstance(phrases, str) else list(phrases or [])
    clean_targets = [str(p).strip() for p in targets if str(p or "").strip()]
    if not clean_targets:
        return _esc(text)
    escaped_parts = [re.escape(p) for p in sorted(clean_targets, key=len, reverse=True)]
    pat = re.compile("(" + "|".join(escaped_parts) + ")", re.IGNORECASE)
    out: list[str] = []
    pos = 0
    used = 0
    for m in pat.finditer(text):
        if used >= 2:
            break
        out.append(_esc(text[pos : m.start()]))
        out.append(f'<span class="{span_class}">{_esc(m.group(0))}</span>')
        pos = m.end()
        used += 1
    out.append(_esc(text[pos:]))
    return "".join(out)


def _brand_pill_label(brand_name: str) -> str:
    raw = (brand_name or "ZENNEWS").strip().upper()
    return raw[:14]


def _viral_card_geometry(w: int, h: int) -> tuple[int, int, int]:
    """Return (card_top, card_height, font_scale) keeping the card 3:4 grid-safe on 9:16."""
    if h >= 1700:
        # 1080x1440 centered vertically inside 1080x1920 => fills IG's 3:4 profile grid edge-to-edge!
        return (h - 1440) // 2, 1440, 1.0
    if h >= 1300:
        return 0, h, 0.94
    return 0, h, 0.78


def _build_viral_tabloid(ctx: dict[str, Any]) -> str:
    """@thedearcrush-inspired Yellow + Crimson + Black 3:4 grid-safe viral news/masala card."""
    w, h = ctx["width"], ctx["height"]
    is_hi = ctx["is_hi"]
    card_top, card_h, fs = _viral_card_geometry(w, h)

    headline = str(ctx.get("card_headline") or f"{ctx['h_top']} {ctx['h_hi']}".strip())
    emoji = str(ctx.get("card_emoji") or "").strip()
    if emoji and emoji not in headline:
        head_html = f"{_apply_inline_highlight(headline, ctx.get('highlight_words') or [], 'rh')} {html.escape(emoji)}"
    else:
        head_html = _apply_inline_highlight(headline, ctx.get("highlight_words") or [], "rh")

    hlen = len(headline)
    if is_hi:
        head_sz = int((46 if hlen > 95 else (52 if hlen > 62 else 58)) * fs)
    else:
        head_sz = int((44 if hlen > 95 else (51 if hlen > 64 else 58)) * fs)

    bot_text = str(ctx.get("bottom_bar_text") or ctx["sub"] or "")
    bot_hl = str(ctx.get("bottom_highlight") or "")
    bot_html = _apply_inline_highlight(bot_text, bot_hl, "yh")
    bot_sz = int((31 if len(bot_text) > 105 else 35) * fs)

    img = ctx["hero_photo"]
    brand_pill = _esc(_brand_pill_label(ctx["brand_name"]))
    kicker_raw = str(ctx.get("kicker") or "").replace("•", "·").strip()
    kicker_esc = _esc(kicker_raw)
    pill_bg = "#C8102E" if ctx["pillar"] in ("breaking", "politics", "drama") else "#0A0A0A"
    handle_esc = _esc(ctx["brand_handle"])

    css = f"""
      body {{ background:#000000; font-family:'Inter','Montserrat','Noto Sans Devanagari',sans-serif; color:#FFFFFF; }}
      .card {{
        position:absolute; left:0; top:{card_top}px; width:{w}px; height:{card_h}px;
        display:flex; flex-direction:column; overflow:hidden; background:#0A0A0A;
      }}
      .top-banner {{
        position:relative; background:#F5E628; color:#0A0A0A;
        padding:{int(46*fs)}px {int(46*fs)}px {int(36*fs)}px;
        display:flex; align-items:center; justify-content:center; text-align:center;
        min-height:{int(255*fs)}px; z-index:4;
      }}
      .brand-pill {{
        position:absolute; top:{int(-14*fs)}px; right:{int(28*fs)}px;
        background:#FFFFFF; color:#0A0A0A;
        font-family:'Montserrat',sans-serif; font-size:{int(20*fs)}px; font-weight:900;
        letter-spacing:0.10em; padding:{int(16*fs)}px {int(24*fs)}px {int(9*fs)}px;
        border-radius:0 0 12px 12px; transform:rotate(-2deg);
        box-shadow:0 8px 20px rgba(0,0,0,0.28); z-index:6;
      }}
      .head {{
        font-size:{head_sz}px; font-weight:900;
        line-height:{"1.28" if is_hi else "1.14"}; letter-spacing:{"0" if is_hi else "-0.02em"};
        text-wrap:balance; max-width:98%;
      }}
      .rh {{ color:#C8102E; }}
      .media-stage {{
        position:relative; flex:1; width:100%; overflow:hidden; background:#0A0A0D;
        display:flex; align-items:center; justify-content:center;
      }}
      .media-stage img {{
        width:100%; height:100%; object-fit:contain; object-position:center center;
        filter:contrast(1.05) saturate(1.06);
      }}
      .media-scrim {{
        position:absolute; inset:0;
        background:linear-gradient(180deg, rgba(0,0,0,0.0) 0%, rgba(0,0,0,0.0) 76%, rgba(10,10,10,0.68) 100%);
        pointer-events:none;
      }}
      .topic-tag {{
        position:absolute; left:{int(30*fs)}px; bottom:{int(24*fs)}px;
        background:{pill_bg}; color:#FFFFFF;
        font-family:'Oswald','Noto Sans Devanagari',sans-serif;
        font-size:{int(22*fs)}px; font-weight:700; letter-spacing:0.07em; text-transform:uppercase;
        padding:{int(7*fs)}px {int(18*fs)}px; border-radius:999px;
        border:2px solid rgba(255,255,255,0.24);
        box-shadow:0 8px 20px rgba(0,0,0,0.45);
      }}
      .bot-bar {{
        background:#0A0A0A; color:#FFFFFF;
        padding:{int(34*fs)}px {int(46*fs)}px {int(18*fs)}px;
        text-align:center; border-top:4px solid #F5E628; z-index:4;
      }}
      .bot-copy {{
        font-size:{bot_sz}px; font-weight:800; line-height:{"1.38" if is_hi else "1.28"};
        letter-spacing:-0.01em; color:#FFFFFF; margin-bottom:{int(22*fs)}px;
      }}
      .yh {{ color:#F5E628; }}
      .footer {{
        display:flex; justify-content:space-between; align-items:center;
        padding-top:{int(10*fs)}px; border-top:1px solid rgba(255,255,255,0.16);
        font-family:'Montserrat',sans-serif; font-size:{int(17*fs)}px; font-weight:800;
        letter-spacing:0.12em; text-transform:uppercase; color:rgba(255,255,255,0.72);
      }}
      .wm {{ color:#F5E628; letter-spacing:0.18em; }}
    """

    media_el = f'<img src="{img}" alt="" />' if img else ""
    body = f"""
      <div class="card">
        <div class="top-banner">
          <div class="brand-pill">{brand_pill}</div>
          <div class="head">{head_html}</div>
        </div>
        <div class="media-stage">
          {media_el}
          <div class="media-scrim"></div>
          <div class="topic-tag">{kicker_esc}</div>
        </div>
        <div class="bot-bar">
          <div class="bot-copy">{bot_html}</div>
          <div class="footer"><span>{handle_esc}</span><span class="wm">{brand_pill}</span></div>
        </div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _build_viral_vs_split(ctx: dict[str, Any]) -> str:
    """@thedearcrush-inspired 2-Photo Split Comparison / Stat-Callout 3:4 grid-safe card."""
    w, h = ctx["width"], ctx["height"]
    is_hi = ctx["is_hi"]
    card_top, card_h, fs = _viral_card_geometry(w, h)

    headline = str(ctx.get("card_headline") or f"{ctx['h_top']} {ctx['h_hi']}".strip())
    emoji = str(ctx.get("card_emoji") or "").strip()
    if emoji and emoji not in headline:
        head_html = f"{_apply_inline_highlight(headline, ctx.get('highlight_words') or [], 'rh')} {html.escape(emoji)}"
    else:
        head_html = _apply_inline_highlight(headline, ctx.get("highlight_words") or [], "rh")

    hlen = len(headline)
    if is_hi:
        head_sz = int((44 if hlen > 95 else (50 if hlen > 62 else 56)) * fs)
    else:
        head_sz = int((42 if hlen > 95 else (49 if hlen > 64 else 56)) * fs)

    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] if (ctx["second_photo"] and ctx["second_photo"] != img1) else ""
    # STRICT ZERO PHOTO REUSE: degrade to single-photo viral_tabloid if no distinct 2nd photo exists!
    if not img2:
        return _build_viral_tabloid(ctx)
    l_label = _esc(ctx.get("compare_left_label") or ("पहले" if is_hi else "PART 1"))
    l_stat = _esc(ctx.get("compare_left_stat") or "")
    r_label = _esc(ctx.get("compare_right_label") or ("अब" if is_hi else "UPDATE"))
    r_stat = _esc(ctx.get("compare_right_stat") or "")
    show_vs = bool(ctx.get("is_comparison"))

    bot_text = str(ctx.get("bottom_bar_text") or ctx["sub"] or "")
    bot_hl = str(ctx.get("bottom_highlight") or "")
    bot_html = _apply_inline_highlight(bot_text, bot_hl, "yh")
    bot_sz = int((29 if len(bot_text) > 105 else 33) * fs)

    brand_pill = _esc(_brand_pill_label(ctx["brand_name"]))
    handle_esc = _esc(ctx["brand_handle"])

    css = f"""
      body {{ background:#000000; font-family:'Inter','Montserrat','Noto Sans Devanagari',sans-serif; color:#FFFFFF; }}
      .card {{
        position:absolute; left:0; top:{card_top}px; width:{w}px; height:{card_h}px;
        display:flex; flex-direction:column; overflow:hidden; background:#0A0A0A;
      }}
      .top-banner {{
        position:relative; background:#F5E628; color:#0A0A0A;
        padding:{int(44*fs)}px {int(42*fs)}px {int(32*fs)}px;
        display:flex; align-items:center; justify-content:center; text-align:center;
        min-height:{int(240*fs)}px; z-index:4;
      }}
      .brand-pill {{
        position:absolute; top:{int(-14*fs)}px; right:{int(28*fs)}px;
        background:#FFFFFF; color:#0A0A0A;
        font-family:'Montserrat',sans-serif; font-size:{int(20*fs)}px; font-weight:900;
        letter-spacing:0.10em; padding:{int(16*fs)}px {int(24*fs)}px {int(9*fs)}px;
        border-radius:0 0 12px 12px; transform:rotate(-2deg);
        box-shadow:0 8px 20px rgba(0,0,0,0.28); z-index:6;
      }}
      .head {{
        font-size:{head_sz}px; font-weight:900;
        line-height:{"1.28" if is_hi else "1.14"}; letter-spacing:{"0" if is_hi else "-0.02em"};
      }}
      .rh {{ color:#C8102E; }}
      .split-stage {{
        position:relative; flex:1; display:grid; grid-template-rows:1fr 1fr; gap:8px;
        background:#000000; overflow:hidden; padding:6px 0;
      }}
      .half {{
        position:relative; overflow:hidden; background:#0A0A0D;
        display:flex; align-items:center; justify-content:center;
      }}
      .half img {{ width:100%; height:100%; object-fit:contain; object-position:center center; filter:contrast(1.05) saturate(1.06); }}
      .hscrim {{
        position:absolute; inset:0;
        background:linear-gradient(90deg, rgba(0,0,0,0.72) 0%, rgba(0,0,0,0.18) 38%, rgba(0,0,0,0.0) 72%);
        pointer-events:none;
      }}
      .hmeta {{
        position:absolute; left:{int(28*fs)}px; bottom:{int(24*fs)}px;
        display:flex; flex-direction:column; align-items:flex-start; text-align:left; gap:{int(8*fs)}px;
        padding:0; z-index:3;
      }}
      .pill-red {{
        display:inline-block; background:#B81123; color:#FFFFFF;
        font-family:'Oswald','Noto Sans Devanagari',sans-serif;
        font-size:{int(24*fs)}px; font-weight:700; letter-spacing:0.08em; text-transform:uppercase;
        padding:{int(6*fs)}px {int(22*fs)}px; border-radius:999px;
        box-shadow:0 6px 16px rgba(0,0,0,0.45);
      }}
      .stat-yellow {{
        font-family:'Montserrat','Noto Sans Devanagari',sans-serif;
        font-size:{int(42*fs)}px; font-weight:900; color:#F5E628;
        text-shadow:0 4px 18px rgba(0,0,0,0.9); line-height:1.05;
      }}
      .vs-badge {{
        position:absolute; left:50%; top:50%; transform:translate(-50%,-50%);
        width:{int(78*fs)}px; height:{int(78*fs)}px; border-radius:50%;
        background:#F5E628; color:#0A0A0A; border:5px solid #0A0A0A;
        display:flex; align-items:center; justify-content:center;
        font-family:'Oswald',sans-serif; font-size:{int(30*fs)}px; font-weight:700;
        box-shadow:0 10px 28px rgba(0,0,0,0.65); z-index:5;
      }}
      .bot-bar {{
        background:#0A0A0A; color:#FFFFFF;
        padding:{int(28*fs)}px {int(42*fs)}px {int(16*fs)}px;
        text-align:center; border-top:4px solid #F5E628; z-index:4;
      }}
      .bot-copy {{
        font-size:{bot_sz}px; font-weight:800; line-height:{"1.38" if is_hi else "1.28"};
        margin-bottom:{int(18*fs)}px;
      }}
      .yh {{ color:#F5E628; }}
      .footer {{
        display:flex; justify-content:space-between; align-items:center;
        padding-top:{int(10*fs)}px; border-top:1px solid rgba(255,255,255,0.16);
        font-family:'Montserrat',sans-serif; font-size:{int(17*fs)}px; font-weight:800;
        letter-spacing:0.12em; text-transform:uppercase; color:rgba(255,255,255,0.72);
      }}
      .wm {{ color:#F5E628; letter-spacing:0.18em; }}
    """

    vs_el = '<div class="vs-badge">VS</div>' if show_vs else ""
    l_stat_el = f'<div class="stat-yellow">{l_stat}</div>' if l_stat else ""
    r_stat_el = f'<div class="stat-yellow">{r_stat}</div>' if r_stat else ""
    body = f"""
      <div class="card">
        <div class="top-banner">
          <div class="brand-pill">{brand_pill}</div>
          <div class="head">{head_html}</div>
        </div>
        <div class="split-stage">
          <div class="half">
            <img src="{img1}" alt="" />
            <div class="hscrim"></div>
            <div class="hmeta"><div class="pill-red">{l_label}</div>{l_stat_el}</div>
          </div>
          <div class="half">
            <img src="{img2}" alt="" />
            <div class="hscrim"></div>
            <div class="hmeta"><div class="pill-red">{r_label}</div>{r_stat_el}</div>
          </div>
          {vs_el}
        </div>
        <div class="bot-bar">
          <div class="bot-copy">{bot_html}</div>
          <div class="footer"><span>{handle_esc}</span><span class="wm">{brand_pill}</span></div>
        </div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _build_breaking_spotlight(ctx: dict[str, Any]) -> str:
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    accent_bg, _ = ctx["accent_pair"]
    font_scale = 1.0 if h >= 1700 else 0.78

    img = ctx["hero_photo"]
    brand = _esc(ctx["brand_name"])
    handle = _esc(ctx["brand_handle"])
    kicker = _esc(ctx["kicker"])
    h_top = _esc(ctx["h_top"])
    h_hi = _esc(ctx["h_hi"])
    sub = _esc(ctx["sub"])
    cta = _esc(ctx["cta"])

    css = f"""
      body {{ background:#111318; color:#FFFFFF; font-family:'Montserrat','Noto Sans Devanagari',sans-serif; }}
      .bg {{ position:absolute; inset:0; width:100%; height:100%; object-fit:cover; opacity:0.34; filter:contrast(1.1); }}
      .scrim {{ position:absolute; inset:0; background:linear-gradient(180deg, rgba(14,16,22,0.88) 0%, rgba(14,16,22,0.52) 42%, rgba(14,16,22,0.96) 76%, #0D0F14 100%); }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; z-index:2; display:flex; flex-direction:column; justify-content:space-between; }}
      .top {{ display:flex; justify-content:space-between; align-items:center; }}
      .brand {{ font-family:'Playfair Display',serif; font-size:{int(34*font_scale)}px; font-weight:900; letter-spacing:0.08em; }}
      .badge {{ background:{accent_bg}; color:#111111; font-family:'Oswald','Noto Sans Devanagari',sans-serif; font-size:{int(26*font_scale)}px; font-weight:700; padding:8px 20px; border-radius:8px; letter-spacing:0.06em; }}
      .pframe {{ width:100%; height:{int(520*font_scale)}px; border-radius:24px; overflow:hidden; border:4px solid rgba(255,255,255,0.22); box-shadow:0 28px 60px rgba(0,0,0,0.45); }}
      .pframe img {{ width:100%; height:100%; object-fit:cover; }}
      .hl {{ font-family:'Oswald','Noto Sans Devanagari',sans-serif; font-size:{int((66 if is_hi else 76)*font_scale)}px; font-weight:700; line-height:{"1.18" if is_hi else "1.02"}; text-transform:{"none" if is_hi else "uppercase"}; margin-bottom:16px; }}
      .hl span {{ color:{accent_bg}; }}
      .sub {{ font-size:{int((31 if is_hi else 33)*font_scale)}px; font-weight:500; line-height:1.40; color:#E4E4E7; margin-bottom:18px; }}
      .cta {{ border-top:2px solid rgba(255,255,255,0.18); padding-top:14px; display:flex; justify-content:space-between; align-items:center; font-size:{int(24*font_scale)}px; font-weight:700; color:{accent_bg}; }}
    """

    # STRICT ZERO PHOTO REUSE: use dark studio radial glow instead of repeating photo behind pframe
    bg_el = ""
    pframe_el = f'<div class="pframe"><img src="{img}" alt="" /></div>' if img else ""
    body = f"""
      <div style="position:absolute;inset:0;background:radial-gradient(circle at 25% 22%, rgba(245,230,40,0.14), transparent 55%), radial-gradient(circle at 80% 78%, rgba(225,29,72,0.16), transparent 55%), #0D0F14;"></div>
      <div class="safe">
        <div class="top"><div class="brand">{brand}</div><div class="badge">{kicker}</div></div>
        {pframe_el}
        <div>
          <div class="hl">{h_top} <span>{h_hi}</span></div>
          <div class="sub">{sub}</div>
          <div class="cta"><span>{cta}</span><span>{handle}</span></div>
        </div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _build_carousel_slide(ctx: dict[str, Any]) -> str:
    """YELLOW-inspired detail slide: left-bleeding photo, big colored title, large right bullet list."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    accent_bg, _ = ctx["accent_pair"]
    font_scale = 1.0 if h >= 1700 else 0.78

    hi_words = (ctx["h_hi"] or ctx["kicker"].split("•")[0]).split()
    header_word = _esc(" ".join(hi_words[:3]))
    img = ctx["hero_photo"]
    bullets: list[str] = list(ctx.get("bullets") or [])[:4]
    slide_label = f"{ctx['slide_index']:02d} / {ctx['slide_total']:02d}"
    foot = _esc(f"{ctx['brand_name']}  •  {ctx['brand_handle']}")

    # High-contrast title color for light background
    title_color = "#C99A00" if accent_bg.upper() == "#FFD400" else accent_bg

    css = f"""
      body {{ background:#F5F5F5; color:#18181B; font-family:'Montserrat','Noto Sans Devanagari',sans-serif; }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:0; right:{side_p}px; display:flex; flex-direction:column; justify-content:space-between; }}
      .head-row {{ padding-left:{side_p}px; display:flex; justify-content:space-between; align-items:flex-start; gap:16px; }}
      .title {{ font-size:{int((76 if is_hi else 84)*font_scale)}px; font-weight:900; line-height:{"1.15" if is_hi else "1.02"}; text-transform:uppercase; color:{title_color}; text-align:right; flex:1; }}
      .counter {{ font-family:'Oswald',sans-serif; font-size:{int(28*font_scale)}px; font-weight:700; background:#111111; color:#FFFFFF; padding:8px 20px; border-radius:999px; white-space:nowrap; }}
      .mid {{ display:grid; grid-template-columns:0.86fr 1.14fr; gap:30px; align-items:center; flex:1; padding:18px 0; }}
      .left-photo {{ width:100%; height:{int(700*font_scale)}px; border-top-right-radius:36px; border-bottom-right-radius:36px; overflow:hidden; box-shadow:14px 24px 50px rgba(0,0,0,0.20); border:6px solid #FFFFFF; border-left:none; background:#E4E4E7; }}
      .left-photo img {{ width:100%; height:100%; object-fit:cover; }}
      .bullets {{ display:flex; flex-direction:column; gap:28px; }}
      .bitem {{ font-size:{int((37 if is_hi else 39)*font_scale)}px; font-weight:700; line-height:1.34; color:#18181B; padding-left:22px; border-left:7px solid {title_color}; }}
      .foot-row {{ padding-left:{side_p}px; display:flex; justify-content:space-between; align-items:center; font-size:{int(24*font_scale)}px; font-weight:700; color:#52525B; }}
      .next {{ font-size:{int(42*font_scale)}px; font-weight:900; color:#111111; }}
    """

    lp_el = f'<div class="left-photo"><img src="{img}" alt="" /></div>' if img else '<div class="left-photo"></div>'
    bullets_html = "".join(f'<div class="bitem">{_esc(b)}</div>' for b in bullets)
    body = f"""
      <div class="safe">
        <div class="head-row"><div class="counter">{slide_label}</div><div class="title">{header_word}</div></div>
        <div class="mid">{lp_el}<div class="bullets">{bullets_html}</div></div>
        <div class="foot-row"><span>{foot}</span><span class="next">›</span></div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _build_carousel_cta(ctx: dict[str, Any]) -> str:
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    accent_bg, _ = ctx["accent_pair"]
    font_scale = 1.0 if h >= 1700 else 0.78

    brand = _esc(ctx["brand_name"])
    handle = _esc(ctx["brand_handle"])
    verdict_lbl = "निष्कर्ष • मुख्य बात" if is_hi else "THE BOTTOM LINE"
    verdict = _esc(ctx["sub"])
    cta = _esc(ctx["cta"])
    follow_msg = (
        f"रोज़ाना तेज़ और सटीक खबरों के लिए फॉलो करें {handle}"
        if is_hi
        else f"Save, Share & Follow {handle} for daily updates"
    )

    css = f"""
      body {{ background:#111318; color:#FFFFFF; font-family:'Montserrat','Noto Sans Devanagari',sans-serif; }}
      .glow {{ position:absolute; width:760px; height:760px; border-radius:50%; background:{accent_bg}; opacity:0.14; top:-160px; right:-160px; filter:blur(24px); }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; display:flex; flex-direction:column; justify-content:space-between; }}
      .brand {{ font-family:'Playfair Display',serif; font-size:{int(54*font_scale)}px; font-weight:900; letter-spacing:0.08em; border-bottom:4px solid {accent_bg}; align-self:flex-start; padding-bottom:8px; }}
      .card {{ background:#1B1F2A; border:2px solid rgba(255,255,255,0.12); border-radius:26px; padding:48px 42px; }}
      .lbl {{ font-family:'Oswald','Noto Sans Devanagari',sans-serif; font-size:{int(28*font_scale)}px; font-weight:700; letter-spacing:0.08em; color:{accent_bg}; margin-bottom:20px; }}
      .verdict {{ font-size:{int((40 if is_hi else 42)*font_scale)}px; font-weight:700; line-height:1.36; color:#FFFFFF; margin-bottom:28px; }}
      .cta-q {{ font-size:{int((44 if is_hi else 48)*font_scale)}px; font-weight:900; line-height:1.26; color:{accent_bg}; }}
      .follow {{ background:{accent_bg}; color:#111111; border-radius:16px; padding:24px 28px; font-size:{int((28 if is_hi else 30)*font_scale)}px; font-weight:800; text-align:center; }}
    """

    body = f"""
      <div class="glow"></div>
      <div class="safe">
        <div class="brand">{brand}</div>
        <div class="card">
          <div class="lbl">{verdict_lbl}</div>
          <div class="verdict">{verdict}</div>
          <div class="cta-q">{cta}</div>
        </div>
        <div class="follow">{_esc(follow_msg)}</div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _barcode_svg(fill: str = "#111111") -> str:
    bars = [4, 2, 6, 2, 3, 5, 2, 2, 6, 3, 2, 4, 2, 5, 2, 3, 6, 2, 4, 2]
    x = 0
    rects = []
    for i, bw in enumerate(bars):
        if i % 2 == 0:
            rects.append(f'<rect x="{x}" y="0" width="{bw}" height="38" fill="{fill}"/>')
        x += bw + 2
    return f'<svg viewBox="0 0 {x} 38" width="{x*2}" height="38" xmlns="http://www.w3.org/2000/svg">{"".join(rects)}</svg>'


def _build_mag_cover(ctx: dict[str, Any]) -> str:
    """Page 1: Ceramica + Travel Guide magazine cover in 9:16."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    font_scale = 1.0 if h >= 1700 else 0.78

    brand = _esc(ctx["brand_name"])
    handle = _esc(ctx["brand_handle"])
    kicker = _esc(ctx["kicker"])
    title = _esc(f"{ctx['h_top']} {ctx['h_hi']}".strip())
    sub = _esc(ctx["sub"])
    img = ctx["hero_photo"]
    issue_txt = f"अंक 01  •  {_format_date(True)}" if is_hi else f"ISSUE 01  •  {_format_date(False)}"
    swipe_lbl = "स्वाइप करें  →" if is_hi else "SWIPE TO READ  →"

    css = f"""
      body {{ background:#362721; color:#F5EFEA; font-family:'Montserrat','Noto Sans Devanagari',sans-serif; }}
      .spine {{ position:absolute; left:40px; top:0; bottom:0; width:2px; background:rgba(255,255,255,0.12); }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; display:flex; flex-direction:column; justify-content:space-between; }}
      .topbar {{ display:flex; justify-content:space-between; align-items:center; font-size:{int(21*font_scale)}px; font-weight:600; letter-spacing:0.06em; color:#E7DFD7; }}
      .frame {{ background:#F7F3EE; padding:26px; color:#181512; position:relative; box-shadow:0 28px 70px rgba(0,0,0,0.42); }}
      .photo-box {{ position:relative; width:100%; height:{int(680*font_scale)}px; overflow:hidden; background:#D6CEC6; }}
      .photo-box img {{ width:100%; height:100%; object-fit:cover; }}
      .barcode-tag {{ position:absolute; top:22px; right:22px; background:#FFFFFF; padding:10px 14px; box-shadow:0 8px 24px rgba(0,0,0,0.18); display:flex; flex-direction:column; align-items:center; gap:4px; }}
      .barcode-cap {{ font-size:13px; font-weight:700; letter-spacing:0.12em; color:#181512; }}
      .cover-mast {{ font-family:'Playfair Display','Noto Sans Devanagari',serif; font-size:{int((66 if is_hi else 74)*font_scale)}px; font-weight:900; line-height:1.05; letter-spacing:-0.01em; color:#362721; margin-top:-36px; position:relative; z-index:2; background:#F7F3EE; display:inline-block; padding:8px 18px 4px 0; }}
      .cover-hl {{ font-size:{int((40 if is_hi else 44)*font_scale)}px; font-weight:800; line-height:{"1.26" if is_hi else "1.14"}; color:#181512; margin-top:8px; }}
      .cover-sub {{ font-size:{int((26 if is_hi else 27)*font_scale)}px; font-weight:500; line-height:1.38; color:#4A3F39; margin-top:10px; }}
      .foot {{ display:grid; grid-template-columns:1fr auto; gap:20px; align-items:end; border-top:1.5px solid rgba(245,239,234,0.28); padding-top:16px; }}
      .fmeta {{ font-size:{int(21*font_scale)}px; font-weight:600; color:#DFD4C9; letter-spacing:0.04em; }}
      .fswipe {{ font-size:{int(26*font_scale)}px; font-weight:800; letter-spacing:0.06em; color:#FFD400; }}
    """

    p_el = f'<img src="{img}" alt="" />' if img else ""
    body = f"""
      <div class="spine"></div>
      <div class="safe">
        <div class="topbar"><span>{brand} MAGAZINE</span><span>{kicker}</span></div>
        <div class="frame">
          <div class="photo-box">
            {p_el}
            <div class="barcode-tag">{_barcode_svg("#181512")}<div class="barcode-cap">{_esc(issue_txt)}</div></div>
          </div>
          <div class="cover-mast">{brand}.</div>
          <div class="cover-hl">{title}</div>
          <div class="cover-sub">{sub}</div>
        </div>
        <div class="foot">
          <div class="fmeta">{handle}  •  01 / {ctx["slide_total"]:02d}</div>
          <div class="fswipe">{swipe_lbl}</div>
        </div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _split_drop_cap(text: str, is_hi: bool) -> tuple[str, str]:
    """Extract first visual character/akshar cleanly without stranding Devanagari matras."""
    s = (text or "").strip()
    if not s:
        return ("क" if is_hi else "A"), ""
    m = re.match(r"^([^\s\u0900-\u0903\u093A-\u094F\u0951-\u0957\u0962-\u0963][\u0900-\u0903\u093A-\u094F\u0951-\u0957\u0962-\u0963]*(?:\u094D[\u0904-\u0939][\u0900-\u0903\u093A-\u094F\u0951-\u0957\u0962-\u0963]*)?)", s)
    if m:
        cap = m.group(1)
        return cap, s[len(cap):].lstrip()
    return s[:1], s[1:].lstrip()


def _build_mag_editorial_page(ctx: dict[str, Any]) -> str:
    """Page 2: Stampo Yellow magazine spread with Drop Cap, yellow photo frame & yellow pull-quote."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    font_scale = 1.0 if h >= 1700 else 0.78

    img = ctx["hero_photo"]
    bullets = list(ctx.get("bullets") or [])
    lead_para = str(bullets[0] if bullets else ctx["body_summary"]).strip()
    pull_quote = str(bullets[1] if len(bullets) > 1 else ctx["quote_text"]).strip()
    extra_para = str(bullets[2] if len(bullets) > 2 else ctx["sub"]).strip()
    drop_char, rest_para = _split_drop_cap(lead_para, is_hi)

    head_txt = _esc(ctx["h_top"] or ctx["kicker"])
    deck_txt = _esc(ctx["sub"])
    brand = _esc(ctx["brand_name"])
    page_num = f"{ctx['slide_index']:02d}"

    css = f"""
      body {{ background:#F5F5F4; color:#18181B; font-family:'Inter','Noto Sans Devanagari',sans-serif; }}
      .notes-rail {{ position:absolute; right:18px; top:48%; writing-mode:vertical-rl; font-size:15px; font-weight:700; letter-spacing:0.18em; color:#71717A; text-transform:uppercase; }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; display:flex; flex-direction:column; justify-content:space-between; }}
      .top-grid {{ display:grid; grid-template-columns:1.12fr 0.88fr; gap:28px; align-items:start; }}
      .mhead {{ font-family:'Oswald','Noto Sans Devanagari',sans-serif; font-size:{int((58 if is_hi else 66)*font_scale)}px; font-weight:700; line-height:{"1.16" if is_hi else "1.0"}; text-transform:uppercase; color:#111111; margin-bottom:14px; }}
      .y-sq {{ width:48px; height:48px; background:#E5CE17; margin-bottom:18px; }}
      .mdeck {{ font-size:{int((28 if is_hi else 29)*font_scale)}px; font-weight:600; line-height:1.38; color:#3F3F46; margin-bottom:24px; }}
      .drop-row {{ display:flex; gap:18px; align-items:flex-start; margin-bottom:24px; }}
      .drop-box {{ min-width:88px; height:88px; border:2.5px solid #18181B; display:grid; place-items:center; font-family:'Oswald','Noto Sans Devanagari',sans-serif; font-size:48px; font-weight:700; color:#111111; background:#FFFFFF; }}
      .pcopy {{ font-size:{int((30 if is_hi else 31)*font_scale)}px; font-weight:500; line-height:1.44; color:#18181B; }}
      .yframe {{ background:#E5CE17; padding:18px; box-shadow:0 22px 48px rgba(0,0,0,0.14); }}
      .yframe img {{ width:100%; height:{int(540*font_scale)}px; object-fit:cover; filter:grayscale(100%) contrast(1.1); display:block; }}
      .yquote {{ background:#E5CE17; padding:30px 32px; margin-top:22px; font-size:{int((33 if is_hi else 35)*font_scale)}px; font-weight:800; line-height:1.34; color:#111111; }}
      .bot-rule {{ border-top:2px solid #18181B; padding-top:12px; display:flex; justify-content:space-between; align-items:center; font-size:{int(21*font_scale)}px; font-weight:700; letter-spacing:0.08em; color:#3F3F46; }}
    """

    img_el = f'<img src="{img}" alt="" />' if img else ""
    body = f"""
      <div class="notes-rail">EDITORIAL NOTES • {brand}</div>
      <div class="safe">
        <div class="top-grid">
          <div>
            <div class="mhead">{head_txt}</div>
            <div class="y-sq"></div>
            <div class="mdeck">{deck_txt}</div>
            <div class="drop-row">
              <div class="drop-box">{_esc(drop_char)}</div>
              <div class="pcopy">{_esc(rest_para)}</div>
            </div>
            <div class="pcopy" style="color:#3F3F46;">{_esc(extra_para)}</div>
          </div>
          <div>
            <div class="yframe">{img_el}</div>
            <div class="yquote">“{_esc(pull_quote)}”</div>
          </div>
        </div>
        <div class="bot-rule"><span>{page_num}  •  {brand}</span><span>{"आगे पढ़ें ›" if is_hi else "NEXT PAGE ›"}</span></div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _build_mag_numbered_page(ctx: dict[str, Any]) -> str:
    """Page 3: Travel Guide magazine spread with giant page number, 1-2-3 points & impact stat."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    font_scale = 1.0 if h >= 1700 else 0.78

    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] if (ctx["second_photo"] and ctx["second_photo"] != img1) else ""
    bullets = list(ctx.get("bullets") or [])
    pts = [
        bullets[0] if len(bullets) > 0 else ctx["sub"],
        bullets[1] if len(bullets) > 1 else ctx["body_summary"],
        bullets[2] if len(bullets) > 2 else ctx["cta"],
    ]

    kicker_top = _esc(ctx["kicker"].split("•")[0].strip())
    big_sub = _esc(ctx["h_hi"] or ctx["h_top"])
    page_num = f"{ctx['slide_index']:02d}"
    score = int(ctx.get("score") or 94)
    stat_label = "इम्पैक्ट स्कोर" if is_hi else "IMPACT SCORE"
    brand = _esc(ctx["brand_name"])

    css = f"""
      body {{ background:#FAFAFA; color:#18181B; font-family:'Montserrat','Noto Sans Devanagari',sans-serif; }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; display:flex; flex-direction:column; justify-content:space-between; }}
      .hdr {{ display:flex; justify-content:space-between; align-items:flex-end; border-bottom:1.5px solid #D4D4D8; padding-bottom:14px; }}
      .hdr-k {{ font-size:{int(24*font_scale)}px; font-weight:600; letter-spacing:0.14em; text-transform:uppercase; color:#52525B; }}
      .hdr-t {{ font-size:{int((44 if is_hi else 50)*font_scale)}px; font-weight:300; letter-spacing:0.06em; text-transform:uppercase; color:#111111; line-height:1.08; margin-top:6px; }}
      .giant-num {{ font-size:{int(116*font_scale)}px; font-weight:300; line-height:0.85; color:#A1A1AA; letter-spacing:-0.04em; }}
      .banner-wrap {{ position:relative; height:{int(410*font_scale)}px; margin:16px 0; }}
      .banner {{ width:100%; height:100%; object-fit:cover; }}
      .thumbs {{ position:absolute; right:18px; bottom:-18px; display:flex; gap:12px; background:#FFFFFF; padding:10px; box-shadow:0 16px 36px rgba(0,0,0,0.16); }}
      .thumbs img {{ width:148px; height:104px; object-fit:cover; }}
      .num-cols {{ display:grid; grid-template-columns:repeat(3, 1fr); gap:22px; margin-top:16px; }}
      .ncol {{ border-top:2px solid #18181B; padding-top:12px; }}
      .n-idx {{ font-size:{int(58*font_scale)}px; font-weight:300; color:#A1A1AA; line-height:1.0; margin-bottom:8px; }}
      .n-txt {{ font-size:{int((26 if is_hi else 27)*font_scale)}px; font-weight:600; line-height:1.38; color:#18181B; }}
      .stat-bar {{ display:flex; justify-content:space-between; align-items:center; background:#F1F5F9; padding:22px 26px; border-left:8px solid #111111; }}
      .stat-left {{ display:flex; align-items:center; gap:18px; }}
      .circ {{ width:76px; height:76px; border-radius:50%; object-fit:cover; border:3px solid #FFFFFF; box-shadow:0 6px 18px rgba(0,0,0,0.12); }}
      .stat-src {{ font-size:{int(25*font_scale)}px; font-weight:700; color:#18181B; }}
      .stat-val {{ font-size:{int(54*font_scale)}px; font-weight:900; color:#111111; line-height:1.0; text-align:right; }}
      .stat-lbl {{ font-size:{int(18*font_scale)}px; font-weight:700; letter-spacing:0.12em; color:#52525B; text-align:right; }}
      .foot {{ display:flex; justify-content:space-between; font-size:{int(20*font_scale)}px; font-weight:700; color:#52525B; }}
    """

    # STRICT ZERO PHOTO REUSE inside mag_numbered_page (banner uses img1, single thumb uses img2)
    b_el = f'<img class="banner" src="{img1}" alt="" />' if img1 else ""
    t1_el = ""
    t2_el = f'<img src="{img2}" alt="" />' if img2 else ""
    circ_el = ""
    cols_html = "".join(
        f'<div class="ncol"><div class="n-idx">{i}</div><div class="n-txt">{_esc(p)}</div></div>'
        for i, p in enumerate(pts, start=1)
    )
    body = f"""
      <div class="safe">
        <div class="hdr">
          <div><div class="hdr-k">{kicker_top}</div><div class="hdr-t">{big_sub}</div></div>
          <div class="giant-num">{page_num}</div>
        </div>
        <div class="banner-wrap">{b_el}<div class="thumbs">{t1_el}{t2_el}</div></div>
        <div class="num-cols">{cols_html}</div>
        <div class="stat-bar">
          <div class="stat-left">{circ_el}<div class="stat-src">{_esc(ctx["quote_author"])}</div></div>
          <div><div class="stat-val">{score}/100</div><div class="stat-lbl">{stat_label}</div></div>
        </div>
        <div class="foot"><span>P/{page_num} • {brand}</span><span>{"आगे पढ़ें ›" if is_hi else "NEXT PAGE ›"}</span></div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _build_mag_feature_page(ctx: dict[str, Any]) -> str:
    """Page 4: Ceramica + Le Jardin split espresso/cream spread with large pull-quote & dual photos."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    font_scale = 1.0 if h >= 1700 else 0.78

    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] if (ctx["second_photo"] and ctx["second_photo"] != img1) else ""
    quote = _esc(ctx["quote_text"])
    sub_lbl = "आगे का विश्लेषण" if is_hi else "DEEP DIVE • KEY CONTEXT"
    body_txt = _esc(ctx["body_summary"])
    sec_txt = _esc(ctx["second_body_1"])
    brand = _esc(ctx["brand_name"])
    page_num = f"{ctx['slide_index']:02d}"

    css = f"""
      body {{ background:#EDE6DF; color:#181512; font-family:'Montserrat','Noto Sans Devanagari',sans-serif; }}
      .dark-top {{ position:absolute; top:0; left:0; right:0; height:52%; background:#362721; }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; z-index:2; display:flex; flex-direction:column; justify-content:space-between; }}
      .top-split {{ display:grid; grid-template-columns:1.05fr 0.95fr; gap:26px; align-items:center; color:#F5EFEA; }}
      .qmark {{ font-family:'Playfair Display',serif; font-size:96px; line-height:0.6; color:#FFD400; margin-bottom:10px; }}
      .qcopy {{ font-size:{int((34 if is_hi else 36)*font_scale)}px; font-weight:700; line-height:1.34; color:#FFFFFF; }}
      .p-dark {{ width:100%; height:{int(420*font_scale)}px; object-fit:cover; border:6px solid #EDE6DF; box-shadow:0 22px 48px rgba(0,0,0,0.35); }}
      .bot-split {{ display:grid; grid-template-columns:0.86fr 1.14fr; gap:28px; align-items:center; background:#F7F3EE; padding:28px; box-shadow:0 20px 50px rgba(0,0,0,0.08); }}
      .p-cream {{ width:100%; height:{int(380*font_scale)}px; object-fit:cover; }}
      .slbl {{ font-family:'Oswald','Noto Sans Devanagari',sans-serif; font-size:{int(26*font_scale)}px; font-weight:700; letter-spacing:0.08em; color:#7C2D12; margin-bottom:12px; }}
      .btxt {{ font-size:{int((28 if is_hi else 29)*font_scale)}px; font-weight:600; line-height:1.42; color:#292524; margin-bottom:14px; }}
      .foot {{ display:flex; justify-content:space-between; font-size:{int(20*font_scale)}px; font-weight:700; color:#57534E; }}
    """

    p1_el = f'<img class="p-dark" src="{img1}" alt="" />' if img1 else ""
    p2_el = f'<img class="p-cream" src="{img2}" alt="" />' if img2 else ""
    body = f"""
      <div class="dark-top"></div>
      <div class="safe">
        <div class="top-split">
          <div><div class="qmark">“</div><div class="qcopy">{quote}</div></div>
          <div>{p1_el}</div>
        </div>
        <div class="bot-split">
          <div>{p2_el}</div>
          <div>
            <div class="slbl">{sub_lbl}</div>
            <div class="btxt">{body_txt}</div>
            <div class="btxt" style="color:#57534E;">{sec_txt}</div>
          </div>
        </div>
        <div class="foot"><span>P/{page_num} • {brand}</span><span>{"आगे पढ़ें ›" if is_hi else "FINAL PAGE ›"}</span></div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def _build_mag_thankyou_page(ctx: dict[str, Any]) -> str:
    """Page 5: Ceramica dark closing back-cover page with THANK YOU., debate CTA & barcode."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    font_scale = 1.0 if h >= 1700 else 0.78

    img = ctx["hero_photo"]
    brand = _esc(ctx["brand_name"])
    handle = _esc(ctx["brand_handle"])
    ty_head = "धन्यवाद।" if is_hi else "THANK YOU."
    cta = _esc(ctx["cta"])
    sub = _esc(ctx["sub"])
    follow_txt = (
        f"रोज़ाना मैगज़ीन स्टाइल न्यूज़ के लिए फॉलो करें {handle}"
        if is_hi
        else f"Save, Share & Follow {handle} for daily magazine editions"
    )
    page_num = f"{ctx['slide_index']:02d}"

    css = f"""
      body {{ background:#181514; color:#F5EFEA; font-family:'Montserrat','Noto Sans Devanagari',sans-serif; }}
      .bg {{ position:absolute; inset:0; width:100%; height:100%; object-fit:cover; opacity:0.24; filter:grayscale(100%) contrast(1.1); }}
      .scrim {{ position:absolute; inset:0; background:linear-gradient(180deg, rgba(24,21,20,0.90) 0%, rgba(24,21,20,0.68) 48%, rgba(24,21,20,0.96) 100%); }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; z-index:2; display:flex; flex-direction:column; justify-content:space-between; }}
      .top {{ display:flex; justify-content:space-between; font-size:{int(22*font_scale)}px; font-weight:700; letter-spacing:0.08em; color:#D6CEC6; }}
      .ty {{ font-family:'Playfair Display','Noto Sans Devanagari',serif; font-size:{int(88*font_scale)}px; font-weight:900; line-height:1.0; color:#FFFFFF; margin-bottom:26px; }}
      .box {{ border-left:6px solid #FFD400; padding-left:26px; }}
      .cta {{ font-size:{int((42 if is_hi else 44)*font_scale)}px; font-weight:800; line-height:1.28; color:#FFD400; margin-bottom:18px; }}
      .sub {{ font-size:{int((30 if is_hi else 31)*font_scale)}px; font-weight:500; line-height:1.42; color:#E7DFD7; }}
      .bot {{ display:flex; justify-content:space-between; align-items:center; gap:20px; border-top:1.5px solid rgba(255,255,255,0.20); padding-top:20px; }}
      .bcode {{ background:#FFFFFF; padding:8px 12px; }}
      .follow {{ font-size:{int((25 if is_hi else 26)*font_scale)}px; font-weight:700; color:#F5EFEA; text-align:right; }}
    """

    bg_el = f'<img class="bg" src="{img}" alt="" />' if img else ""
    body = f"""
      {bg_el}<div class="scrim"></div>
      <div class="safe">
        <div class="top"><span>{brand} • {datetime.now().year}</span><span>P/{page_num}</span></div>
        <div>
          <div class="ty">{ty_head}</div>
          <div class="box">
            <div class="cta">{cta}</div>
            <div class="sub">{sub}</div>
          </div>
        </div>
        <div class="bot">
          <div class="bcode">{_barcode_svg("#181514")}</div>
          <div class="follow">{_esc(follow_txt)}</div>
        </div>
      </div>
    """
    return _wrap_html(ctx["lang"], w, h, css, body)


def build_post_html(
    story: dict[str, Any],
    brief: dict[str, Any],
    news_photo_uri: str,
    character_uri: str,
    template_name: str,
    width: int,
    height: int,
    settings: Settings,
    second_photo_uri: str = "",
    extra_photo_uris: list[str] | None = None,
    cycle_index: int = 0,
    slide_index: int = 1,
    slide_total: int = 1,
) -> str:
    language = str(story.get("language") or "en")
    pillar = str(brief.get("pillar") or "politics")
    is_hi = language == "hi"
    del character_uri  # Only use real extracted/searched photos, never dummy AI/SVG images
    hero_photo = news_photo_uri

    ctx: dict[str, Any] = {
        "lang": language,
        "is_hi": is_hi,
        "width": width,
        "height": height,
        "safe": _safe_insets(width, height),
        "pillar": pillar,
        "accent_pair": DYNAMIC_ACCENTS.get(pillar, DYNAMIC_ACCENTS["politics"]),
        "brand_name": settings.brand_name or "ZENNEWS",
        "brand_handle": settings.brand_handle or "@zennews.daily",
        "kicker": str(brief.get("kicker") or ("बड़ी खबर" if is_hi else "TOP UPDATE")),
        "card_headline": str(brief.get("card_headline") or f"{brief.get('headline_top', '')} {brief.get('headline_highlight', '')}".strip()),
        "card_emoji": str(brief.get("card_emoji") or ""),
        "highlight_words": brief.get("highlight_words") or [],
        "bottom_bar_text": str(brief.get("bottom_bar_text") or brief.get("subheadline") or ""),
        "bottom_highlight": str(brief.get("bottom_highlight") or ""),
        "reel_hook_line": str(brief.get("reel_hook_line") or ""),
        "is_comparison": bool(brief.get("is_comparison", False)),
        "compare_left_label": str(brief.get("compare_left_label") or ""),
        "compare_left_stat": str(brief.get("compare_left_stat") or ""),
        "compare_right_label": str(brief.get("compare_right_label") or ""),
        "compare_right_stat": str(brief.get("compare_right_stat") or ""),
        "h_top": str(brief.get("headline_top") or ""),
        "h_hi": str(brief.get("headline_highlight") or ""),
        "sub": str(brief.get("subheadline") or ""),
        "body_summary": str(brief.get("body_summary") or brief.get("subheadline") or ""),
        "bullets": brief.get("bullets") or [],
        "carousel_slides": brief.get("carousel_slides") or [],
        "cta": str(brief.get("debate_cta") or ""),
        "poll_question": str(brief.get("poll_question") or ("आपकी राय क्या है?" if is_hi else "What's Your Take?")),
        "poll_option_a": str(brief.get("poll_option_a") or ("सहमत 👍" if is_hi else "AGREE 👍")),
        "poll_option_b": str(brief.get("poll_option_b") or ("असहमत ❌" if is_hi else "DISAGREE ❌")),
        "quote_text": str(brief.get("quote_text") or brief.get("subheadline") or brief.get("headline_top") or ""),
        "quote_author": str(brief.get("quote_author") or story.get("primary_source") or "ZENNEWS DESK"),
        "quote_handle": str(brief.get("quote_handle") or settings.brand_handle),
        "second_headline": str(brief.get("second_headline") or brief.get("headline_highlight") or ""),
        "second_subheadline": str(brief.get("second_subheadline") or brief.get("kicker") or ""),
        "second_body_1": str(brief.get("second_body_1") or brief.get("subheadline") or ""),
        "second_body_2": str(brief.get("second_body_2") or brief.get("debate_cta") or ""),
        "intl_one_liner": str(brief.get("intl_one_liner") or ""),
        "shayari_label": str(brief.get("shayari_label") or ("शायरी • मिर्ज़ा ग़ालिब" if is_hi else "SHAYARI • MIRZA GHALIB")),
        "shayari_text": str(brief.get("shayari_text") or ""),
        "hero_photo": hero_photo,
        "second_photo": second_photo_uri,
        "extra_photos": list(extra_photo_uris or []),
        "score": int(story.get("psychology_score") or 94),
        "cycle_index": cycle_index,
        "slide_index": slide_index,
        "slide_total": slide_total,
    }

    if template_name in STYLE_BUILDERS:
        return STYLE_BUILDERS[template_name](ctx, GOOGLE_FONTS_LINK)
    if template_name == "viral_tabloid":
        return _build_viral_tabloid(ctx)
    if template_name == "viral_vs_split":
        return _build_viral_vs_split(ctx)
    if template_name == "morning_zennews":
        return _build_morning_zennews(ctx)
    if template_name == "tweet_news":
        return _build_tweet_news(ctx)
    if template_name == "breaking_spotlight":
        return _build_breaking_spotlight(ctx)
    if template_name == "mag_cover":
        return _build_mag_cover(ctx)
    if template_name == "mag_editorial_page":
        return _build_mag_editorial_page(ctx)
    if template_name == "mag_numbered_page":
        return _build_mag_numbered_page(ctx)
    if template_name == "mag_feature_page":
        return _build_mag_feature_page(ctx)
    if template_name == "mag_thankyou_page":
        return _build_mag_thankyou_page(ctx)
    if template_name == "carousel_cover":
        return _build_regular_news(ctx, is_carousel_cover=True)
    if template_name == "carousel_slide":
        return _build_carousel_slide(ctx)
    if template_name == "carousel_cta":
        return _build_carousel_cta(ctx)
    return _build_regular_news(ctx, is_carousel_cover=False)


class StudioRenderer:
    """Reusable Playwright Chromium renderer for high-DPI 9:16 IG posts, carousels, and Reel frames."""

    def __init__(self) -> None:
        self._pw = None
        self._browser: Browser | None = None

    def __enter__(self) -> "StudioRenderer":
        self._pw = sync_playwright().start()
        launch_args = ["--no-sandbox", "--disable-dev-shm-usage"]
        chrome_mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        try:
            self._browser = self._pw.chromium.launch(headless=True, args=launch_args)
        except Exception:
            if chrome_mac.exists():
                self._browser = self._pw.chromium.launch(
                    headless=True,
                    executable_path=str(chrome_mac),
                    args=launch_args,
                )
            else:
                self._browser = self._pw.chromium.launch(channel="chrome", headless=True, args=launch_args)
        return self

    def __exit__(self, *args: Any) -> None:
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()

    def render_html_to_png(
        self,
        html_doc: str,
        out_path: Path,
        width: int,
        height: int,
        omit_background: bool = False,
    ) -> Path:
        path, _ = self.render_html_to_png_with_box(
            html_doc, out_path, width, height, selector=None, omit_background=omit_background
        )
        return path

    def render_html_to_png_with_box(
        self,
        html_doc: str,
        out_path: Path,
        width: int,
        height: int,
        selector: str | None = None,
        omit_background: bool = False,
    ) -> tuple[Path, dict[str, float] | None]:
        assert self._browser is not None, "StudioRenderer must be used as a context manager"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        page = self._browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        box: dict[str, float] | None = None
        try:
            page.set_content(html_doc, wait_until="domcontentloaded", timeout=20000)
            page.evaluate(
                "() => document.fonts ? Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, 4000))]) : Promise.resolve()"
            )
            page.wait_for_timeout(300)
            if selector:
                box = page.locator(selector).bounding_box()
            page.screenshot(path=str(out_path), type="png", omit_background=omit_background)
        finally:
            page.close()
        return out_path, box

    def render_story_assets(
        self,
        story: dict[str, Any],
        brief: dict[str, Any],
        news_photo_uri: str,
        character_uri: str,
        cycle_index: int,
        out_dir: Path,
        settings: Settings,
        post_size: tuple[int, int] = (1080, 1920),
        template_override: str | None = None,
        second_photo_uri: str = "",
    ) -> dict[str, Any]:
        template = (
            template_override
            if template_override in TEMPLATES
            else SINGLE_TEMPLATES[cycle_index % len(SINGLE_TEMPLATES)]
        )
        lang = story.get("language", "en")
        sid = story.get("story_id", "story")
        pw, ph = post_size

        post_path = out_dir / f"{lang}_{sid}_{template}_post.png"
        reel_frame_path = out_dir / f"{lang}_{sid}_{template}_reel_frame.png"

        post_html = build_post_html(
            story, brief, news_photo_uri, character_uri, template, pw, ph, settings,
            second_photo_uri=second_photo_uri, cycle_index=cycle_index,
        )
        self.render_html_to_png(post_html, post_path, pw, ph)

        if (pw, ph) == (1080, 1920):
            # Already 9:16 — reuse exact rendered PNG for Reel MP4 conversion
            reel_frame_path.write_bytes(post_path.read_bytes())
        else:
            reel_html = build_post_html(
                story, brief, news_photo_uri, character_uri, template, 1080, 1920, settings,
                second_photo_uri=second_photo_uri, cycle_index=cycle_index,
            )
            self.render_html_to_png(reel_html, reel_frame_path, 1080, 1920)

        return {
            "template": template,
            "post_png": post_path,
            "reel_frame_png": reel_frame_path,
        }

    def render_carousel_assets(
        self,
        story: dict[str, Any],
        brief: dict[str, Any],
        news_photo_uri: str,
        character_uri: str,
        out_dir: Path,
        settings: Settings,
        second_photo_uri: str = "",
        extra_photo_uris: list[str] | None = None,
        cycle_index: int = 0,
        slide_size: tuple[int, int] = (1080, 1920),
        style: str = "style1",
    ) -> list[Path]:
        """Render a multi-slide 9:16 Carousel with STRICT ZERO photo reuse across slides."""
        lang = story.get("language", "en")
        sid = story.get("story_id", "story")
        sw, sh = slide_size
        slides_out: list[Path] = []
        extras = list(extra_photo_uris or [])

        if style in ("style1", "style2", "magazine"):
            seq = STYLE1_SEQUENCE if style == "style1" else (STYLE2_SEQUENCE if style == "style2" else MAGAZINE_CAROUSEL_TEMPLATES)
            total_slides = len(seq)
            for idx, tpl in enumerate(seq, start=1):
                slide_path = out_dir / f"{lang}_{sid}_{style}_{idx:02d}_{tpl}.png"
                self.render_html_to_png(
                    build_post_html(
                        story, brief, news_photo_uri, character_uri, tpl, sw, sh, settings,
                        second_photo_uri=second_photo_uri, extra_photo_uris=extras,
                        cycle_index=cycle_index, slide_index=idx, slide_total=total_slides,
                    ),
                    slide_path, sw, sh,
                )
                slides_out.append(slide_path)
            return slides_out

        # Classic carousel: strictly distinct unique photo per slide, "" when pool exhausted
        unique_pool: list[str] = []
        for cand in [news_photo_uri, second_photo_uri, *extras]:
            sc = str(cand or "").strip()
            if sc and sc not in unique_pool:
                unique_pool.append(sc)

        bullets = list(brief.get("bullets") or [brief.get("subheadline", "")])
        mid_chunks = [bullets[i : i + 2] for i in range(0, len(bullets), 2)] or [bullets]
        total_slides = 2 + len(mid_chunks)

        # Slide 1: Cover (unique photo #0)
        cover_path = out_dir / f"{lang}_{sid}_carousel_01_cover.png"
        self.render_html_to_png(
            build_post_html(
                story, brief, (unique_pool[0] if len(unique_pool) >= 1 else ""), character_uri,
                "carousel_cover", sw, sh, settings,
                second_photo_uri="", cycle_index=cycle_index,
                slide_index=1, slide_total=total_slides,
            ),
            cover_path, sw, sh,
        )
        slides_out.append(cover_path)

        # Middle Slides: Detail breakdowns (unique photos #1, #2, ...)
        for idx, chunk in enumerate(mid_chunks, start=2):
            slide_brief = dict(brief)
            slide_brief["bullets"] = chunk
            photo_slot = idx - 1
            slide_photo = unique_pool[photo_slot] if photo_slot < len(unique_pool) else ""
            slide_path = out_dir / f"{lang}_{sid}_carousel_{idx:02d}_slide.png"
            self.render_html_to_png(
                build_post_html(
                    story, slide_brief, slide_photo, character_uri, "carousel_slide", sw, sh, settings,
                    cycle_index=cycle_index + idx, slide_index=idx, slide_total=total_slides,
                ),
                slide_path, sw, sh,
            )
            slides_out.append(slide_path)

        # Final Slide: CTA (zero repeated photo)
        cta_path = out_dir / f"{lang}_{sid}_carousel_{total_slides:02d}_cta.png"
        self.render_html_to_png(
            build_post_html(
                story, brief, "", character_uri, "carousel_cta", sw, sh, settings,
                cycle_index=cycle_index, slide_index=total_slides, slide_total=total_slides,
            ),
            cta_path, sw, sh,
        )
        slides_out.append(cta_path)
        return slides_out
