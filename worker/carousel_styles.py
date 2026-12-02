"""Ordered 6-slide Magazine Carousel builders (Style 1 & Style 2) following RAW references + 10 Typography Rules."""

from __future__ import annotations

import html
from typing import Any


def _esc(val: str | None) -> str:
    return html.escape(str(val or ""), quote=True)


def _wrap_doc(lang: str, width: int, height: int, fonts_link: str, css: str, body: str) -> str:
    return (
        f'<!DOCTYPE html><html lang="{_esc(lang)}"><head><meta charset="UTF-8" />'
        f"{fonts_link}"
        f"<style>*{{box-sizing:border-box;margin:0;padding:0;}}"
        f"body{{width:{width}px;height:{height}px;overflow:hidden;position:relative;}}"
        f"{css}</style></head><body>{body}</body></html>"
    )


def _story_beats(ctx: dict[str, Any]) -> list[str]:
    """Build 6 non-repeating editorial paragraphs/points across slides 1..6."""
    bullets = [str(b).strip() for b in (ctx.get("bullets") or []) if str(b).strip()]
    candidates = [
        ctx.get("sub", ""),
        ctx.get("body_summary", ""),
        *bullets,
        ctx.get("second_body_1", ""),
        ctx.get("second_body_2", ""),
        ctx.get("quote_text", ""),
        ctx.get("cta", ""),
    ]
    unique: list[str] = []
    seen_prefixes: set[str] = set()
    for c in candidates:
        s = str(c or "").strip()
        prefix = s[:36].rstrip(". ").lower()
        if s and prefix and prefix not in seen_prefixes:
            seen_prefixes.add(prefix)
            unique.append(s)
    while len(unique) < 6:
        unique.append(unique[len(unique) % max(1, len(unique))] if unique else ctx.get("h_top", ""))
    return unique


def _underlined_headline_spans(text: str, line_words: int = 3, max_lines: int = 4) -> str:
    """Render stacked lines with crisp underlines matching Style 2 RAW references."""
    words = [w for w in str(text or "").strip().split() if w]
    if not words:
        return "<span>HEADLINE</span>"
    lines: list[str] = []
    for i in range(0, len(words), line_words):
        if len(lines) == max_lines - 1:
            lines.append(" ".join(words[i:]))
            break
        lines.append(" ".join(words[i : i + line_words]))
    return "".join(f"<span>{_esc(ln)}</span>" for ln in lines if ln)


# ==============================================================================
# STYLE 1: Travel-Guide Clean Gallery Magazine (1.jpeg -> 6.jpeg exact order)
# Rules: Montserrat + Inter (+ Noto Sans Devanagari), crisp #FAFAFA, left-aligned body
# ==============================================================================

def _s1_base_css(top_p: int, bot_p: int, side_p: int, scale: float) -> str:
    return f"""
      body {{ background:#FAFAFA; color:#18181B; font-family:'Inter','Noto Sans Devanagari',sans-serif; }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; display:flex; flex-direction:column; justify-content:space-between; }}
      .h-font {{ font-family:'Montserrat','Noto Sans Devanagari',sans-serif; }}
      .body-txt {{ font-size:{int(27*scale)}px; font-weight:400; line-height:1.44; color:#27272A; text-align:left; }}
      .sec-title {{ font-family:'Montserrat','Noto Sans Devanagari',sans-serif; font-size:{int(23*scale)}px; font-weight:800; letter-spacing:0.06em; text-transform:uppercase; color:#111111; margin-bottom:10px; }}
      .pfoot {{ display:flex; justify-content:space-between; align-items:center; font-family:'Montserrat','Noto Sans Devanagari',sans-serif; font-size:{int(20*scale)}px; font-weight:700; letter-spacing:0.08em; color:#52525B; border-top:1px solid #E4E4E7; padding-top:12px; }}
    """


