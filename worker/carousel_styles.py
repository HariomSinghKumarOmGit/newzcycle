"""Ordered 6-slide Viral Carousel builders (Style 1 & Style 2).

Aligned with the @thedearcrush-inspired 3:4 grid-safe (1080x1440 centered on 9:16 #000000)
high-CTR visual system + interactive Slide 6 A/B Vote Poll & Save/Share CTA.

  - Style 1 (style1_p1..p6): Canary Yellow (#F5E628) + Jet Black (#0A0A0A) + Crimson (#C8102E)
  - Style 2 (style2_p1..p6): Dark Obsidian (#0A0A0C) + Crimson (#C8102E) + Canary Yellow (#F5E628)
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


def _story_beats(ctx: dict[str, Any]) -> list[str]:
    """Build 6 non-repeating crisp points across slides 1..6."""
    bullets = [str(b).strip() for b in (ctx.get("bullets") or []) if str(b).strip()]
    candidates = [
        ctx.get("bottom_bar_text", ""),
        ctx.get("sub", ""),
        *bullets,
        ctx.get("body_summary", ""),
        ctx.get("second_body_1", ""),
        ctx.get("second_body_2", ""),
        ctx.get("quote_text", ""),
    ]
    unique: list[str] = []
    seen: set[str] = set()
    for c in candidates:
        s = str(c or "").strip()
        key = s[:36].rstrip(". ").lower()
        if s and key and key not in seen:
            seen.add(key)
            unique.append(s)
    while len(unique) < 6:
        fallback = str(ctx.get("card_headline") or ctx.get("h_top") or "").strip()
        unique.append(unique[len(unique) % max(1, len(unique))] if unique else fallback)
    return unique


def _dots(active: int, total: int = 6, accent: str = "#F5E628") -> str:
    items = []
    for i in range(1, total + 1):
        if i == active:
            items.append(f'<span style="width:28px;height:10px;border-radius:999px;background:{accent};display:inline-block;"></span>')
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
        padding:{int(14*fs)}px {int(40*fs)}px {int(18*fs)}px;
        border-top:2px solid rgba(255,255,255,0.14);
        font-family:'Montserrat','Noto Sans Devanagari',sans-serif;
        font-size:{int(18*fs)}px; font-weight:800; letter-spacing:0.08em;
        color:rgba(255,255,255,0.78);
      }}
      .swipe-pill {{
        background:{primary}; color:#0A0A0A;
        padding:{int(8*fs)}px {int(22*fs)}px; border-radius:999px;
        font-size:{int(21*fs)}px; font-weight:900; letter-spacing:0.06em;
      }}
      .top-strip {{
        position:relative; display:flex; justify-content:space-between; align-items:center;
        padding:{int(30*fs)}px {int(40*fs)}px {int(18*fs)}px;
        border-bottom:4px solid {primary}; background:#101012;
      }}
      .tag-badge {{
        display:inline-block; background:{secondary}; color:#FFFFFF;
        font-family:'Oswald','Noto Sans Devanagari',sans-serif;
        font-size:{int(22*fs)}px; font-weight:700; letter-spacing:0.08em; text-transform:uppercase;
        padding:{int(6*fs)}px {int(18*fs)}px; border-radius:999px;
      }}
      .snum {{
        font-family:'Oswald',sans-serif; font-size:{int(42*fs)}px; font-weight:700;
        color:{primary}; line-height:1;
      }}
      .pad-body {{
        flex:1; padding:{int(34*fs)}px {int(44*fs)}px; display:flex; flex-direction:column;
        justify-content:space-between; gap:{int(22*fs)}px; overflow:hidden;
      }}
      .sec-h {{
        font-size:{int((44 if is_hi else 48)*fs)}px; font-weight:900;
        line-height:{"1.24" if is_hi else "1.12"}; color:#FFFFFF; letter-spacing:{"0" if is_hi else "-0.02em"};
      }}
      .lead-p {{
        font-size:{int((32 if is_hi else 34)*fs)}px; font-weight:700;
        line-height:{"1.44" if is_hi else "1.34"}; color:#F1F5F9;
      }}
      .photo-box {{
        width:100%; border-radius:{int(22*fs)}px; overflow:hidden;
        border:3px solid rgba(255,255,255,0.18); background:#161618;
      }}
      .photo-box img {{ width:100%; height:100%; object-fit:cover; object-position:center 22%; }}
      .fact-card {{
        display:flex; align-items:flex-start; gap:{int(20*fs)}px;
        background:#141417; border:2px solid rgba(255,255,255,0.14);
        border-left:10px solid {primary}; border-radius:{int(20*fs)}px;
        padding:{int(26*fs)}px {int(28*fs)}px;
      }}
      .fact-num {{
        flex:0 0 {int(52*fs)}px; height:{int(52*fs)}px; border-radius:{int(14*fs)}px;
        background:{primary}; color:#0A0A0A;
        display:flex; align-items:center; justify-content:center;
        font-family:'Montserrat',sans-serif; font-size:{int(28*fs)}px; font-weight:900;
      }}
      .fact-txt {{
        font-size:{int((30 if is_hi else 31)*fs)}px; font-weight:700;
        line-height:{"1.40" if is_hi else "1.30"}; color:#FFFFFF;
      }}
      .poll-card {{
        flex:1; margin:{int(28*fs)}px {int(38*fs)}px; padding:{int(42*fs)}px {int(38*fs)}px;
        border-radius:{int(28*fs)}px; background:#111114; border:4px solid {primary};
        display:flex; flex-direction:column; justify-content:center; align-items:center;
        text-align:center; gap:{int(30*fs)}px;
      }}
      .poll-q {{
        font-size:{int((48 if is_hi else 52)*fs)}px; font-weight:900; line-height:1.18; color:{primary};
      }}
      .poll-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:{int(20*fs)}px; width:100%; }}
      .poll-btn {{
        padding:{int(36*fs)}px {int(18*fs)}px; border-radius:{int(22*fs)}px;
        display:flex; flex-direction:column; align-items:center; justify-content:center; gap:{int(14*fs)}px;
        font-weight:900;
      }}
      .poll-btn .key {{
        width:{int(58*fs)}px; height:{int(58*fs)}px; border-radius:50%;
        display:flex; align-items:center; justify-content:center;
        font-family:'Montserrat',sans-serif; font-size:{int(30*fs)}px; font-weight:900;
      }}
      .poll-btn .lbl {{ font-size:{int(32*fs)}px; line-height:1.18; }}
      .btn-a {{ background:{primary}; color:#0A0A0A; }}
      .btn-a .key {{ background:#0A0A0A; color:{primary}; }}
      .btn-b {{ background:{secondary}; color:#FFFFFF; }}
      .btn-b .key {{ background:#FFFFFF; color:{secondary}; }}
      .comment-pill {{
        background:#FFFFFF; color:#0A0A0A; font-size:{int(28*fs)}px; font-weight:900;
        padding:{int(16*fs)}px {int(34*fs)}px; border-radius:999px;
      }}
      .engage-strip {{
        font-size:{int(24*fs)}px; font-weight:800; color:rgba(255,255,255,0.88);
        padding-top:{int(16*fs)}px; border-top:1px solid rgba(255,255,255,0.18); width:100%;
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
    beats = _story_beats(ctx)

    headline = str(ctx.get("card_headline") or f"{ctx['h_top']} {ctx['h_hi']}".strip())
    emoji = str(ctx.get("card_emoji") or "").strip()
    hl_words = ctx.get("highlight_words") or []
    head_cls = "rh" if cover_yellow else "yh"
    head_html = _highlight_inline(headline, hl_words, head_cls) + (f" {html.escape(emoji)}" if emoji and emoji not in headline else "")
    hlen = len(headline)
    head_sz = int((42 if hlen > 92 else (49 if hlen > 62 else 56)) * fs)

    bot_txt = str(ctx.get("bottom_bar_text") or beats[0])
    bot_hl = str(ctx.get("bottom_highlight") or "")
    kicker = _esc(str(ctx.get("kicker") or ("वायरल अपडेट" if is_hi else "VIRAL BRIEF")).replace("•", "·"))
    img1 = ctx.get("hero_photo") or ""
    img2 = ctx.get("second_photo") or img1
    handle = _esc(ctx.get("brand_handle") or "@zennews.daily")
    brand_u = _esc((ctx.get("brand_name") or "ZENNEWS").strip().upper())

    css = _shared_css(card_top, card_h, w, fs, primary, secondary, bg, is_hi)
    swipe_lbl = "स्वाइप करें →" if is_hi else "SWIPE →"
    dots_html = _dots(slide_num, 6, accent=primary)

    # --- SLIDE 1: HIGH-CTR COVER ---
    if slide_num == 1:
        top_bg = primary if cover_yellow else "#0B0B0F"
        top_fg = "#0A0A0A" if cover_yellow else "#FFFFFF"
        border_bot = f"border-bottom:5px solid {primary};" if not cover_yellow else ""
        body = f"""
        <div class="card">
          <div style="position:relative;background:{top_bg};color:{top_fg};{border_bot}padding:{int(48*fs)}px {int(42*fs)}px {int(34*fs)}px;text-align:center;min-height:{int(255*fs)}px;display:flex;align-items:center;justify-content:center;">
            {_brand_pill(ctx["brand_name"], fs)}
            <div style="font-size:{head_sz}px;font-weight:900;line-height:{"1.26" if is_hi else "1.14"};letter-spacing:{"0" if is_hi else "-0.02em"};">{head_html}</div>
          </div>
          <div style="position:relative;flex:1;overflow:hidden;background:#111111;">
            {f'<img src="{img1}" style="width:100%;height:100%;object-fit:cover;object-position:center 20%;filter:contrast(1.06) saturate(1.06);" />' if img1 else ''}
            <div style="position:absolute;inset:0;background:linear-gradient(180deg, rgba(0,0,0,0.06) 0%, rgba(0,0,0,0) 60%, rgba(10,10,10,0.78) 100%);"></div>
            <div style="position:absolute;left:{int(28*fs)}px;bottom:{int(22*fs)}px;" class="tag-badge">{kicker}</div>
          </div>
          <div style="background:#0A0A0A;padding:{int(30*fs)}px {int(40*fs)}px {int(18*fs)}px;text-align:center;border-top:4px solid {primary};">
            <div style="font-size:{int(31*fs)}px;font-weight:800;line-height:1.30;color:#FFFFFF;">{_highlight_inline(bot_txt, bot_hl, "yh")}</div>
          </div>
          <div class="footer">{dots_html}<span class="swipe-pill">{swipe_lbl}</span></div>
        </div>"""
        return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)

    # --- SLIDE 2: WHAT HAPPENED (01) ---
    if slide_num == 2:
        lbl = "क्या हुआ?" if is_hi else "WHAT HAPPENED"
        body = f"""
        <div class="card">
          <div class="top-strip"><span class="tag-badge">{kicker}</span><span class="snum">02/06</span></div>
          <div class="pad-body">
            <div>
              <div style="font-size:{int(22*fs)}px;font-weight:900;letter-spacing:0.12em;color:{primary};margin-bottom:{int(10*fs)}px;">01 • {lbl}</div>
              <div class="sec-h">{_highlight_inline(ctx["h_top"] or headline, hl_words, "yh")}</div>
            </div>
            <div class="photo-box" style="height:{int(560*fs)}px;">{f'<img src="{img1}" />' if img1 else ''}</div>
            <div class="lead-p">{_esc(beats[0])}</div>
          </div>
          <div class="footer">{dots_html}<span class="swipe-pill">{swipe_lbl}</span></div>
        </div>"""
        return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)

    # --- SLIDE 3: SPLIT DRAMA / THE TWIST ---
    if slide_num == 3:
        lbl = "असली ट्विस्ट" if is_hi else "THE TWIST"
        l_lbl = _esc(ctx.get("compare_left_label") or ("पहले" if is_hi else "BEFORE"))
        r_lbl = _esc(ctx.get("compare_right_label") or ("अब" if is_hi else "NOW"))
        l_stat = _esc(ctx.get("compare_left_stat") or "")
        r_stat = _esc(ctx.get("compare_right_stat") or "")
        body = f"""
        <div class="card">
          <div class="top-strip"><span class="tag-badge">{lbl}</span><span class="snum">03/06</span></div>
          <div class="pad-body">
            <div style="position:relative;display:grid;grid-template-columns:1fr 1fr;gap:8px;height:{int(590*fs)}px;border-radius:{int(22*fs)}px;overflow:hidden;border:3px solid {primary};">
              <div style="position:relative;overflow:hidden;">
                {f'<img src="{img1}" style="width:100%;height:100%;object-fit:cover;object-position:center 22%;" />' if img1 else ''}
                <div style="position:absolute;inset:0;background:linear-gradient(180deg,transparent 50%,rgba(0,0,0,0.85) 100%);"></div>
                <div style="position:absolute;bottom:20px;left:0;right:0;text-align:center;">
                  <span style="background:{secondary};padding:6px 18px;border-radius:999px;font-weight:900;font-size:21px;">{l_lbl}</span>
                  {f'<div style="color:{primary};font-size:32px;font-weight:900;margin-top:8px;">{l_stat}</div>' if l_stat else ''}
                </div>
              </div>
              <div style="position:relative;overflow:hidden;">
                {f'<img src="{img2}" style="width:100%;height:100%;object-fit:cover;object-position:center 22%;" />' if img2 else ''}
                <div style="position:absolute;inset:0;background:linear-gradient(180deg,transparent 50%,rgba(0,0,0,0.85) 100%);"></div>
                <div style="position:absolute;bottom:20px;left:0;right:0;text-align:center;">
                  <span style="background:{secondary};padding:6px 18px;border-radius:999px;font-weight:900;font-size:21px;">{r_lbl}</span>
                  {f'<div style="color:{primary};font-size:32px;font-weight:900;margin-top:8px;">{r_stat}</div>' if r_stat else ''}
                </div>
              </div>
              <div style="position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:64px;height:64px;border-radius:50%;background:{primary};color:#0A0A0A;border:4px solid #0A0A0A;display:flex;align-items:center;justify-content:center;font-family:'Oswald',sans-serif;font-size:26px;font-weight:700;">VS</div>
            </div>
            <div style="background:#141417;border-left:10px solid {secondary};border-radius:18px;padding:{int(28*fs)}px;">
              <div class="lead-p">{_esc(beats[1])}</div>
            </div>
            <div class="lead-p" style="color:rgba(255,255,255,0.85);font-size:{int(29*fs)}px;">{_esc(beats[2])}</div>
          </div>
          <div class="footer">{dots_html}<span class="swipe-pill">{swipe_lbl}</span></div>
        </div>"""
        return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)

    # --- SLIDE 4: 3 SAVE-WORTHY QUICK FACTS ---
    if slide_num == 4:
        lbl = "3 ज़रूरी बातें (सेव करो)" if is_hi else "3 KEY FACTS (SAVE THIS)"
        f1, f2, f3 = beats[1], beats[2], beats[3]
        body = f"""
        <div class="card">
          <div class="top-strip"><span class="tag-badge">🔖 {lbl}</span><span class="snum">04/06</span></div>
          <div class="pad-body" style="justify-content:center;gap:{int(28*fs)}px;">
            <div class="sec-h" style="color:{primary};">{'एक नज़र में पूरा सच' if is_hi else 'The Story In 10 Seconds'}</div>
            <div class="fact-card"><div class="fact-num">1</div><div class="fact-txt">{_esc(f1)}</div></div>
            <div class="fact-card"><div class="fact-num">2</div><div class="fact-txt">{_esc(f2)}</div></div>
            <div class="fact-card"><div class="fact-num">3</div><div class="fact-txt">{_esc(f3)}</div></div>
            <div style="text-align:center;font-size:{int(23*fs)}px;font-weight:800;color:rgba(255,255,255,0.72);">
              {'📌 बाद में पढ़ने के लिए सेव करो' if is_hi else '📌 Bookmark this so you don’t miss the update'}
            </div>
          </div>
          <div class="footer">{dots_html}<span class="swipe-pill">{swipe_lbl}</span></div>
        </div>"""
        return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)

    # --- SLIDE 5: BIG QUOTE / INTERNET REACTION ---
    if slide_num == 5:
        lbl = "सबसे बड़ा बयान" if is_hi else "VIRAL TAKE"
        qtxt = _esc(str(ctx.get("quote_text") or beats[4]))
        qauth = _esc(str(ctx.get("quote_author") or brand_u))
        body = f"""
        <div class="card">
          <div class="top-strip"><span class="tag-badge">{lbl}</span><span class="snum">05/06</span></div>
          <div style="position:relative;flex:1;display:flex;align-items:center;justify-content:center;padding:{int(40*fs)}px;overflow:hidden;">
            {f'<img src="{img2}" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:0.24;filter:contrast(1.1);" />' if img2 else ''}
            <div style="position:absolute;inset:0;background:radial-gradient(circle at 50% 45%, rgba(10,10,12,0.55) 0%, rgba(10,10,12,0.95) 85%);"></div>
            <div style="position:relative;z-index:2;width:100%;background:rgba(16,16,20,0.88);border:3px solid {primary};border-radius:28px;padding:{int(50*fs)}px {int(42*fs)}px;text-align:center;">
              <div style="font-family:'Playfair Display',serif;font-size:{int(130*fs)}px;line-height:0.55;color:{primary};margin-bottom:{int(18*fs)}px;">“</div>
              <div style="font-size:{int((38 if is_hi else 42)*fs)}px;font-weight:900;line-height:{"1.38" if is_hi else "1.26"};color:#FFFFFF;margin-bottom:{int(30*fs)}px;">{qtxt}</div>
              <div style="display:inline-block;background:{secondary};color:#FFFFFF;padding:8px 24px;border-radius:999px;font-weight:800;font-size:{int(22*fs)}px;letter-spacing:0.06em;">— {qauth}</div>
            </div>
          </div>
          <div class="footer">{dots_html}<span class="swipe-pill">{'वोट करो →' if is_hi else 'VOTE →'}</span></div>
        </div>"""
        return _wrap_doc(ctx["lang"], w, h, fonts_link, css, body)

    # --- SLIDE 6: INTERACTIVE A vs B POLL + SAVE / DM-SHARE / FOLLOW ---
    poll_q = _esc(str(ctx.get("poll_question") or ("आपकी राय क्या है?" if is_hi else "What's Your Take?")))
    poll_a = _esc(str(ctx.get("poll_option_a") or ("सहमत 👍" if is_hi else "AGREE 👍")))
    poll_b = _esc(str(ctx.get("poll_option_b") or ("असहमत ❌" if is_hi else "DISAGREE ❌")))
    comment_cta = _esc('💬 कमेंट में "A" या "B" लिखो 👇' if is_hi else '💬 Comment "A" or "B" Below 👇')
    engage_line = _esc("🔖 सेव करो  •  ↗️ दोस्त को भेजो  •  ➕ फ़ॉलो करो" if is_hi else "🔖 Save  •  ↗️ Send To Group Chat  •  ➕ Follow")
    body = f"""
    <div class="card">
      <div class="top-strip"><span class="tag-badge">{'आपका वोट' if is_hi else 'YOUR VOTE'}</span><span class="snum">06/06</span></div>
      <div class="poll-card">
        <div class="poll-q">{poll_q}</div>
        <div class="poll-grid">
          <div class="poll-btn btn-a"><span class="key">A</span><span class="lbl">{poll_a}</span></div>
          <div class="poll-btn btn-b"><span class="key">B</span><span class="lbl">{poll_b}</span></div>
        </div>
        <div class="comment-pill">{comment_cta}</div>
        <div class="engage-strip">{engage_line}</div>
        <div style="font-family:'Montserrat',sans-serif;font-size:{int(22*fs)}px;font-weight:900;letter-spacing:0.14em;color:{primary};">— {brand_u} —</div>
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
