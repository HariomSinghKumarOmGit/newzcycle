"""HTML/CSS + Playwright Premium News Post & Reel Card Renderer.

Generates:
  - 1080x1350 (4:5) Instagram Portrait Feed Post PNG
  - 1080x1920 (9:16) Instagram Reel Base Frame PNG

Features:
  - Soft multi-directional faded edges on both extracted news photos and generated characters
  - 4 cycled visual layout templates ('editorial_split', 'cinematic_fade', 'spotlight_card', 'breaking_cover')
  - Crisp Hindi (Noto Sans Devanagari / Kohinoor) and English (Oswald / Inter) typography
  - Auto-fit headline scaling so text never clips or overflows
"""

from __future__ import annotations

import html
import logging
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, sync_playwright

from ai_director import PILLAR_THEMES
from config import Settings

log = logging.getLogger("ignews.renderer")

TEMPLATES = (
    "editorial_split",
    "cinematic_fade",
    "spotlight_card",
    "breaking_cover",
)


def _esc(val: str | None) -> str:
    return html.escape(str(val or ""), quote=True)


def build_post_html(
    story: dict[str, Any],
    brief: dict[str, Any],
    news_photo_uri: str,
    character_uri: str,
    template_name: str,
    width: int,
    height: int,
    settings: Settings,
) -> str:
    language = str(story.get("language") or "en")
    pillar = str(brief.get("pillar") or "politics")
    theme = PILLAR_THEMES.get(pillar, PILLAR_THEMES["politics"])
    is_reel = height > 1500
    is_hi = language == "hi"

    accent = theme["accent"]
    highlight = theme["highlight"]
    glow = theme["glow"]
    bg1 = theme["bg1"]
    bg2 = theme["bg2"]

    kicker = _esc(brief.get("kicker"))
    h_top = _esc(brief.get("headline_top"))
    h_hi = _esc(brief.get("headline_highlight"))
    sub = _esc(brief.get("subheadline"))
    cta = _esc(brief.get("debate_cta"))
    source = _esc(story.get("primary_source") or "News Desk")
    age_label = _esc(story.get("age_label") or "Fresh")
    score = int(story.get("psychology_score") or 90)
    brand_name = _esc(settings.brand_name)
    brand_handle = _esc(settings.brand_handle)
    brand_mark = _esc(settings.brand_mark)

    # Choose primary photo vs character composition
    hero_photo = news_photo_uri or character_uri
    has_real_photo = bool(news_photo_uri)

    # Dynamic typography classes & sizing tuned for Hindi vs English and 4:5 vs 9:16
    headline_font = (
        "'Noto Sans Devanagari', 'Kohinoor Devanagari', 'Devanagari Sangam MN', sans-serif"
        if is_hi
        else "'Oswald', 'Anton', 'Inter', sans-serif"
    )
    body_font = (
        "'Noto Sans Devanagari', 'Hind', 'Inter', sans-serif"
        if is_hi
        else "'Inter', -apple-system, BlinkMacSystemFont, sans-serif"
    )
    base_h_size = (72 if is_hi else 84) if not is_reel else (78 if is_hi else 90)
    if template_name == "spotlight_card":
        base_h_size -= 6
    line_height = "1.24" if is_hi else "1.05"
    letter_spacing = "0.0em" if is_hi else "-0.015em"
    text_transform = "none" if is_hi else "uppercase"

    photo_block = f'<img class="news-photo" src="{hero_photo}" alt="" />' if hero_photo else ""
    char_block = (
        f'<img class="char-layer" src="{character_uri}" alt="" />'
        if (character_uri and (has_real_photo or template_name in ("editorial_split", "spotlight_card", "breaking_cover")))
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="{_esc(language)}">
<head>
<meta charset="UTF-8" />
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@500;600;700;800;900&family=JetBrains+Mono:wght@600;700&family=Noto+Sans+Devanagari:wght@600;700;800;900&family=Oswald:wght@600;700&display=swap" rel="stylesheet" />
<style>
  :root {{
    --w: {width}px;
    --h: {height}px;
    --accent: {accent};
    --highlight: {highlight};
    --glow: {glow};
    --bg1: {bg1};
    --bg2: {bg2};
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: var(--w);
    height: var(--h);
    overflow: hidden;
    background: var(--bg1);
    color: #F8FAFC;
    font-family: {body_font};
    -webkit-font-smoothing: antialiased;
  }}

  .canvas {{
    position: relative;
    width: var(--w);
    height: var(--h);
    overflow: hidden;
    background:
      radial-gradient(circle at 78% 22%, var(--glow), transparent 55%),
      linear-gradient(155deg, var(--bg1) 0%, var(--bg2) 55%, #050609 100%);
  }}

  /* Subtle Studio Grid + Grain */
  .studio-grid {{
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(rgba(255,255,255,0.032) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255,255,255,0.032) 1px, transparent 1px);
    background-size: 56px 56px;
    mask-image: radial-gradient(ellipse at 50% 45%, black 35%, transparent 90%);
    pointer-events: none;
  }}

  .left-rail {{
    position: absolute;
    left: 0;
    top: 0;
    bottom: 0;
    width: 14px;
    background: linear-gradient(180deg, var(--accent), var(--highlight), var(--accent));
    z-index: 30;
  }}

  /* Top Brand + Signal Header */
  .topbar {{
    position: absolute;
    top: {"86px" if is_reel else "48px"};
    left: 56px;
    right: 56px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    z-index: 25;
  }}
  .brand-pill {{
    display: inline-flex;
    align-items: center;
    gap: 12px;
    padding: 10px 18px 10px 12px;
    border-radius: 999px;
    background: rgba(9, 11, 16, 0.72);
    border: 1px solid rgba(255, 255, 255, 0.16);
    backdrop-filter: blur(14px);
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
  }}
  .brand-mark {{
    width: 38px;
    height: 38px;
    border-radius: 50%;
    background: linear-gradient(135deg, var(--accent), #881337);
    display: grid;
    place-items: center;
    font-weight: 900;
    font-size: 15px;
    letter-spacing: 0.04em;
    color: #fff;
    box-shadow: 0 0 18px var(--glow);
  }}
  .brand-meta {{
    display: flex;
    flex-direction: column;
    line-height: 1.15;
  }}
  .brand-name {{
    font-size: 15px;
    font-weight: 800;
    letter-spacing: 0.06em;
    color: #F8FAFC;
  }}
  .brand-handle {{
    font-family: 'JetBrains Mono', monospace;
    font-size: 12px;
    color: #94A3B8;
  }}

  .source-pill {{
    display: inline-flex;
    align-items: center;
    gap: 10px;
    padding: 10px 16px;
    border-radius: 999px;
    background: rgba(9, 11, 16, 0.74);
    border: 1px solid rgba(255, 255, 255, 0.14);
    backdrop-filter: blur(12px);
    font-family: 'JetBrains Mono', monospace;
    font-size: 13px;
    font-weight: 700;
    color: #E2E8F0;
  }}
  .pulse-dot {{
    width: 9px;
    height: 9px;
    border-radius: 50%;
    background: var(--accent);
    box-shadow: 0 0 12px var(--accent);
  }}

  /* ================================================================
     PHOTO + CHARACTER LAYERS WITH FADED EDGES
     ================================================================ */
  .media-stage {{
    position: absolute;
    inset: 0;
    z-index: 5;
    pointer-events: none;
  }}

  .news-photo {{
    position: absolute;
    object-fit: cover;
    object-position: center 22%;
    filter: contrast(1.07) saturate(1.12) brightness(0.95);
  }}

  .char-layer {{
    position: absolute;
    z-index: 15;
    object-fit: cover;
    object-position: center top;
    filter: drop-shadow(0 0 42px var(--glow)) contrast(1.08) brightness(1.04);
    pointer-events: none;
  }}

  /* Template 1: editorial_split */
  .tpl-editorial_split .news-photo {{
    top: {"130px" if is_reel else "70px"};
    right: -20px;
    width: 88%;
    height: {"52%" if is_reel else "58%"};
    -webkit-mask-image:
      linear-gradient(to left, rgba(0,0,0,0.95) 36%, rgba(0,0,0,0.45) 72%, transparent 100%),
      linear-gradient(to bottom, transparent 0%, rgba(0,0,0,0.95) 14%, rgba(0,0,0,0.95) 55%, transparent 100%);
    -webkit-mask-composite: source-in;
    mask-image:
      linear-gradient(to left, rgba(0,0,0,0.95) 36%, rgba(0,0,0,0.45) 72%, transparent 100%),
      linear-gradient(to bottom, transparent 0%, rgba(0,0,0,0.95) 14%, rgba(0,0,0,0.95) 55%, transparent 100%);
    mask-composite: intersect;
  }}
  .tpl-editorial_split .char-layer {{
    right: 12px;
    bottom: {"235px" if is_reel else "170px"};
    width: {"360px" if is_reel else "320px"};
    height: {"440px" if is_reel else "385px"};
    opacity: 0.96;
    -webkit-mask-image:
      radial-gradient(ellipse 72% 76% at 54% 44%, black 46%, rgba(0,0,0,0.48) 74%, transparent 100%),
      linear-gradient(to bottom, black 58%, transparent 100%);
    -webkit-mask-composite: source-in;
    mask-image:
      radial-gradient(ellipse 72% 76% at 54% 44%, black 46%, rgba(0,0,0,0.48) 74%, transparent 100%),
      linear-gradient(to bottom, black 58%, transparent 100%);
    mask-composite: intersect;
  }}

  /* Template 2: cinematic_fade */
  .tpl-cinematic_fade .news-photo {{
    top: 0;
    left: 0;
    width: 100%;
    height: {"62%" if is_reel else "65%"};
    -webkit-mask-image: linear-gradient(to bottom, rgba(0,0,0,0.95) 28%, rgba(0,0,0,0.6) 62%, transparent 98%);
    mask-image: linear-gradient(to bottom, rgba(0,0,0,0.95) 28%, rgba(0,0,0,0.6) 62%, transparent 98%);
  }}
  .tpl-cinematic_fade .char-layer {{
    right: 46px;
    top: {"480px" if is_reel else "340px"};
    width: 245px;
    height: 305px;
    border-radius: 26px;
    border: 2px solid rgba(255,255,255,0.22);
    box-shadow: 0 24px 60px rgba(0,0,0,0.8), 0 0 44px var(--glow);
    -webkit-mask-image: linear-gradient(to bottom, black 72%, transparent 100%);
    mask-image: linear-gradient(to bottom, black 72%, transparent 100%);
  }}

  /* Template 3: spotlight_card */
  .tpl-spotlight_card .news-photo {{
    top: {"130px" if is_reel else "85px"};
    left: 0;
    width: 100%;
    height: {"50%" if is_reel else "55%"};
    -webkit-mask-image:
      linear-gradient(to bottom, transparent 0%, rgba(0,0,0,0.95) 14%, rgba(0,0,0,0.85) 58%, transparent 98%),
      linear-gradient(to right, transparent 0%, rgba(0,0,0,0.92) 14%, rgba(0,0,0,0.92) 86%, transparent 100%);
    -webkit-mask-composite: source-in;
    mask-image:
      linear-gradient(to bottom, transparent 0%, rgba(0,0,0,0.95) 14%, rgba(0,0,0,0.85) 58%, transparent 98%),
      linear-gradient(to right, transparent 0%, rgba(0,0,0,0.92) 14%, rgba(0,0,0,0.92) 86%, transparent 100%);
    mask-composite: intersect;
  }}
  .tpl-spotlight_card .char-layer {{
    right: 26px;
    bottom: {"235px" if is_reel else "170px"};
    width: {"340px" if is_reel else "305px"};
    height: {"420px" if is_reel else "365px"};
    -webkit-mask-image:
      radial-gradient(ellipse 72% 76% at 54% 46%, black 46%, rgba(0,0,0,0.42) 74%, transparent 100%),
      linear-gradient(to bottom, black 58%, transparent 100%);
    -webkit-mask-composite: source-in;
    mask-image:
      radial-gradient(ellipse 72% 76% at 54% 46%, black 46%, rgba(0,0,0,0.42) 74%, transparent 100%),
      linear-gradient(to bottom, black 58%, transparent 100%);
    mask-composite: intersect;
  }}

  /* Template 4: breaking_cover */
  .tpl-breaking_cover .news-photo {{
    top: {"120px" if is_reel else "80px"};
    left: 0;
    width: 100%;
    height: {"54%" if is_reel else "58%"};
    -webkit-mask-image:
      linear-gradient(to bottom, transparent 0%, black 14%, rgba(0,0,0,0.8) 58%, transparent 98%),
      linear-gradient(to right, rgba(0,0,0,0.5) 0%, black 35%, black 85%, transparent 100%);
    -webkit-mask-composite: source-in;
    mask-image:
      linear-gradient(to bottom, transparent 0%, black 14%, rgba(0,0,0,0.8) 58%, transparent 98%),
      linear-gradient(to right, rgba(0,0,0,0.5) 0%, black 35%, black 85%, transparent 100%);
    mask-composite: intersect;
  }}
  .tpl-breaking_cover .char-layer {{
    right: 36px;
    top: {"250px" if is_reel else "165px"};
    width: 280px;
    height: 350px;
    opacity: 0.95;
    -webkit-mask-image: radial-gradient(ellipse 75% 80% at 50% 45%, black 46%, transparent 98%);
    mask-image: radial-gradient(ellipse 75% 80% at 50% 45%, black 46%, transparent 98%);
  }}

  /* Deep Ambient Scrim behind typography */
  .scrim {{
    position: absolute;
    inset: 0;
    z-index: 10;
    background:
      linear-gradient(180deg, rgba(6,8,12,0.72) 0%, rgba(6,8,12,0.08) 28%, rgba(6,8,12,0.55) 56%, rgba(6,8,12,0.97) 78%, #05070B 100%),
      linear-gradient(90deg, rgba(6,8,12,0.84) 0%, rgba(6,8,12,0.35) 58%, rgba(6,8,12,0.05) 100%);
  }}

  /* Content Block */
  .content {{
    position: absolute;
    left: 56px;
    right: 56px;
    bottom: {"112px" if is_reel else "48px"};
    z-index: 20;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }}
  .tpl-editorial_split .headline-wrap,
  .tpl-editorial_split .subheadline,
  .tpl-spotlight_card .headline-wrap,
  .tpl-spotlight_card .subheadline {{
    padding-right: 230px;
  }}

  .kicker-row {{
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }}
  .kicker-badge {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 8px 18px;
    border-radius: 8px;
    background: var(--accent);
    color: #FFFFFF;
    font-size: 19px;
    font-weight: 800;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    box-shadow: 0 10px 28px var(--glow);
  }}
  .score-chip {{
    padding: 7px 14px;
    border-radius: 8px;
    background: rgba(255,255,255,0.08);
    border: 1px solid rgba(255,255,255,0.16);
    backdrop-filter: blur(10px);
    font-family: 'JetBrains Mono', monospace;
    font-size: 14px;
    font-weight: 700;
    color: var(--highlight);
  }}

  .headline-wrap {{
    font-family: {headline_font};
    font-size: {base_h_size}px;
    font-weight: 800;
    line-height: {line_height};
    letter-spacing: {letter_spacing};
    text-transform: {text_transform};
    text-shadow: 0 10px 32px rgba(0, 0, 0, 0.85);
    word-break: break-word;
  }}
  .headline-top {{
    color: #FFFFFF;
    display: block;
  }}
  .headline-highlight {{
    color: var(--highlight);
    display: block;
    margin-top: 6px;
  }}

  .subheadline {{
    font-size: {"25px" if is_hi else "24px"};
    font-weight: 600;
    line-height: 1.42;
    color: #CBD5E1;
    max-width: 92%;
    text-shadow: 0 4px 18px rgba(0, 0, 0, 0.85);
  }}

  /* Debate CTA Glass Bar */
  .cta-bar {{
    margin-top: 8px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 16px 22px;
    border-radius: 16px;
    background: rgba(17, 21, 30, 0.78);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-left: 5px solid var(--highlight);
    backdrop-filter: blur(14px);
    box-shadow: 0 14px 36px rgba(0, 0, 0, 0.55);
  }}
  .cta-text {{
    font-size: {"21px" if is_hi else "20px"};
    font-weight: 700;
    color: #F8FAFC;
    line-height: 1.3;
  }}
  .cta-tag {{
    flex-shrink: 0;
    padding: 7px 14px;
    border-radius: 999px;
    background: rgba(255,255,255,0.1);
    font-family: 'JetBrains Mono', monospace;
    font-size: 13px;
    font-weight: 700;
    color: var(--highlight);
  }}
</style>
</head>
<body>
  <div class="canvas tpl-{_esc(template_name)}">
    <div class="studio-grid"></div>
    <div class="left-rail"></div>

    <div class="media-stage">
      {photo_block}
    </div>

    <div class="scrim"></div>
    {char_block}

    <header class="topbar">
      <div class="brand-pill">
        <span class="brand-mark">{brand_mark}</span>
        <span class="brand-meta">
          <span class="brand-name">{brand_name}</span>
          <span class="brand-handle">{brand_handle}</span>
        </span>
      </div>
      <div class="source-pill">
        <span class="pulse-dot"></span>
        <span>{source} • {age_label}</span>
      </div>
    </header>

    <section class="content" id="contentBlock">
      <div class="kicker-row">
        <span class="kicker-badge">{kicker}</span>
        <span class="score-chip">IMPACT {score}/100</span>
      </div>

      <h1 class="headline-wrap" id="headlineEl">
        <span class="headline-top">{h_top}</span>
        <span class="headline-highlight">{h_hi}</span>
      </h1>

      <p class="subheadline">{sub}</p>

      <div class="cta-bar">
        <span class="cta-text">{cta}</span>
        <span class="cta-tag">{"COMMENT ↓" if not is_hi else "कमेंट करें ↓"}</span>
      </div>
    </section>
  </div>

  <script>
    // Auto-scale headline so long Hindi/English headlines never overflow vertically
    (function() {{
      const el = document.getElementById('headlineEl');
      const block = document.getElementById('contentBlock');
      const maxBlockH = {int(height * 0.50)};
      let size = parseFloat(getComputedStyle(el).fontSize);
      while (block.scrollHeight > maxBlockH && size > 36) {{
        size -= 3;
        el.style.fontSize = size + 'px';
      }}
    }})();
  </script>
</body>
</html>"""


class StudioRenderer:
    """Reusable Playwright Chromium renderer for high-DPI IG posts and Reel frames."""

    def __init__(self) -> None:
        self._pw = None
        self._browser: Browser | None = None

    def __enter__(self) -> "StudioRenderer":
        self._pw = sync_playwright().start()
        launch_args = ["--no-sandbox", "--disable-dev-shm-usage"]
        try:
            self._browser = self._pw.chromium.launch(headless=True, args=launch_args)
        except Exception:
            self._browser = self._pw.chromium.launch(channel="chrome", headless=True, args=launch_args)
        return self

    def __exit__(self, *args: Any) -> None:
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()

    def render_html_to_png(self, html_doc: str, out_path: Path, width: int, height: int) -> Path:
        assert self._browser is not None, "StudioRenderer must be used as a context manager"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        page = self._browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        try:
            page.set_content(html_doc, wait_until="load", timeout=15000)
            page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            page.wait_for_timeout(250)
            page.screenshot(path=str(out_path), type="png")
        finally:
            page.close()
        return out_path

    def render_story_assets(
        self,
        story: dict[str, Any],
        brief: dict[str, Any],
        news_photo_uri: str,
        character_uri: str,
        cycle_index: int,
        out_dir: Path,
        settings: Settings,
    ) -> dict[str, Any]:
        template = TEMPLATES[cycle_index % len(TEMPLATES)]
        lang = story.get("language", "en")
        sid = story.get("story_id", "story")

        post_path = out_dir / f"{lang}_{sid}_{template}_post.png"
        reel_frame_path = out_dir / f"{lang}_{sid}_{template}_reel_frame.png"

        post_html = build_post_html(
            story, brief, news_photo_uri, character_uri, template, 1080, 1350, settings
        )
        reel_html = build_post_html(
            story, brief, news_photo_uri, character_uri, template, 1080, 1920, settings
        )

        self.render_html_to_png(post_html, post_path, 1080, 1350)
        self.render_html_to_png(reel_html, reel_frame_path, 1080, 1920)

        return {
            "template": template,
            "post_png": post_path,
            "reel_frame_png": reel_frame_path,
        }