def _build_style1_p1(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 1 Slide 1 (1.jpeg): Top-right hero photo, eyebrow+hairline+wide display title, inset photo + 2-col body."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)

    eyebrow = _esc(ctx["kicker"].split("•")[0].strip())
    big_title = _esc(" ".join((ctx["h_top"] or "STORIES").split()[:3]))
    inset_cap = _esc(ctx["h_hi"] or ctx["sub"])
    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] or img1

    css = _s1_base_css(top_p, bot_p, side_p, s) + f"""
      .top-band {{ display:grid; grid-template-columns:0.75fr 1.25fr; gap:26px; align-items:end; margin-bottom:14px; }}
      .eye {{ font-size:{int(26*s)}px; font-weight:800; letter-spacing:0.08em; text-transform:uppercase; color:#111111; padding-bottom:14px; border-bottom:2px solid #D4D4D8; }}
      .hero {{ width:100%; height:{int(410*s)}px; object-fit:cover; background:#E4E4E7; }}
      .disp {{ font-size:{int((68 if is_hi else 78)*s)}px; font-weight:300; letter-spacing:{"0.02em" if is_hi else "0.10em"}; text-transform:uppercase; line-height:1.06; color:#111111; margin:10px 0 26px; }}
      .cols {{ display:grid; grid-template-columns:0.86fr 1.07fr 1.07fr; gap:24px; align-items:start; flex:1; }}
      .inset {{ width:100%; height:{int(225*s)}px; object-fit:cover; margin-bottom:16px; background:#E4E4E7; }}
      .icap {{ font-size:{int(22*s)}px; font-weight:800; line-height:1.3; text-transform:uppercase; color:#111111; }}
    """
    h_img = f'<img class="hero" src="{img1}" alt="" />' if img1 else '<div class="hero"></div>'
    i_img = f'<img class="inset" src="{img2}" alt="" />' if img2 else '<div class="inset"></div>'
    body = f"""
      <div class="safe">
        <div>
          <div class="top-band"><div class="eye h-font">{eyebrow}</div><div>{h_img}</div></div>
          <div class="disp h-font">{big_title}</div>
          <div class="cols">
            <div>{i_img}<div class="icap h-font">{inset_cap}</div></div>
            <div class="body-txt">{_esc(beats[0])}</div>
            <div class="body-txt">{_esc(beats[1])}</div>
          </div>
        </div>
        <div class="pfoot"><span>P/01 • {_esc(ctx["brand_name"])}</span><span>{"स्वाइप करें →" if is_hi else "SWIPE →"}</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


def _build_style1_p2(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 1 Slide 2 (2.jpeg): Top-left banner + 2 polaroid thumbs, giant 02 right, 2 sections + stat line."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)

    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] or img1
    sub_lbl = _esc(ctx["kicker"])
    score = int(ctx.get("score") or 95)

    css = _s1_base_css(top_p, bot_p, side_p, s) + f"""
      .top {{ display:grid; grid-template-columns:1.38fr 0.62fr; gap:26px; align-items:start; }}
      .ban-wrap {{ position:relative; height:{int(410*s)}px; margin-bottom:26px; }}
      .ban {{ width:100%; height:100%; object-fit:cover; background:#E4E4E7; }}
      .thumbs {{ position:absolute; right:16px; bottom:-24px; display:flex; gap:10px; background:#FFFFFF; padding:10px; box-shadow:0 14px 32px rgba(0,0,0,0.14); }}
      .thumbs img {{ width:155px; height:112px; object-fit:cover; }}
      .num-col {{ text-align:right; padding-top:10px; }}
      .gnum {{ font-size:{int(116*s)}px; font-weight:300; line-height:0.85; color:#18181B; }}
      .nsub {{ font-size:{int(20*s)}px; font-weight:700; letter-spacing:0.12em; color:#52525B; text-transform:uppercase; margin-top:10px; }}
      .mid {{ display:grid; grid-template-columns:0.34fr 1.66fr; gap:26px; align-items:stretch; margin:16px 0; }}
      .vbar {{ background:#F1F5F9; display:grid; place-items:center; padding:14px; }}
      .vtxt {{ writing-mode:vertical-rl; transform:rotate(180deg); font-size:18px; font-weight:600; letter-spacing:0.14em; color:#64748B; text-transform:uppercase; }}
      .blocks {{ display:flex; flex-direction:column; gap:24px; }}
      .stat-strip {{ border-top:1.5px solid #D4D4D8; border-bottom:1.5px solid #D4D4D8; padding:16px 0; display:flex; justify-content:space-between; align-items:center; }}
      .sbig {{ font-size:{int(76*s)}px; font-weight:300; line-height:0.95; color:#111111; }}
      .slbl {{ font-size:{int(21*s)}px; font-weight:800; letter-spacing:0.08em; color:#52525B; text-transform:uppercase; }}
    """
    b_el = f'<img class="ban" src="{img1}" alt="" />' if img1 else '<div class="ban"></div>'
    t_el = (f'<img src="{img1}" alt="" /><img src="{img2}" alt="" />' if img1 else "")
    body = f"""
      <div class="safe">
        <div class="top">
          <div class="ban-wrap">{b_el}<div class="thumbs">{t_el}</div></div>
          <div class="num-col"><div class="gnum h-font">02</div><div class="nsub h-font">{sub_lbl}</div></div>
        </div>
        <div class="mid">
          <div class="vbar"><div class="vtxt h-font">{_esc(ctx["brand_handle"])} • BRIEF</div></div>
          <div class="blocks">
            <div><div class="sec-title">{"मुख्य घटनाक्रम" if is_hi else "THE STORY BEGINS"}</div><div class="body-txt">{_esc(beats[1])}</div></div>
            <div><div class="sec-title">{"ज़रूरी संदर्भ" if is_hi else "KEY CONTEXT"}</div><div class="body-txt">{_esc(beats[2])}</div></div>
          </div>
        </div>
        <div class="stat-strip">
          <div><div class="sbig h-font">{score}/100</div><div class="slbl h-font">{"इम्पैक्ट स्कोर" if is_hi else "STORY IMPACT SCORE"}</div></div>
          <div class="slbl h-font">{_esc(ctx["quote_author"])}</div>
        </div>
        <div class="pfoot"><span>P/02 • {_esc(ctx["brand_name"])}</span><span>›</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


def _build_style1_p3(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 1 Slide 3 (3.jpeg): Left stacked title + circular portrait over tinted card; right half full-height photo."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)

    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] or img1
    t_words = (ctx["h_hi"] or ctx["kicker"]).split()
    t_line1 = _esc(" ".join(t_words[:2]))
    t_line2 = _esc(" ".join(t_words[2:4]) or ("बड़ी रिपोर्ट" if is_hi else "Special Brief"))

    css = _s1_base_css(top_p, bot_p, side_p, s) + f"""
      .split {{ display:grid; grid-template-columns:1.02fr 0.98fr; gap:28px; flex:1; align-items:stretch; margin-bottom:16px; }}
      .lcol {{ display:flex; flex-direction:column; justify-content:space-between; }}
      .stitle {{ font-size:{int((58 if is_hi else 66)*s)}px; font-weight:600; line-height:1.08; color:#111111; margin-bottom:12px; }}
      .hr {{ width:120px; height:2px; background:#D4D4D8; margin-bottom:10px; }}
      .ssub {{ font-size:{int(21*s)}px; font-weight:800; letter-spacing:0.08em; text-transform:uppercase; color:#52525B; }}
      .card-wrap {{ position:relative; margin-top:70px; }}
      .circ-ring {{ position:absolute; top:-78px; left:50%; transform:translateX(-50%); width:156px; height:156px; border-radius:50%; padding:8px; background:#FAFAFA; border:2.5px solid #18181B; z-index:2; }}
      .circ-ring img {{ width:100%; height:100%; border-radius:50%; object-fit:cover; }}
      .box-card {{ background:#F1F5F9; padding:96px 28px 34px; }}
      .rphoto {{ width:100%; height:100%; min-height:{int(920*s)}px; object-fit:cover; background:#E4E4E7; }}
    """
    c_img = f'<img src="{img2}" alt="" />' if img2 else ""
    r_img = f'<img class="rphoto" src="{img1}" alt="" />' if img1 else '<div class="rphoto"></div>'
    body = f"""
      <div class="safe">
        <div class="split">
          <div class="lcol">
            <div>
              <div class="stitle h-font">{t_line1}<br/>{t_line2}</div>
              <div class="hr"></div>
              <div class="ssub h-font">{_esc(ctx["kicker"])}</div>
            </div>
            <div class="card-wrap">
              <div class="circ-ring">{c_img}</div>
              <div class="box-card">
                <div class="sec-title">{"विस्तृत विश्लेषण" if is_hi else "CLOSER LOOK"}</div>
                <div class="body-txt" style="margin-bottom:18px;">{_esc(beats[2])}</div>
                <div class="body-txt">{_esc(beats[3])}</div>
              </div>
            </div>
          </div>
          <div>{r_img}</div>
        </div>
        <div class="pfoot"><span>P/03 • {_esc(ctx["brand_name"])}</span><span>›</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


def _build_style1_p4(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 1 Slide 4 (4.jpeg): Left half full-height photo; right half giant 04, body copy & bottom inset photo."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)

    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] or img1

    css = _s1_base_css(top_p, bot_p, side_p, s) + f"""
      .split {{ display:grid; grid-template-columns:0.96fr 1.04fr; gap:30px; flex:1; align-items:stretch; margin-bottom:16px; }}
      .lphoto {{ width:100%; height:100%; min-height:{int(920*s)}px; object-fit:cover; background:#E4E4E7; }}
      .rcol {{ display:flex; flex-direction:column; justify-content:space-between; }}
      .num-top {{ text-align:right; border-bottom:1.5px solid #D4D4D8; padding-bottom:14px; }}
      .gnum {{ font-size:{int(116*s)}px; font-weight:300; line-height:0.85; color:#A1A1AA; }}
      .nsub {{ font-size:{int(21*s)}px; font-weight:800; letter-spacing:0.10em; text-transform:uppercase; color:#27272A; margin-top:8px; }}
      .bphoto {{ width:100%; height:{int(330*s)}px; object-fit:cover; background:#E4E4E7; }}
    """
    l_img = f'<img class="lphoto" src="{img1}" alt="" />' if img1 else '<div class="lphoto"></div>'
    b_img = f'<img class="bphoto" src="{img2}" alt="" />' if img2 else '<div class="bphoto"></div>'
    body = f"""
      <div class="safe">
        <div class="split">
          <div>{l_img}</div>
          <div class="rcol">
            <div class="num-top"><div class="gnum h-font">04</div><div class="nsub h-font">{"प्रमुख पहलू" if is_hi else "BEYOND THE HEADLINES"}</div></div>
            <div>
              <div class="sec-title">{_esc(ctx["second_headline"])}</div>
              <div class="body-txt" style="margin-bottom:16px;">{_esc(beats[3])}</div>
              <div class="body-txt">{_esc(beats[4])}</div>
            </div>
            <div>{b_img}</div>
          </div>
        </div>
        <div class="pfoot"><span>P/04 • {_esc(ctx["brand_name"])}</span><span>›</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


def _build_style1_p5(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 1 Slide 5 (5.jpeg): Top-right hero photo, 1-2-3 numbered columns, bottom circular inset + summary bar."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)

    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] or img1
    pts = [beats[0], beats[1], beats[2]]

    css = _s1_base_css(top_p, bot_p, side_p, s) + f"""
      .top-r {{ display:grid; grid-template-columns:0.65fr 1.35fr; gap:24px; align-items:end; margin-bottom:26px; }}
      .tlabel {{ font-size:{int(30*s)}px; font-weight:800; line-height:1.15; text-transform:uppercase; color:#111111; }}
      .rimg {{ width:100%; height:{int(380*s)}px; object-fit:cover; background:#E4E4E7; }}
      .cols3 {{ display:grid; grid-template-columns:repeat(3,1fr); gap:22px; margin-bottom:24px; }}
      .n123 {{ font-size:{int(76*s)}px; font-weight:300; line-height:0.95; color:#A1A1AA; margin-bottom:10px; }}
      .n2-hi {{ color:#111111; font-weight:600; }}
      .bot-row {{ display:grid; grid-template-columns:auto 1fr; gap:24px; align-items:center; border-top:1.5px solid #D4D4D8; padding-top:22px; }}
      .bcirc {{ width:126px; height:126px; border-radius:50%; object-fit:cover; background:#E4E4E7; }}
    """
    r_el = f'<img class="rimg" src="{img1}" alt="" />' if img1 else '<div class="rimg"></div>'
    c_el = f'<img class="bcirc" src="{img2}" alt="" />' if img2 else '<div class="bcirc"></div>'
    cols_html = "".join(
        f'<div><div class="n123 h-font {"n2-hi" if i == 2 else ""}">{i}</div>'
        f'<div class="sec-title">{"बिंदु" if is_hi else "POINT"} 0{i}</div>'
        f'<div class="body-txt">{_esc(p)}</div></div>'
        for i, p in enumerate(pts, start=1)
    )
    body = f"""
      <div class="safe">
        <div>
          <div class="top-r"><div class="tlabel h-font">{"3 बड़ी बातें" if is_hi else "3 KEY TAKEAWAYS"}</div><div>{r_el}</div></div>
          <div class="cols3">{cols_html}</div>
        </div>
        <div class="bot-row">
          {c_el}
          <div>
            <div class="sec-title">{"सारांश" if is_hi else "AT A GLANCE"}</div>
            <div class="body-txt">{_esc(beats[4])}</div>
          </div>
        </div>
        <div class="pfoot"><span>P/05 • {_esc(ctx["brand_name"])}</span><span>›</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


def _build_style1_p6(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 1 Slide 6 (6.jpeg): Left tall photo + giant 06 label; right inset photo + final copy + pull-quote CTA."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)

    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] or img1

    css = _s1_base_css(top_p, bot_p, side_p, s) + f"""
      .split {{ display:grid; grid-template-columns:0.94fr 1.06fr; gap:30px; flex:1; align-items:stretch; margin-bottom:16px; }}
      .lcol {{ display:flex; flex-direction:column; justify-content:space-between; }}
      .tphoto {{ width:100%; height:{int(790*s)}px; object-fit:cover; background:#E4E4E7; }}
      .g06 {{ font-size:{int(92*s)}px; font-weight:300; line-height:0.95; color:#111111; margin-top:14px; }}
      .glbl {{ font-size:{int(21*s)}px; font-weight:800; letter-spacing:0.06em; text-transform:uppercase; color:#27272A; margin-top:6px; }}
      .rcol {{ display:flex; flex-direction:column; justify-content:space-between; }}
      .rtop {{ width:100%; height:{int(360*s)}px; object-fit:cover; background:#E4E4E7; }}
      .qbox {{ border-top:1.5px solid #D4D4D8; padding-top:20px; display:flex; gap:16px; align-items:flex-start; }}
      .qmark {{ font-size:74px; line-height:0.75; font-weight:800; color:#A1A1AA; }}
      .qtxt {{ font-size:{int((30 if is_hi else 31)*s)}px; font-weight:800; line-height:1.32; color:#111111; text-transform:{"none" if is_hi else "uppercase"}; }}
    """
    t_el = f'<img class="tphoto" src="{img1}" alt="" />' if img1 else '<div class="tphoto"></div>'
    r_el = f'<img class="rtop" src="{img2}" alt="" />' if img2 else '<div class="rtop"></div>'
    body = f"""
      <div class="safe">
        <div class="split">
          <div class="lcol">
            {t_el}
            <div><div class="g06 h-font">06</div><div class="glbl h-font">{_esc(ctx["brand_handle"])} • {"निष्कर्ष" if is_hi else "FINAL TAKEAWAY"}</div></div>
          </div>
          <div class="rcol">
            {r_el}
            <div class="body-txt">{_esc(beats[5])}</div>
            <div class="qbox"><div class="qmark h-font">“</div><div class="qtxt h-font">{_esc(ctx["cta"])}</div></div>
          </div>
        </div>
        <div class="pfoot"><span>P/06 • {_esc(ctx["brand_name"])}</span><span>{"फ़ॉलो करें @" if is_hi else "SAVE & SHARE"}</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


# ==============================================================================
# STYLE 2: Yellow-Framed B&W Editorial Magazine (1.jpeg -> 6.jpeg exact order)
# Rules: Oswald + Inter (+ Noto Sans Devanagari), #F7F7F6 paper, #E6CE19 frames
# ==============================================================================

def _s2_base_css(top_p: int, bot_p: int, side_p: int, scale: float) -> str:
    return f"""
      body {{ background:#F7F7F6; color:#111111; font-family:'Inter','Noto Sans Devanagari',sans-serif; }}
      .safe {{ position:absolute; top:{top_p}px; bottom:{bot_p}px; left:{side_p}px; right:{side_p}px; display:flex; flex-direction:column; justify-content:space-between; }}
      .bw {{ filter:grayscale(100%) contrast(1.12); }}
      .uhead {{ font-family:'Oswald','Noto Sans Devanagari',sans-serif; font-weight:700; text-transform:uppercase; color:#111111; display:flex; flex-direction:column; align-items:flex-start; gap:6px; }}
      .uhead span {{ border-bottom:4px solid #111111; padding-bottom:2px; line-height:1.08; width:fit-content; max-width:100%; }}
      .deck {{ font-size:{int(27*scale)}px; font-weight:700; line-height:1.36; color:#18181B; text-align:left; }}
      .body-txt {{ font-size:{int(27*scale)}px; font-weight:400; line-height:1.44; color:#27272A; text-align:left; }}
      .yframe {{ border:14px solid #E6CE19; background:#E6CE19; }}
      .yquote {{ border:5px solid #E6CE19; background:#FFFFFF; padding:26px 28px; font-size:{int(29*scale)}px; font-weight:700; line-height:1.36; color:#111111; text-align:left; }}
      .s2foot {{ display:flex; justify-content:space-between; align-items:center; font-size:{int(20*scale)}px; font-weight:700; color:#52525B; padding-top:10px; }}
      .ypage {{ display:inline-grid; place-items:center; width:40px; height:40px; background:#E6CE19; color:#111111; font-family:'Oswald',sans-serif; font-size:22px; font-weight:700; }}
    """


def _build_style2_p1(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 2 Slide 1 (1.jpeg): Top-right underlined condensed header, mid-left small B&W portrait + copy, 2 B&W photos bottom."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)

    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] or img1
    spans = _underlined_headline_spans(ctx["h_top"] or ctx["kicker"], line_words=3, max_lines=3)

    css = _s2_base_css(top_p, bot_p, side_p, s) + f"""
      .head-right {{ padding-left:24%; margin-bottom:20px; }}
      .uhead {{ font-size:{int((56 if is_hi else 64)*s)}px; }}
      .mid-row {{ display:grid; grid-template-columns:0.75fr 1.25fr; gap:24px; align-items:start; margin:16px 0 22px; }}
      .sm-img {{ width:100%; height:{int(220*s)}px; object-fit:cover; background:#D4D4D8; }}
      .bot-photos {{ display:grid; grid-template-columns:1.35fr 0.65fr; gap:18px; }}
      .bp {{ width:100%; height:{int(390*s)}px; object-fit:cover; background:#D4D4D8; }}
    """
    sm_el = f'<img class="sm-img bw" src="{img2}" alt="" />' if img2 else '<div class="sm-img"></div>'
    p1_el = f'<img class="bp bw" src="{img1}" alt="" />' if img1 else '<div class="bp"></div>'
    p2_el = f'<img class="bp bw" src="{img2}" alt="" />' if img2 else '<div class="bp"></div>'
    body = f"""
      <div class="safe">
        <div>
          <div class="head-right">
            <div class="uhead">{spans}</div>
            <div class="deck" style="margin-top:16px;">{_esc(beats[0])}</div>
          </div>
          <div class="mid-row"><div>{sm_el}</div><div class="body-txt">{_esc(beats[1])}</div></div>
          <div class="bot-photos">{p1_el}{p2_el}</div>
        </div>
        <div class="s2foot"><span class="ypage">01</span><span>{_esc(ctx["brand_name"])} • {_esc(ctx["brand_handle"])}</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


def _build_style2_p2(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 2 Slide 2 (2.jpeg): Left copy + bottom-left yellow-framed B&W portrait; right yellow-bordered quote box + copy."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)
    img1 = ctx["hero_photo"]

    css = _s2_base_css(top_p, bot_p, side_p, s) + f"""
      .cols2 {{ display:grid; grid-template-columns:0.95fr 1.05fr; gap:28px; flex:1; align-items:stretch; }}
      .col {{ display:flex; flex-direction:column; justify-content:space-between; gap:22px; }}
      .yf-img {{ width:100%; height:{int(610*s)}px; object-fit:cover; display:block; }}
    """
    p_el = f'<div class="yframe"><img class="yf-img bw" src="{img1}" alt="" /></div>' if img1 else ""
    body = f"""
      <div class="safe">
        <div class="cols2">
          <div class="col"><div class="body-txt">{_esc(beats[1])}</div>{p_el}</div>
          <div class="col"><div class="yquote">“{_esc(beats[2])}”</div><div class="body-txt" style="flex:1;">{_esc(beats[3])}</div></div>
        </div>
        <div class="s2foot"><span>{_esc(ctx["brand_name"])}</span><span class="ypage">02</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


def _build_style2_p3(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 2 Slide 3 (3.jpeg): Top yellow-accented underlined header, body + bottom-left B&W photo, yellow-framed right strip."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)
    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] or img1
    spans = _underlined_headline_spans(ctx["h_hi"] or ctx["h_top"], line_words=3, max_lines=3)

    css = _s2_base_css(top_p, bot_p, side_p, s) + f"""
      .split {{ display:grid; grid-template-columns:1.42fr 0.58fr; gap:24px; flex:1; align-items:stretch; }}
      .lcol {{ display:flex; flex-direction:column; justify-content:space-between; }}
      .y-uhead span {{ background:#E6CE19; padding:2px 10px; border-bottom:4px solid #111111; }}
      .uhead {{ font-size:{int((52 if is_hi else 58)*s)}px; }}
      .bot-l {{ display:grid; grid-template-columns:1fr 1fr; gap:20px; align-items:end; margin-top:16px; }}
      .bimg {{ width:100%; height:{int(360*s)}px; object-fit:cover; background:#D4D4D8; }}
      .rstrip {{ border:12px solid #E6CE19; border-right:none; margin-right:-{side_p}px; overflow:hidden; }}
      .rstrip img {{ width:100%; height:100%; object-fit:cover; display:block; }}
    """
    b_el = f'<img class="bimg bw" src="{img2}" alt="" />' if img2 else '<div class="bimg"></div>'
    r_el = f'<div class="rstrip"><img class="bw" src="{img1}" alt="" /></div>' if img1 else ""
    body = f"""
      <div class="safe">
        <div class="split">
          <div class="lcol">
            <div class="uhead y-uhead">{spans}</div>
            <div class="deck" style="margin:14px 0;">{_esc(beats[2])}</div>
            <div class="bot-l">{b_el}<div class="body-txt">{_esc(beats[3])}</div></div>
          </div>
          {r_el}
        </div>
        <div class="s2foot"><span class="ypage">03</span><span>{_esc(ctx["brand_name"])}</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


def _build_style2_p4(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 2 Slide 4 (4.jpeg): Large yellow-framed B&W close-up left, right column text, overlapping yellow-bordered quote box."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)
    img1 = ctx["hero_photo"]

    css = _s2_base_css(top_p, bot_p, side_p, s) + f"""
      .stage {{ position:relative; flex:1; margin-bottom:16px; }}
      .left-frame {{ position:absolute; left:0; top:0; width:62%; height:76%; border:14px solid #E6CE19; border-left:none; margin-left:-{side_p}px; overflow:hidden; z-index:1; }}
      .left-frame img {{ width:100%; height:100%; object-fit:cover; display:block; }}
      .right-col {{ position:absolute; right:0; top:0; width:40%; z-index:2; }}
      .overlap-quote {{ position:absolute; right:0; bottom:18px; width:72%; z-index:3; box-shadow:0 18px 46px rgba(0,0,0,0.12); }}
    """
    l_el = f'<div class="left-frame"><img class="bw" src="{img1}" alt="" /></div>' if img1 else ""
    body = f"""
      <div class="safe">
        <div class="stage">
          {l_el}
          <div class="right-col"><div class="body-txt">{_esc(beats[3])}</div></div>
          <div class="yquote overlap-quote">“{_esc(beats[4])}”</div>
        </div>
        <div class="s2foot"><span>{_esc(ctx["brand_name"])}</span><span class="ypage">04</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


def _build_style2_p5(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 2 Slide 5 (5.jpeg): Yellow-framed B&W photo + translucent yellow vertical text strip + bottom-right yellow quote card."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)
    img2 = ctx["second_photo"] or ctx["hero_photo"]

    css = _s2_base_css(top_p, bot_p, side_p, s) + f"""
      .stage {{ position:relative; flex:1; margin-bottom:16px; }}
      .main-yframe {{ width:78%; height:66%; border:14px solid #E6CE19; overflow:hidden; position:relative; }}
      .main-yframe img {{ width:100%; height:100%; object-fit:cover; display:block; }}
      .y-tint-band {{ position:absolute; right:0; top:22%; width:44%; background:rgba(230,206,25,0.92); padding:28px; color:#111111; z-index:2; }}
      .bot-quote {{ position:absolute; right:0; bottom:12px; width:64%; z-index:3; box-shadow:0 18px 46px rgba(0,0,0,0.10); }}
    """
    m_el = f'<div class="main-yframe"><img class="bw" src="{img2}" alt="" /></div>' if img2 else ""
    body = f"""
      <div class="safe">
        <div class="stage">
          {m_el}
          <div class="y-tint-band"><div class="body-txt" style="color:#111111;font-weight:700;">{_esc(beats[4])}</div></div>
          <div class="yquote bot-quote">{_esc(beats[5])}</div>
        </div>
        <div class="s2foot"><span class="ypage">05</span><span>{_esc(ctx["brand_name"])}</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


def _build_style2_p6(ctx: dict[str, Any], fonts_link: str) -> str:
    """Style 2 Slide 6 (6.jpeg): Left stacked B&W photos; right yellow header band behind underlined closing headline + CTA."""
    w, h = ctx["width"], ctx["height"]
    top_p, bot_p, side_p = ctx["safe"]
    is_hi = ctx["is_hi"]
    s = 1.0 if h >= 1700 else 0.78
    beats = _story_beats(ctx)
    img1 = ctx["hero_photo"]
    img2 = ctx["second_photo"] or img1
    spans = _underlined_headline_spans(ctx["cta"] or ctx["h_hi"], line_words=3, max_lines=4)

    css = _s2_base_css(top_p, bot_p, side_p, s) + f"""
      .cols2 {{ display:grid; grid-template-columns:0.86fr 1.14fr; gap:26px; flex:1; align-items:stretch; }}
      .limgs {{ display:flex; flex-direction:column; gap:22px; }}
      .sm-top {{ width:100%; height:{int(250*s)}px; object-fit:cover; background:#D4D4D8; }}
      .tall-bot {{ width:100%; flex:1; min-height:{int(560*s)}px; object-fit:cover; background:#D4D4D8; }}
      .rpanel {{ background:#E6CE19; padding:28px 26px 26px 0; display:flex; flex-direction:column; justify-content:space-between; margin-right:-{side_p}px; padding-right:{side_p}px; }}
      .uhead {{ font-size:{int((44 if is_hi else 48)*s)}px; padding-left:20px; }}
      .white-card {{ background:#FFFFFF; padding:30px; margin-left:-18px; box-shadow:0 14px 36px rgba(0,0,0,0.08); flex:1; margin-top:22px; display:flex; flex-direction:column; justify-content:space-between; }}
    """
    t_el = f'<img class="sm-top bw" src="{img2}" alt="" />' if img2 else '<div class="sm-top"></div>'
    b_el = f'<img class="tall-bot bw" src="{img1}" alt="" />' if img1 else '<div class="tall-bot"></div>'
    body = f"""
      <div class="safe">
        <div class="cols2">
          <div class="limgs">{t_el}{b_el}</div>
          <div class="rpanel">
            <div class="uhead">{spans}</div>
            <div class="white-card">
              <div>
                <div class="body-txt" style="margin-bottom:18px;font-weight:600;color:#111111;">{_esc(beats[0])}</div>
                <div class="body-txt">{_esc(beats[4] if beats[4] != beats[0] else beats[5])}</div>
              </div>
              <div class="deck" style="border-top:2px solid #E6CE19;padding-top:14px;">{_esc(ctx["brand_handle"])} • {"रोज़ाना न्यूज़ के लिए फ़ॉलो करें" if is_hi else "Follow for daily magazine editions"}</div>
            </div>
          </div>
        </div>
        <div class="s2foot"><span>{_esc(ctx["brand_name"])}</span><span class="ypage">06</span></div>
      </div>
    """
    return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)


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
