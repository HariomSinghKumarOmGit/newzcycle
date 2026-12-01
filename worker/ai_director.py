"""Top-tier Free-Tier AI Copywriter, Art Director, and Character Generator.

Text AI priority (all free-tier compatible):
  1. Google Gemini API Free Tier (gemini-3.8-flash / gemini-3.5-flash-lite)
  2. Groq Free Tier (llama-3.3-70b-versatile)
  3. Zero-API Deterministic Editorial Formatter (guaranteed fallback)

Character / Visual AI priority (all free-tier compatible):
  1. Gemini Image API (if paid GEMINI_IMAGE_MODEL explicitly configured)
  2. Hugging Face Inference Free Tier (FLUX.1-schnell, if HF_API_TOKEN set)
  3. Cloudflare Workers AI Free Tier (@cf/black-forest-labs/flux-1-schnell)
  4. Pollinations.ai (100% free, zero-key FLUX endpoint)
  5. Built-in Studio Editorial SVG Character (instant offline fallback)
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from config import Settings

log = logging.getLogger("ignews.ai")

PILLAR_KEYWORDS = {
    "finance": (
        "tax", "gst", "rbi", "upi", "bank", "market", "stock", "nifty", "sensex",
        "petrol", "diesel", "gold", "silver", "salary", "pension", "rupee", "crore",
        "lakh", "budget", "inflation", "loan", "emi", "टैक्स", "महंगाई", "सोना",
        "पेट्रोल", "बैंक", "सैलरी", "पेंशन", "करोड़", "लाख", "शेयर", "रुपये",
    ),
    "global": (
        "trump", "putin", "china", "pakistan", "bangladesh", "usa", "russia", "ukraine",
        "israel", "gaza", "un ", "mea", "world", "global", "foreign", "border",
        "अमेरिका", "चीन", "पाकिस्तान", "बांग्लादेश", "रूस", "ट्रंप", "दुनिया", "विदेश",
    ),
    "politics": (
        "parliament", "lok sabha", "rajya sabha", "modi", "rahul", "amit shah", "yogi",
        "akhilesh", "owaisi", "kejriwal", "bjp", "congress", "sp ", "tmc", "aap",
        "election", "vote", "bill", "mp ", "cm ", "pm ", "delimitation", "walkout",
        "संसद", "लोकसभा", "मोदी", "राहुल", "अखिलेश", "योगी", "अमित शाह", "भाजपा",
        "कांग्रेस", "सपा", "चुनाव", "वोट", "परिसीमन", "डीलिमिटेशन", "सांसद", "विपक्ष",
    ),
    "breaking": (
        "breaking", "alert", "crash", "arrest", "raid", "verdict", "supreme court",
        "high court", "killed", "emergency", "closed", "ban", "suspended", "scam",
        "गिरफ्तार", "छापा", "सुप्रीम कोर्ट", "हाईकोर्ट", "बड़ा फैसला", "बैन", "अलर्ट", "हंगामा",
    ),
}

PILLAR_THEMES = {
    "politics": {
        "accent": "#E11D48",
        "highlight": "#FACC15",
        "glow": "rgba(225, 29, 72, 0.42)",
        "bg1": "#08090D",
        "bg2": "#240812",
        "kicker_en": "POLITICS • POWER PLAY",
        "kicker_hi": "सियासत • बड़ी बहस",
    },
    "finance": {
        "accent": "#10B981",
        "highlight": "#F59E0B",
        "glow": "rgba(16, 185, 129, 0.38)",
        "bg1": "#070D0B",
        "bg2": "#072219",
        "kicker_en": "MONEY • IMPACT",
        "kicker_hi": "पैसा • सीधा असर",
    },
    "global": {
        "accent": "#38BDF8",
        "highlight": "#FACC15",
        "glow": "rgba(56, 189, 248, 0.36)",
        "bg1": "#070A10",
        "bg2": "#0C1E33",
        "kicker_en": "GLOBAL • GEOPOLITICS",
        "kicker_hi": "दुनिया • बड़ी हलचल",
    },
    "breaking": {
        "accent": "#EF4444",
        "highlight": "#FDE047",
        "glow": "rgba(239, 68, 68, 0.46)",
        "bg1": "#0B0709",
        "bg2": "#2D090E",
        "kicker_en": "BREAKING • JUST IN",
        "kicker_hi": "बड़ी खबर • अभी-अभी",
    },
    "viral": {
        "accent": "#F59E0B",
        "highlight": "#38BDF8",
        "glow": "rgba(245, 158, 11, 0.40)",
        "bg1": "#090A0F",
        "bg2": "#201708",
        "kicker_en": "TRENDING • VIRAL",
        "kicker_hi": "वायरल • चर्चा में",
    },
}


def detect_pillar(story: dict[str, Any]) -> str:
    text = f"{story.get('title', '')} {story.get('summary', '')}".lower()
    scores = {p: sum(1 for kw in kws if kw in text) for p, kws in PILLAR_KEYWORDS.items()}
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else "viral"


def _strip_json_fences(raw: str) -> str:
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    m = re.search(r"\{.*\}", s, flags=re.DOTALL)
    return m.group(0) if m else s


def _build_copy_prompt(story: dict[str, Any], language: str, brand_name: str) -> str:
    lang_name = "Hindi (Devanagari script only, natural punchy newsroom Hindi)" if language == "hi" else "English (crisp editorial Indian/Global news English)"
    return (
        f"You are the Lead Visual Editor & Viral News Copywriter for '{brand_name}'.\n"
        f"Convert this news story into an ultra-high-engagement Instagram visual post + Reel copy in {lang_name}.\n\n"
        f"Title: {story.get('title', '')}\n"
        f"Summary: {story.get('summary', '')}\n"
        f"Sources: {', '.join(story.get('sources', [])[:4])}\n"
        f"Tags: {', '.join(story.get('psychology_tags', []))}\n\n"
        "Return ONLY valid JSON with these exact keys:\n"
        "{\n"
        '  "pillar": "politics" | "finance" | "global" | "breaking" | "viral",\n'
        '  "kicker": "2-3 word uppercase/punchy badge in target language",\n'
        '  "headline_top": "3-5 impactful words (white top lines)",\n'
        '  "headline_highlight": "2-4 punchy payoff words (highlighted accent color)",\n'
        '  "subheadline": "1 crisp context sentence under 14 words in target language",\n'
        '  "debate_cta": "Short sharp comment question under 10 words in target language",\n'
        '  "caption": "2-3 sentence engaging Instagram caption in target language + 5 relevant hashtags",\n'
        '  "character_prompt": "Detailed 1-sentence English image prompt for a stylized editorial dark-studio foreground character or symbolic illustration matching this story (dramatic rim lighting, solid pitch black background #07090e, magazine illustration style, no text)"\n'
        "}\n"
    )


def _call_gemini_copy(prompt: str, settings: Settings) -> dict[str, Any] | None:
    if not settings.gemini_api_key:
        return None
    try:
        from google import genai

        client = genai.Client(api_key=settings.gemini_api_key)
        interaction = client.interactions.create(
            model=settings.gemini_text_model or "gemini-3.8-flash",
            input=prompt,
        )
        raw = interaction.output_text or ""
        parsed = json.loads(_strip_json_fences(raw))
        if isinstance(parsed, dict) and parsed.get("headline_top"):
            return parsed
    except Exception as exc:
        log.warning("Gemini copy call failed, falling back: %s", exc)
    return None


def _call_groq_copy(prompt: str, settings: Settings) -> dict[str, Any] | None:
    if not settings.groq_api_key:
        return None
    try:
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.groq_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.groq_model or "llama-3.3-70b-versatile",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.5,
                "response_format": {"type": "json_object"},
            },
            timeout=20,
        )
        if resp.status_code == 200:
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(_strip_json_fences(content))
            if isinstance(parsed, dict) and parsed.get("headline_top"):
                return parsed
    except Exception as exc:
        log.warning("Groq copy call failed, falling back: %s", exc)
    return None


def _clean_headline_for_split(raw_title: str) -> str:
    t = re.sub(r"^(?:LIVE|WATCH|Breaking News|Evening news wrap|India news Live Updates[^:]*):\s*", "", raw_title, flags=re.IGNORECASE)
    t = re.sub(r"\s*[-|]\s*(?:Times of India|Indian Express|NDTV|Aaj Tak|BBC.*|Hindustan Times).*$", "", t, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", t).strip()


def _deterministic_copy(story: dict[str, Any], language: str, brand_handle: str) -> dict[str, Any]:
    pillar = detect_pillar(story)
    theme = PILLAR_THEMES[pillar]
    clean = _clean_headline_for_split(str(story.get("title") or ""))

    # Split into a punchy 2-part visual headline (max ~11 words)
    parts = re.split(r"[:;|—–]\s*", clean, maxsplit=1)
    if len(parts) == 2 and len(parts[0].split()) >= 2 and len(parts[1].split()) >= 2:
        top_raw, hi_raw = parts[0], parts[1]
    else:
        words = clean.split()
        if len(words) <= 4:
            mid = max(1, len(words) // 2)
            top_raw = " ".join(words[:mid])
            hi_raw = " ".join(words[mid:]) or clean
        else:
            capped = words[:10]
            split_idx = max(3, int(len(capped) * 0.55))
            top_raw = " ".join(capped[:split_idx])
            hi_raw = " ".join(capped[split_idx:])

    summary = str(story.get("summary") or "").strip()
    if summary:
        # Strip Google News aggregator trailing outlet names (e.g. "... BBC Delimitation...")
        cleaned_sum = re.sub(r"\s+(?:BBC|AajTak|Aaj Tak|NDTV|India Today|Navbharat Live|Live Hindustan|Times of India)\b.*$", "", summary).strip()
        first_sent = re.split(r"(?<=[.।?!])\s+", cleaned_sum)[0]
        sub_words = first_sent.split()[:14]
        subheadline = " ".join(sub_words) + ("..." if len(first_sent.split()) > 14 else "")
    else:
        subheadline = ""
    if not subheadline or subheadline.lower() == clean.lower()[: len(subheadline)]:
        subheadline = (
            f"{story.get('primary_source', 'News')} विश्लेषण • पूरा अपडेट"
            if language == "hi"
            else f"Verified multi-outlet report • {', '.join(story.get('sources', ['Top Outlets'])[:2])}"
        )

    if language == "hi":
        kicker = theme["kicker_hi"]
        debate_cta = "आप किस पक्ष से सहमत हैं? कमेंट में लिखें!"
        tags = "#HindiNews #BreakingNews #IndiaNews #UPNews #DelhiNews"
        caption = f"{clean}\n\n{subheadline}\n\n{debate_cta}\n\nफॉलो करें {brand_handle} रोज़ाना तेज़ और बेबाक खबरों के लिए।\n{tags}"
    else:
        kicker = theme["kicker_en"]
        debate_cta = "Fair move or political drama? Drop your take!"
        tags = "#IndiaNews #BreakingNews #IndianPolitics #DailyNews #TheUnfilteredDesk"
        caption = f"{clean}\n\n{subheadline}\n\n{debate_cta}\n\nFollow {brand_handle} for daily unfiltered updates.\n{tags}"

    char_subjects = {
        "politics": "dramatic editorial illustration of an intense Indian political commentator silhouette at a glowing studio podium with crimson rim lighting",
        "finance": "dramatic editorial illustration of a sharp financial analyst silhouette with glowing emerald holographic charts and gold accents",
        "global": "dramatic editorial illustration of a geopolitical strategist silhouette beside a glowing cyan holographic globe",
        "breaking": "dramatic editorial illustration of an urgent investigative news anchor silhouette under red studio spotlights",
        "viral": "dramatic editorial illustration of a charismatic digital journalist silhouette with golden rim light and microphone",
    }
    char_prompt = (
        f"{char_subjects.get(pillar, char_subjects['viral'])}, "
        "ultra clean modern editorial magazine art, dark obsidian background #07090e, high contrast, no text, no watermark"
    )

    return {
        "pillar": pillar,
        "kicker": kicker,
        "headline_top": top_raw.strip(),
        "headline_highlight": hi_raw.strip(),
        "subheadline": subheadline,
        "debate_cta": debate_cta,
        "caption": caption,
        "character_prompt": char_prompt,
        "ai_provider": "editorial-fallback",
    }


def generate_post_brief(story: dict[str, Any], language: str, settings: Settings) -> dict[str, Any]:
    """Generate punchy copy + art direction using Free-Tier Gemini/Groq with zero-API fallback."""
    prompt = _build_copy_prompt(story, language=language, brand_name=settings.brand_name)

    ai_data = _call_gemini_copy(prompt, settings)
    provider = f"gemini:{settings.gemini_text_model}" if ai_data else ""

    if not ai_data:
        ai_data = _call_groq_copy(prompt, settings)
        provider = f"groq:{settings.groq_model}" if ai_data else ""

    fallback = _deterministic_copy(story, language=language, brand_handle=settings.brand_handle)
    if not ai_data:
        return fallback

    merged = {**fallback, **{k: v for k, v in ai_data.items() if v}}
    if merged.get("pillar") not in PILLAR_THEMES:
        merged["pillar"] = fallback["pillar"]
    merged["ai_provider"] = provider
    return merged


def download_image_as_data_uri(url: str, timeout: float = 12.0) -> str:
    """Download remote news photo so Playwright renders cleanly with zero CORS/hotlink issues."""
    if not url:
        return ""
    try:
        resp = requests.get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
                "Accept": "image/avif,image/webp,image/png,image/jpeg,*/*;q=0.8",
                "Referer": url,
            },
            timeout=timeout,
        )
        if resp.status_code != 200 or len(resp.content) < 2500:
            return ""
        ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
        if not ctype.startswith("image/"):
            if resp.content[:3] == b"\xff\xd8\xff":
                ctype = "image/jpeg"
            elif resp.content[:8] == b"\x89PNG\r\n\x1a\n":
                ctype = "image/png"
            elif resp.content[:4] == b"RIFF" and resp.content[8:12] == b"WEBP":
                ctype = "image/webp"
            else:
                return ""
        b64 = base64.b64encode(resp.content).decode("ascii")
        return f"data:{ctype};base64,{b64}"
    except Exception as exc:
        log.warning("Could not download story image %s: %s", url[:80], exc)
        return ""


def _is_valid_image_bytes(raw: bytes) -> str | None:
    if len(raw) < 4000:
        return None
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _generate_character_pollinations(prompt: str, seed: int) -> tuple[bytes, str] | None:
    try:
        encoded = quote(prompt[:320], safe="")
        url = (
            f"https://image.pollinations.ai/prompt/{encoded}"
            f"?width=640&height=800&nologo=true&seed={seed}"
        )
        resp = requests.get(url, timeout=35, headers={"User-Agent": "IGnewsAutomator/1.0"})
        if resp.status_code == 200:
            mime = _is_valid_image_bytes(resp.content)
            if mime:
                return resp.content, mime
    except Exception as exc:
        log.info("Pollinations character generation skipped: %s", exc)
    return None


def _generate_character_hf(prompt: str, settings: Settings) -> tuple[bytes, str] | None:
    if not settings.hf_api_token:
        return None
    try:
        resp = requests.post(
            "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
            headers={"Authorization": f"Bearer {settings.hf_api_token}"},
            json={"inputs": prompt},
            timeout=25,
        )
        if resp.status_code == 200:
            mime = _is_valid_image_bytes(resp.content)
            if mime:
                return resp.content, mime
    except Exception as exc:
        log.info("HF Inference character generation skipped: %s", exc)
    return None


def _generate_character_cf(prompt: str, settings: Settings) -> tuple[bytes, str] | None:
    if not settings.cf_account_id or not settings.cf_api_token:
        return None
    try:
        url = f"https://api.cloudflare.com/client/v4/accounts/{settings.cf_account_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {settings.cf_api_token}"},
            json={"prompt": prompt, "num_steps": 4},
            timeout=25,
        )
        if resp.status_code == 200:
            if resp.headers.get("content-type", "").startswith("application/json"):
                b64_img = resp.json().get("result", {}).get("image")
                if b64_img:
                    raw = base64.b64decode(b64_img)
                    mime = _is_valid_image_bytes(raw)
                    if mime:
                        return raw, mime
            else:
                mime = _is_valid_image_bytes(resp.content)
                if mime:
                    return resp.content, mime
    except Exception as exc:
        log.info("Cloudflare AI character generation skipped: %s", exc)
    return None


def _generate_character_gemini(prompt: str, settings: Settings) -> tuple[bytes, str] | None:
    if not settings.gemini_api_key or not settings.gemini_image_model:
        return None
    try:
        from google import genai

        client = genai.Client(api_key=settings.gemini_api_key)
        interaction = client.interactions.create(
            model=settings.gemini_image_model,
            input=prompt,
            response_format={"type": "image", "aspect_ratio": "3:4", "image_size": "1K"},
        )
        if interaction.output_image and interaction.output_image.data:
            raw = base64.b64decode(interaction.output_image.data)
            mime = _is_valid_image_bytes(raw) or (interaction.output_image.mime_type or "image/png")
            return raw, mime
    except Exception as exc:
        log.info("Gemini image generation skipped: %s", exc)
    return None


def build_studio_svg_character_data_uri(pillar: str, language: str) -> str:
    """Crisp editorial studio silhouette + rim-lit commentator SVG fallback (0ms, offline)."""
    theme = PILLAR_THEMES.get(pillar, PILLAR_THEMES["politics"])
    accent = theme["accent"]
    highlight = theme["highlight"]
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 760" fill="none">
      <defs>
        <radialGradient id="rim" cx="50%" cy="38%" r="54%">
          <stop offset="0%" stop-color="{accent}" stop-opacity="0.55"/>
          <stop offset="55%" stop-color="{highlight}" stop-opacity="0.16"/>
          <stop offset="100%" stop-color="#07090e" stop-opacity="0"/>
        </radialGradient>
        <linearGradient id="suit" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#1E2534"/>
          <stop offset="60%" stop-color="#0D1119"/>
          <stop offset="100%" stop-color="#06080D"/>
        </linearGradient>
        <linearGradient id="edgeGlow" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="{highlight}" stop-opacity="0.9"/>
          <stop offset="50%" stop-color="{accent}" stop-opacity="0.75"/>
          <stop offset="100%" stop-color="{accent}" stop-opacity="0"/>
        </linearGradient>
        <linearGradient id="bottomFade" x1="0" y1="0" x2="0" y2="1">
          <stop offset="55%" stop-color="#000" stop-opacity="0"/>
          <stop offset="100%" stop-color="#07090e" stop-opacity="1"/>
        </linearGradient>
      </defs>
      <circle cx="315" cy="290" r="265" fill="url(#rim)"/>
      <!-- Studio Halo Rings -->
      <circle cx="320" cy="255" r="185" stroke="{accent}" stroke-opacity="0.22" stroke-width="2" stroke-dasharray="10 8"/>
      <circle cx="320" cy="255" r="225" stroke="{highlight}" stroke-opacity="0.14" stroke-width="1.5"/>
      <!-- Stylized News Commentator Silhouette -->
      <path d="M125 750 C135 555 190 485 268 468 L372 468 C450 485 505 555 515 750 Z" fill="url(#suit)" stroke="url(#edgeGlow)" stroke-width="3"/>
      <!-- Lapels & Tie -->
      <path d="M268 468 L320 605 L372 468 L345 462 L320 532 L295 462 Z" fill="#121824"/>
      <path d="M312 486 L328 486 L334 610 L320 635 L306 610 Z" fill="{accent}"/>
      <!-- Neck & Head -->
      <rect x="292" y="388" width="56" height="86" rx="22" fill="#171D29"/>
      <path d="M242 286 C242 205 276 172 320 172 C364 172 398 205 398 286 C398 358 362 406 320 406 C278 406 242 358 242 286 Z" fill="#1A2232" stroke="url(#edgeGlow)" stroke-width="3.5"/>
      <!-- Hair / Editorial Contour -->
      <path d="M238 272 C234 198 274 156 326 158 C378 160 406 196 402 268 C392 222 365 204 322 204 C282 204 252 228 238 272 Z" fill="#0B0F18"/>
      <!-- Broadcast Mic -->
      <path d="M170 675 Q220 600 282 572" stroke="{highlight}" stroke-width="5" stroke-linecap="round" opacity="0.85"/>
      <rect x="274" y="544" width="38" height="24" rx="10" transform="rotate(-22 274 544)" fill="#273145" stroke="{highlight}" stroke-width="2"/>
      <rect x="0" y="0" width="600" height="760" fill="url(#bottomFade)"/>
    </svg>"""
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def generate_character_asset(
    story: dict[str, Any],
    brief: dict[str, Any],
    settings: Settings,
    cache_dir: Path,
) -> tuple[str, str]:
    """Return (data_uri, source_label) for a stylized character image using free-tier AI APIs."""
    if settings.image_ai_provider == "none":
        return build_studio_svg_character_data_uri(brief["pillar"], story.get("language", "en")), "studio-svg"

    story_id = str(story.get("story_id") or "story")
    cached = list(cache_dir.glob(f"char_{story_id}.*"))
    if cached:
        raw = cached[0].read_bytes()
        mime = _is_valid_image_bytes(raw)
        if mime:
            return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}", "cached-ai"

    prompt = str(brief.get("character_prompt") or "")
    seed = int(hashlib.sha1(story_id.encode("utf-8")).hexdigest()[:8], 16)

    result: tuple[bytes, str] | None = None
    provider = "studio-svg"

    for name, fn in (
        ("gemini-image", lambda: _generate_character_gemini(prompt, settings)),
        ("huggingface-flux", lambda: _generate_character_hf(prompt, settings)),
        ("cloudflare-flux", lambda: _generate_character_cf(prompt, settings)),
        ("pollinations-flux", lambda: _generate_character_pollinations(prompt, seed)),
    ):
        result = fn()
        if result:
            provider = name
            break

    if result:
        raw, mime = result
        ext = "jpg" if "jpeg" in mime else ("webp" if "webp" in mime else "png")
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / f"char_{story_id}.{ext}").write_bytes(raw)
        return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}", provider

    return build_studio_svg_character_data_uri(brief["pillar"], story.get("language", "en")), "studio-svg"
