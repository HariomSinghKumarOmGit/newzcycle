"""Top-tier Free-Tier AI Copywriter, Art Director, and Character Generator.

Text AI priority (all free-tier / zero-key compatible):
  1. Google Gemini API Free Tier (gemini-3.8-flash / Flash-Lite)
  2. Groq Free Tier (openai/gpt-oss-120b — llama-3.3-70b-versatile retired Aug 2026)
  3. OpenRouter Free Tier (openrouter/free)
  4. Pollinations.ai Text API (100% free, zero-key cloud endpoint)
  5. Local Ollama (http://127.0.0.1:11434, if running with model pulled)
  6. Zero-API Deterministic Editorial Formatter (guaranteed fallback)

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
import io
import json
import logging
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests
from PIL import Image

from config import Settings

log = logging.getLogger("ignews.ai")

_gemini_cooldown_until: float = 0.0


def _build_gemini_client(api_key: str, timeout_ms: int = 20_000):
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=timeout_ms,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def _is_transient_gemini_overload(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(tok in msg for tok in ("503", "429", "service_unavailable", "unavailable", "resource_exhausted", "too many requests"))

PILLAR_KEYWORDS = {
    "masala": (
        "bollywood", "shah rukh", "srk", "salman", "deepika", "alia", "ranbir", "prabhas",
        "box office", "teaser", "trailer", "first look", "movie", "film", "actor", "actress",
        "ott", "netflix", "hotstar", "jiohotstar", "marvel", "avengers", "wedding", "breakup",
        "divorce", "comeback", "reunion", "cameo", "song", "concert",
        "बॉलीवुड", "शाहरुख", "सलमान", "दीपिका", "आलिया", "रणबीर", "बॉक्स ऑफिस",
        "टीज़र", "ट्रेलर", "फर्स्ट लुक", "फिल्म", "फ़िल्म", "मूवी", "शादी", "तलाक", "ब्रेकअप",
    ),
    "drama": (
        "bigg boss", "samay raina", "elvish", "munawar", "scout", "influencer", "youtuber",
        "streamer", "roast", "trolled", "troll", "meme", "beef", "feud", "unfollow", "leaked",
        "controversy", "breaks silence", "slams", "clapback", "netizens", "drama", "gossip",
        "बिग बॉस", "एल्विश", "समय रैना", "मुनव्वर", "ट्रोल", "मीम", "ड्रामा", "गॉसिप",
        "कंट्रोवर्सी", "चुप्पी", "भड़के", "हंगामा", "विवाद",
    ),
    "sports": (
        "virat", "kohli", "rohit sharma", "dhoni", "hardik", "ipl", "bcci", "cricket",
        "t20", "odi", "world cup", "mandhana", "wicket", "century", "match",
        "विराट", "कोहली", "रोहित", "धोनी", "आईपीएल", "क्रिकेट", "स्मृति", "शतक",
    ),
    "finance": (
        "tax", "gst", "rbi", "upi", "bank", "market", "stock", "nifty", "sensex",
        "petrol", "diesel", "gold", "silver", "salary", "pension", "rupee", "crore",
        "lakh", "budget", "inflation", "loan", "emi", "टैक्स", "महंगाई", "सोना",
        "पेट्रोल", "बैंक", "सैलरी", "पेंशन", "करोड़", "लाख", "शेयर", "रुपये",
    ),
    "global": (
        "trump", "putin", "china", "pakistan", "bangladesh", "usa", "russia", "ukraine",
        "israel", "gaza", "un ", "mea", "world", "global", "foreign", "border",
        "senate", "white house", "pentagon", "capitol", "europe", "nato", "nvidia",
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
    "masala": {
        "accent": "#F5E628",
        "highlight": "#C8102E",
        "glow": "rgba(245, 230, 40, 0.42)",
        "bg1": "#080808",
        "bg2": "#1F1A06",
        "kicker_en": "BOLLYWOOD • MASALA",
        "kicker_hi": "बॉलीवुड • मसाला",
    },
    "drama": {
        "accent": "#F5E628",
        "highlight": "#EF4444",
        "glow": "rgba(239, 68, 68, 0.45)",
        "bg1": "#090707",
        "bg2": "#240B0E",
        "kicker_en": "DRAMA • VIRAL BUZZ",
        "kicker_hi": "ड्रामा • वायरल बज़",
    },
    "sports": {
        "accent": "#F5E628",
        "highlight": "#10B981",
        "glow": "rgba(16, 185, 129, 0.38)",
        "bg1": "#070B09",
        "bg2": "#082419",
        "kicker_en": "CRICKET • DRAMA",
        "kicker_hi": "क्रिकेट • बड़ा धमाका",
    },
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
        "accent": "#F5E628",
        "highlight": "#C8102E",
        "glow": "rgba(245, 230, 40, 0.42)",
        "bg1": "#090A0F",
        "bg2": "#201708",
        "kicker_en": "TRENDING • VIRAL",
        "kicker_hi": "वायरल • चर्चा में",
    },
}


def detect_pillar(story: dict[str, Any]) -> str:
    text = f"{story.get('title', '')} {story.get('summary', '')}".lower()
    scores = {p: sum(1 for kw in kws if kw in text) for p, kws in PILLAR_KEYWORDS.items()}
    if story.get("topic_bucket") == "masala":
        masala_best = max(("masala", "drama", "sports"), key=lambda k: scores.get(k, 0))
        if scores.get(masala_best, 0) > 0:
            return masala_best
        return "viral"
    if story.get("region") == "global" and scores.get("global", 0) > 0:
        scores["global"] += 1
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else ("global" if story.get("region") == "global" else "viral")


def _strip_json_fences(raw: str) -> str:
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    m = re.search(r"\{.*\}", s, flags=re.DOTALL)
    out = m.group(0) if m else s
    # Strip illegal trailing commas emitted by some LLMs inside nested arrays/objects
    return re.sub(r",\s*([}\]])", r"\1", out)


def _build_copy_prompt(story: dict[str, Any], language: str, brand_name: str) -> str:
    lang_name = (
        "Conversational Hinglish-flavored dramatic Hindi (natural Devanagari Hindi with crisp pop-culture words when natural, like India's top viral pages)"
        if language == "hi"
        else "Punchy Title-Case Indian/Global tabloid English (like @thedearcrush, Pubity, Instant Bollywood & Filmygyan)"
    )
    facts = story.get("multi_source_facts") or []
    facts_block = ("\nMulti-source reporting:\n- " + "\n- ".join(facts[:5])) if facts else ""
    return (
        f"You are the Viral Headline & Meme-News Editor for '{brand_name}' (style: @thedearcrush meets Pubity).\n"
        f"Rewrite this story into a scroll-stopping, high-CTR Instagram card & Reel in {lang_name}.\n"
        "RULES:\n"
        "- NEVER copy dry newspaper headlines verbatim; create a curiosity gap, drama, contrast, or relatable punch.\n"
        "- NEVER invent numbers, box-office stats, or quotes that are not in the Title/Summary/Facts above (leave compare stats empty if unknown).\n"
        "- NEVER cut off mid-sentence. Keep every headline complete and readable in 0.5 seconds on mute.\n"
        "- End `card_headline` and `reel_hook_line` with EXACTLY ONE fitting emoji (💀 😭 🔥 😳 👀 🤯 ❤️).\n"
        "- Pick 1-3 exact trigger words/names/numbers from `card_headline` for `highlight_words` (rendered crimson red on yellow).\n"
        "- Pick 2-5 exact payoff words from `bottom_bar_text` for `bottom_highlight` (rendered bright yellow on black).\n"
        "- If the story compares 2 movies/people/days/stats/years, set `is_comparison: true` and fill short pill labels & stats.\n"
        "- Make captions short, punchy, scannable (NO duplicate headline/summary) and end with a binary debate or DM-share trigger.\n\n"
        f"Title: {story.get('title', '')}\n"
        f"Summary: {story.get('summary', '')}\n"
        f"Bucket: {story.get('topic_bucket', 'news')}\n"
        f"Sources: {', '.join(story.get('sources', [])[:5])}\n"
        f"Tags: {', '.join(story.get('psychology_tags', []))}"
        f"{facts_block}\n\n"
        "Return ONLY valid JSON with these exact keys:\n"
        "{\n"
        '  "pillar": "masala" | "drama" | "sports" | "politics" | "finance" | "global" | "breaking" | "viral",\n'
        '  "kicker": "2-3 word punchy badge in target language",\n'
        '  "card_headline": "10-18 word complete clickable Title-Case headline WITHOUT emoji",\n'
        '  "card_emoji": "single emoji like 💀 or 🔥 or 😭 or 😳 or 👀",\n'
        '  "highlight_words": ["1-3 exact words or short phrase appearing inside card_headline"],\n'
        '  "bottom_bar_text": "14-24 word punchy explanation or twist for the black bottom bar",\n'
        '  "bottom_highlight": "2-5 exact words appearing inside bottom_bar_text",\n'
        '  "reel_hook_line": "6-12 word curiosity/reaction hook for top bar of black-framed Reel + 1 emoji",\n'
        '  "is_comparison": true | false,\n'
        '  "compare_left_label": "short pill label e.g. KING or DAY 1 or 2008",\n'
        '  "compare_left_stat": "short stat e.g. ₹94.50 Crore or empty",\n'
        '  "compare_right_label": "short pill label e.g. DOOMSDAY or DAY 2 or 2026",\n'
        '  "compare_right_stat": "short stat e.g. ₹126.50 Crore or empty",\n'
        '  "headline_top": "3-6 impactful words (top title lines)",\n'
        '  "headline_highlight": "2-4 punchy payoff words (highlighted accent)",\n'
        '  "subheadline": "1 crisp context sentence under 16 words in target language",\n'
        '  "bullets": ["3 DISTINCT crisp bullet takeaways (different facts, no repetition) under 14 words each"],\n'
        '  "carousel_slides": [\n'
        '    {"tag": "WHAT HAPPENED", "headline": "Short 4-7 word slide 2 title", "body": "2 crisp informative sentences (20-32 words) giving concrete WHO/WHAT/WHEN context NOT repeated from cover"},\n'
        '    {"tag": "KEY DETAILS", "headline": "Short 4-7 word slide 3 title", "body": "2 crisp sentences (20-32 words) with specific numbers, dates, scenes, or reasons NOT repeated from slide 2"},\n'
        '    {"tag": "REACTIONS", "headline": "Short 4-7 word slide 4 title", "points": ["Distinct reaction/fact 1 under 14 words", "Distinct reaction/fact 2 under 14 words", "Distinct reaction/fact 3 under 14 words"]},\n'
        '    {"tag": "WHAT\'S NEXT", "headline": "Short 4-7 word slide 5 title", "body": "Sharp attributed quote or key forward-looking takeaway (18-28 words) NOT repeated from earlier slides"}\n'
        '  ],\n'
        '  "quote_text": "1 sharp verbatim or editorialized statement under 28 words for Tweet card",\n'
        '  "quote_author": "Key speaker or source name",\n'
        '  "quote_handle": "@handle • short role in target language",\n'
        '  "debate_cta": "Short binary debate or share-with-friend prompt under 10 words",\n'
        '  "poll_question": "Ultra-short 4-8 word interactive poll question for Reels & carousel end slide",\n'
        '  "poll_option_a": "Short 1-3 word choice A + 1 emoji (e.g. HIT 🔥 or YES 👍)",\n'
        '  "poll_option_b": "Short 1-3 word choice B + 1 emoji (e.g. OVERHYPED 💀 or NO ❌)",\n'
        '  "caption": "Short punchy 2-3 sentence caption + debate/DM-share CTA + 5 relevant hashtags",\n'
        '  "image_search_keywords": ["3-5 word English search query naming key person/movie/place for real photo", "alternative 3-5 word English query for second distinct photo"],\n'
        '  "character_prompt": "1-sentence English visual prompt"\n'
        "}\n"
    )


def _extract_interaction_text(data: dict[str, Any]) -> str:
    """Extract final text from Gemini v1beta/interactions JSON response."""
    if data.get("output_text"):
        return str(data["output_text"])
    chunks: list[str] = []
    for step in data.get("steps") or []:
        if step.get("type") == "model_output":
            for part in step.get("content") or []:
                if part.get("type") == "text" and part.get("text"):
                    chunks.append(str(part["text"]))
    return "".join(chunks)


def _call_gemini_single_model(prompt: str, api_key: str, model: str) -> dict[str, Any] | None:
    """Call Gemini Interactions API via google-genai SDK when installed, else pure REST."""
    raw = ""
    try:
        from google import genai  # noqa: F401
        client = _build_gemini_client(api_key, timeout_ms=30_000)
        interaction = client.interactions.create(model=model, input=prompt)
        raw = interaction.output_text or ""
    except ImportError:
        resp = requests.post(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            params={"key": api_key},
            json={"model": model, "input": prompt},
            timeout=30,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:220]}")
        raw = _extract_interaction_text(resp.json())
    parsed = json.loads(_strip_json_fences(raw))
    if isinstance(parsed, dict) and (parsed.get("card_headline") or parsed.get("headline_top")):
        parsed["_used_model"] = model
        return parsed
    return None


def _call_gemini_copy(prompt: str, settings: Settings) -> dict[str, Any] | None:
    global _gemini_cooldown_until
    if not settings.gemini_api_key or time.monotonic() < _gemini_cooldown_until:
        return None
    models_to_try: list[str] = []
    for m in (settings.gemini_text_model or "gemini-3.5-flash-lite", "gemini-3.5-flash-lite"):
        if m and m not in models_to_try:
            models_to_try.append(m)

    last_exc: Exception | None = None
    for model in models_to_try:
        try:
            res = _call_gemini_single_model(prompt, settings.gemini_api_key, model)
            if res:
                return res
        except Exception as exc:
            last_exc = exc
            if _is_transient_gemini_overload(exc):
                log.warning("Gemini model %s busy/limited (503/429); trying next model/provider.", model)
                continue
            log.warning("Gemini copy call failed on %s: %s", model, exc)
            break

    if last_exc and _is_transient_gemini_overload(last_exc):
        _gemini_cooldown_until = time.monotonic() + 90.0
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
                "model": settings.groq_model or "openai/gpt-oss-120b",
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
        else:
            log.warning("Groq HTTP %s: %s", resp.status_code, resp.text[:180])
    except Exception as exc:
        log.warning("Groq copy call failed, falling back: %s", exc)
    return None


def _call_openrouter_copy(prompt: str, settings: Settings) -> dict[str, Any] | None:
    if not getattr(settings, "openrouter_api_key", ""):
        return None
    try:
        resp = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.openrouter_api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com/ignews-automator",
                "X-Title": settings.brand_name or "ZENNEWS",
            },
            json={
                "model": getattr(settings, "openrouter_model", "openrouter/free") or "openrouter/free",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.5,
            },
            timeout=25,
        )
        if resp.status_code == 200:
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(_strip_json_fences(content))
            if isinstance(parsed, dict) and (parsed.get("card_headline") or parsed.get("headline_top")):
                return parsed
        else:
            log.warning("OpenRouter HTTP %s: %s", resp.status_code, resp.text[:180])
    except Exception as exc:
        log.warning("OpenRouter copy call failed, falling back: %s", exc)
    return None


def _call_pollinations_copy(prompt: str, settings: Settings) -> dict[str, Any] | None:
    if not getattr(settings, "pollinations_text_enabled", True):
        return None
    try:
        resp = requests.post(
            "https://text.pollinations.ai/",
            json={
                "messages": [{"role": "user", "content": prompt}],
                "model": getattr(settings, "pollinations_text_model", "openai") or "openai",
                "jsonMode": True,
            },
            timeout=30,
            headers={"User-Agent": "IGnewsAutomator/1.0"},
        )
        if resp.status_code == 200 and resp.text:
            parsed = json.loads(_strip_json_fences(resp.text))
            if isinstance(parsed, dict) and (parsed.get("card_headline") or parsed.get("headline_top")):
                return parsed
        else:
            log.warning("Pollinations text HTTP %s: %s", resp.status_code, (resp.text or "")[:180])
    except Exception as exc:
        log.warning("Pollinations text call failed, falling back: %s", exc)
    return None


def _call_ollama_copy(prompt: str, settings: Settings) -> dict[str, Any] | None:
    base_url = getattr(settings, "ollama_base_url", "http://127.0.0.1:11434")
    model = getattr(settings, "ollama_model", "qwen2.5:7b") or "qwen2.5:7b"
    if not base_url:
        return None
    try:
        resp = requests.post(
            f"{base_url}/api/chat",
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "format": "json",
                "stream": False,
            },
            timeout=35,
        )
        if resp.status_code == 200:
            content = (resp.json().get("message") or {}).get("content") or ""
            parsed = json.loads(_strip_json_fences(content))
            if isinstance(parsed, dict) and (parsed.get("card_headline") or parsed.get("headline_top")):
                return parsed
    except Exception:
        # Local Ollama not running or model not pulled is expected on cloud runners
        pass
    return None


def _clean_headline_for_split(raw_title: str) -> str:
    t = re.sub(
        r"^(?:LIVE|WATCH|Breaking News|Evening news wrap|India news Live Updates[^:]*|Latest News|Trending in India):\s*",
        "",
        raw_title or "",
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"\s*(?:Photo|Video|PIC|WATCH|Pics)?\s*[-|–—]\s*(?:Times of India|The Times of India|Indian Express|The Indian Express|NDTV(?:\s+\w+)?|Aaj\s*Tak|BBC.*|Hindustan Times|Live Hindustan|Amar Ujala|Dainik Jagran|Jagran|News18(?:\s+\w+)?|India TV(?:\s+Hindi)?|The Hindu|Mint|Livemint|Business Standard|Moneycontrol|Decrypt|CoinDesk|Al Jazeera|Reuters|AP News|Bollywood Hungama|Filmfare|Pinkvilla|Koimoi|Cricinfo|ESPNcricinfo|India Today|Times Now|Navbharat\s*(?:Live|Times)|ABP\s*(?:Live|News)|Zee\s*News|TV9(?:\s+\w+)?|Republic(?:\s+\w+)?|Dainik Bhaskar|Oneindia|Filmibeat|ETimes|Zoom|Firstpost|DNA|WION|DW\.com|Economic Times|Free Press Journal|Mid-Day|Deccan Herald|Tribune|Telegraph|Sportskeeda|News24|NDTV Movies).*$",
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(r"\s*\b(?:Photo|Video)\s*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*\[[^\]]{1,25}\]\s*$", "", t)
    return re.sub(r"\s+", " ", t).strip()


_ACRONYMS_KEEP_UPPER = {
    "SRK", "IPL", "PM", "CM", "MP", "BJP", "RSS", "AAP", "TMC", "OTT", "BCCI",
    "RCB", "CSK", "MI", "KKR", "SRH", "DC", "RR", "PBKS", "GT", "LSG", "USA",
    "US", "UK", "UAE", "UN", "RBI", "SEBI", "GST", "UPI", "AI", "ISRO", "FIFA",
    "ICC", "T20", "T20I", "ODI", "WWE", "UFC", "CEO", "TV", "MC", "OP", "BB",
    "ED", "CBI", "NIA", "WHO", "IMF", "NATO", "EU", "DNA", "FIR",
}

_MINOR_TITLE_WORDS = {"a", "an", "the", "to", "in", "on", "of", "for", "at", "by", "as", "and", "or"}

_OUTLET_LEAK_RE = re.compile(
    r"\b(?:Al Jazeera|DW\.com|Times of India|The Times of India|Indian Express|The Indian Express|"
    r"Hindustan Times|Live Hindustan|Amar Ujala|Dainik Jagran|Dainik Bhaskar|Aaj\s*Tak|NDTV(?:\s+Movies)?|News18|"
    r"Navbharat\s*(?:Live|Times)|ABP\s*(?:Live|News)|Zee\s*News|TV9(?:\s+Bharatvarsh)?|Sportskeeda|"
    r"Bollywood Hungama|Pinkvilla|Koimoi|Filmfare|ESPNcricinfo|Cricinfo|Reuters|PTI|ANI|BBC(?:\s+News|\s+Hindi)?|India Today|ETimes|Firstpost)\b\s*[-:|–—]?\s*",
    re.IGNORECASE,
)

_DANGLING_TAIL_WORDS = {
    "a", "an", "the", "to", "in", "on", "at", "of", "for", "by", "with", "from",
    "as", "is", "are", "was", "were", "and", "or", "but", "that", "this", "its",
    "his", "her", "their", "into", "over", "after", "amid", "says", "said",
    "के", "की", "का", "को", "में", "से", "पर", "ने", "और", "या", "है", "हैं", "एक",
    "इस", "उस", "जो", "तो", "भी", "था", "थी", "थे",
}


def _to_smart_title_case(text: str) -> str:
    """Convert English headline into crisp @thedearcrush Title Case while preserving acronyms & ₹ stats."""
    words = (text or "").split()
    out: list[str] = []
    for idx, raw_w in enumerate(words):
        lead = ""
        trail = ""
        m = re.match(r"^([‘'\"“(\[]*)(.*?)([’'\"”),.!?:;\]]*)$", raw_w)
        if m:
            lead, core, trail = m.groups()
        else:
            core = raw_w
        if not core:
            out.append(raw_w)
            continue
        up = core.upper()
        if up in _ACRONYMS_KEEP_UPPER or (len(core) >= 2 and core.isupper() and core.isalpha() and len(core) <= 5):
            # Keep genuine acronyms uppercase; turn shouted full words like 'BREAKS' -> 'Breaks'
            if up in _ACRONYMS_KEEP_UPPER:
                new_core = up
            else:
                new_core = core.capitalize()
        elif "₹" in core or "$" in core or any(ch.isdigit() for ch in core):
            new_core = core
        elif core.isascii() and core.isalpha():
            low = core.lower()
            if idx == 0 or low not in _MINOR_TITLE_WORDS:
                new_core = low.capitalize()
            else:
                new_core = low
        else:
            new_core = core
        out.append(f"{lead}{new_core}{trail}")
    return " ".join(out)


def _smart_trim_complete(text: str, max_chars: int = 128) -> str:
    """Trim only at natural word/clause boundaries and drop dangling tail words."""
    s = re.sub(r"\s+", " ", text or "").strip()
    if len(s) <= max_chars:
        return s
    # Prefer cutting cleanly at punctuation inside the window
    window = s[:max_chars]
    for sep in (". ", "। ", "! ", "? ", " — ", " – ", ": ", "; ", ", "):
        pos = window.rfind(sep)
        if pos >= int(max_chars * 0.58):
            return window[:pos].rstrip(" ,;:-—–") + ("." if sep in (". ", "। ") else "")
    cut = window.rsplit(" ", 1)[0].rstrip(" ,;:-—–")
    parts = cut.split()
    while len(parts) > 4 and parts[-1].strip("‘’'\"“”,.:;").lower() in _DANGLING_TAIL_WORDS:
        parts.pop()
    return " ".join(parts).rstrip(" ,;:-—–")


def _clean_summary_text(raw: str) -> str:
    cleaned = _OUTLET_LEAK_RE.sub("", raw or "")
    cleaned = re.sub(r"\b(?:Read more|Watch video|Full story|Click here)\b.*$", "", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()


def _pick_viral_emoji(text: str, pillar: str) -> str:
    low = (text or "").lower()
    if re.search(r"\b(toilet|roast|troll|trolled|meme|funny|hilarious|bizarre|weird|comedy|hesitate)\b|मीम|ट्रोल", low):
        return "💀"
    if re.search(r"\b(dropped|failed|shock|shocking|twist|leaked|caught|exposed|banned|controversy|hurt|removed|protests?|backlash|warns?|strikes?)\b|बैन|हंगामा|विवाद|चौंकाने", low):
        return "😳"
    if re.search(r"\b(reunion|comeback|years later|years ago|crying|cried|emotional|wedding|love|nostalgia|tribute)\b|शादी|भावुक|साल बाद", low):
        return "😭"
    if re.search(r"\b(unfollow|beef|feud|slams|breaks silence|reacts|attacks|gossip|rumour|dating|breakup|divorce|salute|critics)\b|चुप्पी|भड़के|पलटवार|तलाक", low):
        return "👀"
    if re.search(r"\b(history|first time|record|silent film|secret|nobody|100%|crore|billion)\b|इतिहास|पहली बार|रिकॉर्ड", low):
        return "🤯"
    if pillar in ("masala", "sports", "breaking"):
        return "🔥"
    return "🔥" if pillar == "politics" else "👀"


def _extract_highlight_words(card_headline: str, language: str) -> list[str]:
    """Pick 1-2 short impactful phrases/words inside card_headline to render crimson-red."""
    if not card_headline:
        return []
    highlights: list[str] = []
    # 1. Currency / stat / big number phrase
    m_num = re.search(r"(₹\s?\d+(?:\.\d+)?\s*(?:Crore|Cr|Lakh|Billion|Million|करोड़|लाख)?|\d+(?:\.\d+)?\s*(?:Crore|Cr|Lakh|Billion|Million|Years?|%|करोड़|लाख|साल|रन|विकेट))", card_headline, re.IGNORECASE)
    if m_num:
        highlights.append(m_num.group(1).strip())
    # 2. High-emotion drama trigger phrase
    triggers = (
        r"\b(Breaks Silence|Dropped|Failed|Leaked|Exposed|Slams|Attacks|Removed|Banned|Shocking|"
        r"Viral|Comeback|Reunion|Controversy|Protests|Backlash|Hurt|History|First Look|Teaser|Trailer|"
        r"Box Office|Toilet|Crying|Trolled|Arrested|Verdict|Clash|Warns|Warning|Strikes|Massive)\b"
    ) if language == "en" else r"(विवादित सीन|चुप्पी तोड़ी|तोड़ी चुप्पी|इतिहास रचने|बड़ा फैसला|बॉक्स ऑफिस|वायरल वीडियो|वायरल|विवाद|ट्रोल|ब्रेकिंग|बैन|हंगामा|गिरफ्तार|टीज़र|ट्रेलर|चेतावनी|डायमंड प्ले बटन|खुलासा|धमाका|रिकॉर्ड|कमबैक|भड़के|पलटवार)"
    m_trig = re.search(triggers, card_headline, re.IGNORECASE)
    if m_trig and m_trig.group(1) not in highlights:
        highlights.append(m_trig.group(1).strip())
    # 3. Quoted title / name (avoid contractions like 'It's'!)
    for m_q in re.finditer(r"(?<!\w)[‘'\"“]([^’'\"”]{3,24})[’'\"”](?!\w|s\b|t\b|re\b|ll\b|ve\b)", card_headline):
        cand = m_q.group(1).strip()
        if cand and cand.lower() not in {"it", "the", "a", "an", "he", "she"} and cand not in highlights:
            highlights.append(cand)
            break
    # 4. Fallback: first 2 meaningful words
    if not highlights:
        words = [w.strip("‘’'\"“”,.:;!?") for w in card_headline.split() if len(w) > 2]
        if words:
            highlights.append(" ".join(words[:2]))
    return highlights[:2]


def _pick_bottom_highlight(bottom_text: str, language: str) -> str:
    if not bottom_text:
        return ""
    # Prefer stat/money/quoted payoff phrase
    m = re.search(r"(₹\s?\d+(?:\.\d+)?\s*(?:Crore|Cr|Lakh|करोड़|लाख)?|[‘'][^’']{3,32}[’']|\b\d+(?:\.\d+)?\s*(?:Crore|Lakh|Years?|%|करोड़|लाख|साल|रन)\b)", bottom_text, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    sents = _extract_sentences(bottom_text)
    target = sents[-1] if sents else bottom_text
    words = target.split()
    return " ".join(words[-4:]).strip(" .") if len(words) >= 4 else target.strip(" .")


def _detect_comparison_data(title: str, summary: str) -> dict[str, Any]:
    """Auto-detect VS / Day 1 vs Day 2 / Year vs Year / ₹ stat pairs for split-screen cards."""
    text = f"{title} {summary}"
    empty = {
        "is_comparison": False,
        "compare_left_label": "",
        "compare_left_stat": "",
        "compare_right_label": "",
        "compare_right_stat": "",
    }
    # Pattern 1: Day 1 ... Day 2 with ₹ amounts
    m_days = re.findall(r"(Day\s*\d)[^₹]{0,20}(₹\s?\d+(?:\.\d+)?\s*(?:Cr|Crore|Lakh)?)", text, re.IGNORECASE)
    if len(m_days) >= 2:
        return {
            "is_comparison": True,
            "compare_left_label": m_days[0][0].upper(),
            "compare_left_stat": m_days[0][1].strip(),
            "compare_right_label": m_days[1][0].upper(),
            "compare_right_stat": m_days[1][1].strip(),
        }
    # Pattern 1b (Hindi): पहले दिन / दिन 1 ... दूसरे दिन / दिन 2 with करोड़ / लाख / ₹ amounts
    m_hi_stats = re.findall(r"(?:₹\s*)?\d+(?:\.\d+)?\s*(?:करोड़|लाख)", text)
    if len(m_hi_stats) >= 2 and m_hi_stats[0] != m_hi_stats[1]:
        if re.search(r"पहले दिन|दिन\s*1|ओपनिंग", text) and re.search(r"दूसरे दिन|तीसरे दिन|दिन\s*[23]", text):
            return {
                "is_comparison": True,
                "compare_left_label": "दिन 1",
                "compare_left_stat": m_hi_stats[0].strip(),
                "compare_right_label": "अब तक" if "तीसरे" in text else "दिन 2",
                "compare_right_stat": m_hi_stats[1].strip(),
            }
        return {
            "is_comparison": True,
            "compare_left_label": "पहले",
            "compare_left_stat": m_hi_stats[0].strip(),
            "compare_right_label": "अब",
            "compare_right_stat": m_hi_stats[1].strip(),
        }
    # Pattern 2: X vs Y / X बनाम Y in headline
    m_vs = re.search(r"([A-Za-z0-9'\s]{2,18})\s+(?:vs\.?|versus|v/s)\s+([A-Za-z0-9'\s]{2,18})", title, re.IGNORECASE)
    if not m_vs and "बनाम" in title:
        hi_parts = title.split("बनाम", 1)
        left_hi = " ".join(hi_parts[0].split()[-2:])
        right_hi = " ".join(hi_parts[1].split()[:2])
        if left_hi and right_hi:
            return {
                "is_comparison": True,
                "compare_left_label": left_hi,
                "compare_left_stat": m_hi_stats[0].strip() if len(m_hi_stats) >= 1 else "",
                "compare_right_label": right_hi,
                "compare_right_stat": m_hi_stats[1].strip() if len(m_hi_stats) >= 2 else "",
            }
    if m_vs:
        left = " ".join(m_vs.group(1).split()[-2:]).upper()
        right = " ".join(m_vs.group(2).split()[:2]).upper()
        stats = re.findall(r"₹\s?\d+(?:\.\d+)?\s*(?:Cr|Crore|Lakh)?", text, re.IGNORECASE)
        return {
            "is_comparison": True,
            "compare_left_label": left,
            "compare_left_stat": stats[0].strip() if len(stats) >= 1 else "",
            "compare_right_label": right,
            "compare_right_stat": stats[1].strip() if len(stats) >= 2 else "",
        }
    # Pattern 3: Two distinct years like 2008 & 2026
    years = sorted(set(re.findall(r"\b(19\d{2}|20[0-2]\d)\b", text)))
    if len(years) >= 2 and int(years[-1]) - int(years[0]) >= 3:
        return {
            "is_comparison": True,
            "compare_left_label": years[0],
            "compare_left_stat": "THEN",
            "compare_right_label": years[-1],
            "compare_right_stat": "NOW",
        }
    # Pattern 4: Two distinct ₹ amounts
    stats = re.findall(r"₹\s?\d+(?:\.\d+)?\s*(?:Cr|Crore|Lakh)?", text, re.IGNORECASE)
    if len(stats) >= 2 and stats[0] != stats[1]:
        return {
            "is_comparison": True,
            "compare_left_label": "BEFORE",
            "compare_left_stat": stats[0].strip(),
            "compare_right_label": "NOW",
            "compare_right_stat": stats[1].strip(),
        }
    return empty


SHAYARI_BANK_HI = [
    ("शायरी • मिर्ज़ा ग़ालिब", "“हज़ारों ख़्वाहिशें ऐसी कि हर ख़्वाहिश पे दम निकले, बहुत निकले मेरे अरमान लेकिन फिर भी कम निकले।” — दीवान-ए-ग़ालिब"),
    ("शायरी • गुलज़ार", "“थोड़ा है थोड़े की ज़रूरत है, ज़िंदगी फिर भी यहाँ ख़ूबसूरत है।” — गुलज़ार"),
    ("शायरी • अल्लामा इक़बाल", "“ख़ुदी को कर बुलंद इतना कि हर तक़दीर से पहले, ख़ुदा बंदे से ख़ुद पूछे बता तेरी रज़ा क्या है।” — अल्लामा इक़बाल"),
    ("शायरी • राहत इंदौरी", "“बुलाती है मगर जाने का नहीं, ये दुनिया है इधर जाने का नहीं।” — राहत इंदौरी"),
    ("शायरी • फ़ैज़ अहमद फ़ैज़", "“दिल ना-उम्मीद तो नहीं नाकाम ही तो है, लम्बी है ग़म की शाम मगर शाम ही तो है।” — फ़ैज़ अहमद फ़ैज़"),
]

SHAYARI_BANK_EN = [
    ("SHAYARI • MIRZA GHALIB", "“Thousands of desires, each worth dying for; many were fulfilled, yet so many still remain.” — Diwan-e-Ghalib"),
    ("SHAYARI • GULZAR", "“Little we have, and little more we seek; yet life, in its quiet grace, remains deeply beautiful.” — Gulzar"),
    ("SHAYARI • ALLAMA IQBAL", "“Elevate yourself so high that before every decree, destiny itself asks what your wish may be.” — Allama Iqbal"),
    ("SHAYARI • RAHAT INDORI", "“The storm may call out loud, yet stand your ground; let courage speak louder than every passing crowd.” — Rahat Indori"),
    ("SHAYARI • FAIZ AHMAD FAIZ", "“The heart is not hopeless, only waiting to rise; long is the evening of trials, yet dawn always arrives.” — Faiz Ahmad Faiz"),
]


def _trim_words(text: str, max_chars: int) -> str:
    s = re.sub(r"\s+", " ", text or "").strip()
    if len(s) <= max_chars:
        return s
    cut = s[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:-—–")
    return (cut or s[:max_chars]).rstrip(" ,;:") + "..."


def _extract_sentences(text: str) -> list[str]:
    cleaned = re.sub(
        r"\s+(?:BBC|AajTak|Aaj Tak|NDTV|India Today|Navbharat Live|Live Hindustan|Times of India|The Hindu|The Times of India|Indian Express|Jagran|Prabhat Khabar)\b.*$",
        "",
        text,
    ).strip()
    parts = [s.strip() for s in re.split(r"(?<=[.।?!])\s+", cleaned) if len(s.strip()) > 12]
    return parts


def _deterministic_copy(story: dict[str, Any], language: str, brand_handle: str) -> dict[str, Any]:
    pillar = detect_pillar(story)
    theme = PILLAR_THEMES[pillar]
    clean = _clean_headline_for_split(str(story.get("title") or ""))

    # Build a complete, never-truncated card headline (Title Case for EN)
    card_headline_raw = _smart_trim_complete(clean, max_chars=128)
    card_headline = _to_smart_title_case(card_headline_raw) if language == "en" else card_headline_raw
    card_emoji = _pick_viral_emoji(f"{clean} {story.get('summary', '')}", pillar)
    highlight_words = _extract_highlight_words(card_headline, language=language)

    # Split into a punchy 2-part visual headline (used by breaking_spotlight, broadsheet & carousels)
    parts = re.split(r"[:;|—–]\s*", card_headline, maxsplit=1)
    if len(parts) == 2 and len(parts[0].split()) >= 2 and len(parts[1].split()) >= 2:
        top_raw, hi_raw = parts[0], _smart_trim_complete(parts[1], 88)
    else:
        words = card_headline.split()
        if len(words) <= 4:
            mid = max(1, len(words) // 2)
            top_raw = " ".join(words[:mid])
            hi_raw = " ".join(words[mid:]) or card_headline
        else:
            split_idx = max(3, int(len(words) * 0.50))
            top_raw = " ".join(words[:split_idx])
            hi_raw = " ".join(words[split_idx:])

    summary_raw = _clean_summary_text(str(story.get("summary") or ""))
    sentences = _extract_sentences(summary_raw) if summary_raw else []
    cleaned_sum = " ".join(sentences) if sentences else summary_raw
    if sentences:
        first_sent = _smart_trim_complete(sentences[0], max_chars=135)
        subheadline = first_sent
    else:
        subheadline = ""
    if not subheadline or subheadline.lower()[:28] == clean.lower()[:28]:
        if len(sentences) >= 2:
            subheadline = _smart_trim_complete(sentences[1], max_chars=135)
        else:
            subheadline = (
                "सोशल मीडिया पर इस खबर ने तहलका मचा दिया है — जानिए पूरा अपडेट!"
                if language == "hi"
                else "The Internet Is Reacting Fast — Here Is What Happened Next."
            )

    bottom_bar_text = _smart_trim_complete(subheadline, max_chars=148)
    if language == "en":
        bottom_bar_text = _to_smart_title_case(bottom_bar_text)
    bottom_highlight = _pick_bottom_highlight(bottom_bar_text, language=language)
    reel_hook_line = f"{_smart_trim_complete(card_headline, max_chars=74)} {card_emoji}".strip()
    comparison = _detect_comparison_data(clean, cleaned_sum)

    if len(sentences) >= 2:
        body_summary = _smart_trim_complete(" ".join(sentences[1:]), 235)
    elif sentences:
        body_summary = _smart_trim_complete(sentences[0], 235)
    else:
        body_summary = bottom_bar_text

    bullets = [_smart_trim_complete(s, 105) for s in sentences[:4]]
    while len(bullets) < 3:
        if language == "hi":
            defaults = [
                card_headline,
                f"मुख्य स्रोत: {story.get('primary_source', 'न्यूज़ डेस्क')}",
                "आगे की हर बड़ी अपडेट के लिए फॉलो करें।",
            ]
        else:
            defaults = [
                card_headline,
                f"Reported across {', '.join(story.get('sources', ['Leading Outlets'])[:2])}",
                "Fans & netizens are debating what happens next.",
            ]
        bullets.append(defaults[len(bullets) % len(defaults)])

    quote_match = re.search(r"[‘'“\"]([^’'”\"]{16,160})[’'”\"]", f"{clean}. {cleaned_sum}")
    quote_text = quote_match.group(1).strip() if quote_match else (subheadline or card_headline)
    quote_author = str(story.get("primary_source") or "ZENNEWS DESK").upper()
    quote_handle = f"{brand_handle}  •  {story.get('age_label') or ('ताज़ा अपडेट' if language == 'hi' else 'Trending Now')}"

    if language == "hi":
        kicker = theme["kicker_hi"]
        pillar_ctas = {
            "masala": "Hit या Flop? कमेंट में बताओ और दोस्त को भेजो 🔥",
            "drama": "गलती किसकी थी? सच बताओ कमेंट में 👀",
            "sports": "कौन जीतेगा? अपनी टीम कमेंट करो 🔥",
            "politics": "इस कदम पर आपकी क्या राय है? कमेंट में बताएं 👇",
            "finance": "आपकी जेब पर इसका क्या असर होगा? कमेंट करें!",
            "global": "दुनिया और भारत के लिए यह कितना बड़ा मोड़ है?",
            "breaking": "इस बड़ी खबर पर आपकी पहली प्रतिक्रिया क्या है? 😳",
            "viral": "ये अपने ग्रुप चैट में भेज दो 💀",
        }
        pillar_tags = {
            "masala": "#BollywoodMasala #FilmyGyan #HindiNews #TrendingIndia #BollywoodNews",
            "drama": "#ViralDrama #TrendingIndia #BiggBoss #SocialMediaBuzz #HindiNews",
            "sports": "#CricketIndia #IPL #ViratKohli #SportsNews #HindiNews",
            "politics": "#HindiNews #IndianPolitics #BreakingNews #IndiaNews #DelhiNews",
            "finance": "#BusinessNews #PersonalFinance #IndiaEconomy #HindiNews #MoneyUpdate",
            "global": "#WorldNews #Geopolitics #GlobalUpdate #HindiNews #IndiaGlobal",
            "breaking": "#BreakingNews #HindiNews #LatestNews #IndiaNews #TopStory",
            "viral": "#TrendingIndia #ViralNews #MemesIndia #HindiNews #DailyBuzz",
        }
        debate_cta = (
            "गलती किसकी थी? कमेंट में सच बताओ 👀"
            if re.search(r"विवाद|हंगामा|आलोचना|भड़के|पलटवार|ट्रोल", clean)
            else pillar_ctas.get(pillar, pillar_ctas["viral"])
        )
        tags = pillar_tags.get(pillar, pillar_tags["viral"])
        cap_body = _smart_trim_complete(cleaned_sum, 210) if cleaned_sum else bottom_bar_text
        if cap_body.lower()[:32] == card_headline.lower()[:32] and bottom_bar_text.lower()[:28] != card_headline.lower()[:28]:
            cap_body = bottom_bar_text
        caption = f"{card_headline} {card_emoji}\n\n{cap_body}\n\n💬 {debate_cta}\n\n📲 रोज़ाना मसाला, ट्रेंडिंग और बड़ी खबरों के लिए फॉलो करें {brand_handle}\n\n{tags}"
    else:
        kicker = theme["kicker_en"]
        pillar_ctas = {
            "masala": "Hit or Overhyped? Drop Your Take Below 🔥",
            "drama": "Who's Wrong Here? Send This To Your Group Chat 👀",
            "sports": "Clutch Moment Or Lucky Escape? Comment Below 🔥",
            "politics": "Fair Move Or Pure Drama? Drop Your Take 👇",
            "finance": "Smart Move Or Hidden Cost? Share Your View!",
            "global": "Major Shift Or Temporary Noise? Weigh In Below!",
            "breaking": "Your First Reaction To This? 😳",
            "viral": "Send This To A Friend Who Needs To See It 💀",
        }
        pillar_tags = {
            "masala": "#Bollywood #PopCulture #BollywoodNews #TrendingIndia #ZenNews",
            "drama": "#ViralNews #InternetDrama #TrendingNow #IndiaBuzz #ZenNews",
            "sports": "#Cricket #TeamIndia #CricketNews #SportsDrama #ZenNews",
            "politics": "#IndianPolitics #IndiaNews #BreakingNews #CurrentAffairs #ZenNews",
            "finance": "#IndiaFinance #MarketWatch #EconomyNews #PersonalFinance #ZenNews",
            "global": "#WorldNews #Geopolitics #GlobalAffairs #IndiaGlobal #ZenNews",
            "breaking": "#BreakingNews #IndiaNews #LatestUpdates #TopStory #ZenNews",
            "viral": "#TrendingIndia #ViralUpdate #PopCultureIndia #DailyBuzz #ZenNews",
        }
        debate_cta = (
            "Who's Right Here? Drop Your Take Below 👀"
            if re.search(r"\b(row|controversy|backlash|slams|attacks|critics)\b", clean.lower())
            else pillar_ctas.get(pillar, pillar_ctas["viral"])
        )
        tags = pillar_tags.get(pillar, pillar_tags["viral"])
        cap_body = _smart_trim_complete(cleaned_sum, 210) if cleaned_sum else bottom_bar_text
        if cap_body.lower()[:32] == card_headline.lower()[:32] and bottom_bar_text.lower()[:28] != card_headline.lower()[:28]:
            cap_body = bottom_bar_text
        caption = f"{card_headline} {card_emoji}\n\n{cap_body}\n\n💬 {debate_cta}\n\n📲 Follow {brand_handle} for daily masala, viral drama & breaking news.\n\n{tags}"

    char_subjects = {
        "masala": "dramatic editorial spotlight illustration of a glowing cinema red carpet marquee and cameras",
        "drama": "dramatic editorial illustration of a neon smartphone exploding with viral notifications and spotlights",
        "sports": "dramatic editorial illustration of a floodlit cricket stadium silhouette with golden confetti",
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

    from news_extractor import extract_search_keywords

    return {
        "pillar": pillar,
        "kicker": kicker,
        "card_headline": card_headline,
        "card_emoji": card_emoji,
        "highlight_words": highlight_words,
        "bottom_bar_text": bottom_bar_text,
        "bottom_highlight": bottom_highlight,
        "reel_hook_line": reel_hook_line,
        **comparison,
        "headline_top": top_raw.strip(),
        "headline_highlight": hi_raw.strip(),
        "subheadline": subheadline,
        "body_summary": body_summary,
        "bullets": bullets[:4],
        "carousel_slides": [
            {
                "tag": "क्या हुआ?" if language == "hi" else "WHAT HAPPENED",
                "headline": top_raw.strip() or card_headline,
                "body": _smart_trim_complete(sentences[0] if sentences else subheadline, 185),
            },
            {
                "tag": "बड़ी डिटेल" if language == "hi" else "KEY DETAILS",
                "headline": hi_raw.strip() or ("मुख्य विवरण" if language == "hi" else "Inside The Story"),
                "body": _smart_trim_complete(
                    sentences[1] if len(sentences) >= 2 else body_summary,
                    185,
                ),
            },
            {
                "tag": "3 ज़रूरी बातें" if language == "hi" else "3 KEY FACTS",
                "headline": "एक नज़र में पूरा सच" if language == "hi" else "Quick Breakdown",
                "points": bullets[:3],
            },
            {
                "tag": "आगे क्या होगा?" if language == "hi" else "WHAT'S NEXT",
                "headline": "सबसे बड़ा बयान" if language == "hi" else "The Big Takeaway",
                "body": _smart_trim_complete(
                    sentences[2] if len(sentences) >= 3 else (quote_text or subheadline),
                    175,
                ),
            },
        ],
        "quote_text": quote_text,
        "quote_author": quote_author,
        "quote_handle": quote_handle,
        "debate_cta": debate_cta,
        "poll_question": (
            {
                "masala": "ये Hit है या Overhyped?",
                "drama": "गलती असल में किसकी थी?",
                "sports": "कौन जीतेगा आज का मुकाबला?",
                "politics": "ये फैसला सही है या सिर्फ ड्रामा?",
                "finance": "इससे जेब को फायदा होगा या नुकसान?",
                "global": "क्या ये दुनिया के लिए बड़ा खतरा है?",
                "breaking": "आप इस खबर से कितना सहमत हो?",
                "viral": "ये क्रेज़ी था या ओवररिएक्शन?",
            }.get(pillar, "आपकी राय क्या है?")
            if language == "hi"
            else {
                "masala": "Hit Or Total Overhype?",
                "drama": "Who Was Actually Wrong Here?",
                "sports": "Clutch Move Or Lucky Escape?",
                "politics": "Fair Move Or Pure Drama?",
                "finance": "Smart Move Or Hidden Cost?",
                "global": "Major Shift Or Just Noise?",
                "breaking": "Is This The Right Call?",
                "viral": "Genius Or Way Too Much?",
            }.get(pillar, "What's Your Take?")
        ),
        "poll_option_a": (
            {
                "masala": "HIT 🔥", "drama": "सही किया 👀", "sports": "टीम इंडिया 🇮🇳",
                "politics": "सही कदम 👍", "finance": "फायदा 💰", "global": "बड़ा खतरा 🚨",
            }.get(pillar, "सहमत 👍")
            if language == "hi"
            else {
                "masala": "HIT 🔥", "drama": "JUSTIFIED 👀", "sports": "CLUTCH 🔥",
                "politics": "FAIR MOVE 👍", "finance": "SMART 💰", "global": "BIG SHIFT 🚨",
            }.get(pillar, "AGREE 👍")
        ),
        "poll_option_b": (
            {
                "masala": "OVERHYPED 💀", "drama": "गलत था ❌", "sports": "किस्मत से 😅",
                "politics": "सिर्फ ड्रामा 🎭", "finance": "नुकसान 📉", "global": "सिर्फ शोर 🤷",
            }.get(pillar, "असहमत ❌")
            if language == "hi"
            else {
                "masala": "OVERHYPED 💀", "drama": "WRONG ❌", "sports": "LUCKY 😅",
                "politics": "PURE DRAMA 🎭", "finance": "COSTLY 📉", "global": "JUST NOISE 🤷",
            }.get(pillar, "DISAGREE ❌")
        ),
        "caption": caption,
        "image_search_keywords": [extract_search_keywords(clean, max_words=5)],
        "character_prompt": char_prompt,
        "ai_provider": "editorial-fallback",
    }


SHAYARI_BOOK_FILE = Path(__file__).resolve().parent / "data" / "shayari_book_data.json"


def load_shayari_book_data(data_dir: Path | None = None) -> list[dict[str, Any]]:
    """Load pre-documented book & Shayari entries in sequential order."""
    path = (data_dir / "shayari_book_data.json") if data_dir else SHAYARI_BOOK_FILE
    if path.exists():
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(rows, list) and rows:
                return rows
        except Exception as exc:
            log.warning("Failed reading shayari_book_data.json: %s", exc)
    return []


def get_sequential_shayari(
    language: str,
    index: int = 0,
    data_dir: Path | None = None,
) -> tuple[str, str, dict[str, Any]]:
    """Return (label, text, entry_meta) for the given sequential daily index."""
    entries = load_shayari_book_data(data_dir)
    if entries:
        entry = entries[index % len(entries)]
        if language == "hi":
            label = str(entry.get("hi_label") or "शायरी • पुस्तक अंश")
            text = str(entry.get("hi_text") or "")
        else:
            label = str(entry.get("en_label") or "BOOK SHAYARI")
            text = str(entry.get("en_text") or "")
        return label, text, entry

    bank = SHAYARI_BANK_HI if language == "hi" else SHAYARI_BANK_EN
    sh_label, sh_text = bank[index % len(bank)]
    return sh_label, sh_text, {"id": (index % len(bank)) + 1, "author": "", "book": ""}


def enrich_brief_for_edition(
    brief: dict[str, Any],
    story: dict[str, Any],
    stories_pool: list[dict[str, Any]],
    language: str,
    cycle_index: int = 0,
    shayari_index: int | None = None,
    data_dir: Path | None = None,
    exclude_story_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Attach companion story, 1-line international brief, and famous Indian Shayari."""
    out = dict(brief)
    cur_id = str(story.get("story_id") or "")
    excluded = (exclude_story_ids or set()) | {cur_id}
    others = [s for s in stories_pool if str(s.get("story_id") or "") not in excluded]
    if not others:
        others = [s for s in stories_pool if str(s.get("story_id") or "") != cur_id]

    if others:
        companion = others[cycle_index % len(others)]
        comp_title = _clean_headline_for_split(str(companion.get("title") or ""))
        comp_sents = _extract_sentences(str(companion.get("summary") or ""))
        out.setdefault("second_headline", _trim_words(comp_title, 78))
        out.setdefault(
            "second_subheadline",
            f"{companion.get('primary_source', 'Desk')} • {companion.get('age_label', 'Today')}",
        )
        out.setdefault(
            "second_body_1",
            _trim_words(comp_sents[0] if comp_sents else comp_title, 145),
        )
        out.setdefault(
            "second_body_2",
            _trim_words(
                comp_sents[1]
                if len(comp_sents) > 1
                else f"Multi-outlet coverage from {', '.join(companion.get('sources', ['Top Outlets'])[:2])}.",
                145,
            ),
        )
        out.setdefault("second_image_url", str(companion.get("image_url") or ""))
        out.setdefault("second_story_title", str(companion.get("title") or ""))
    else:
        out.setdefault("second_headline", out.get("headline_highlight") or out.get("headline_top"))
        out.setdefault("second_subheadline", out.get("kicker"))
        out.setdefault("second_body_1", out.get("subheadline"))
        out.setdefault("second_body_2", out.get("debate_cta"))
        out.setdefault("second_image_url", "")

    # Pick a global story from the pool for the 1-line International slot
    global_story = next(
        (
            s
            for s in others
            if s.get("region") == "global"
            or detect_pillar(s) == "global"
            or "world" in str(s.get("primary_source", "")).lower()
        ),
        None,
    )
    if global_story:
        intl_line = _trim_words(_clean_headline_for_split(str(global_story.get("title") or "")), 98)
    elif language == "hi":
        intl_line = "वैश्विक व्यापार और कूटनीतिक मोर्चे पर आज अहम अंतरराष्ट्रीय बैठकें जारी।"
    else:
        intl_line = "Global trade & diplomatic talks headline key international developments today."
    out.setdefault("intl_one_liner", intl_line)

    sh_idx = shayari_index if shayari_index is not None else cycle_index
    sh_label, sh_text, sh_meta = get_sequential_shayari(language=language, index=sh_idx, data_dir=data_dir)
    out.setdefault("shayari_label", sh_label)
    out.setdefault("shayari_text", sh_text)
    out.setdefault("shayari_book", str(sh_meta.get("book") or ""))
    out.setdefault("shayari_author", str(sh_meta.get("author") or ""))
    return out


def generate_post_brief(story: dict[str, Any], language: str, settings: Settings) -> dict[str, Any]:
    """Generate punchy copy + art direction using Gemini -> Groq -> OpenRouter -> Pollinations -> Ollama -> Fallback."""
    prompt = _build_copy_prompt(story, language=language, brand_name=settings.brand_name)

    provider = ""
    ai_data = _call_gemini_copy(prompt, settings)
    if ai_data:
        used_m = ai_data.pop("_used_model", settings.gemini_text_model or "gemini-3.5-flash-lite")
        provider = f"gemini:{used_m}"

    if not ai_data:
        ai_data = _call_groq_copy(prompt, settings)
        if ai_data:
            provider = f"groq:{settings.groq_model}"

    if not ai_data:
        ai_data = _call_openrouter_copy(prompt, settings)
        if ai_data:
            provider = f"openrouter:{getattr(settings, 'openrouter_model', 'openrouter/free')}"

    if not ai_data:
        ai_data = _call_pollinations_copy(prompt, settings)
        if ai_data:
            provider = f"pollinations:{getattr(settings, 'pollinations_text_model', 'openai')}"

    if not ai_data:
        ai_data = _call_ollama_copy(prompt, settings)
        if ai_data:
            provider = f"ollama:{getattr(settings, 'ollama_model', 'qwen2.5:7b')}"

    fallback = _deterministic_copy(story, language=language, brand_handle=settings.brand_handle)
    if not ai_data:
        return fallback

    merged = {**fallback, **{k: v for k, v in ai_data.items() if v not in (None, "", [])}}
    # Normalize highlight_words (list) and bottom_highlight (str) across varied LLM outputs
    if isinstance(merged.get("highlight_words"), str):
        merged["highlight_words"] = [merged["highlight_words"]]
    if isinstance(merged.get("bottom_highlight"), list):
        bh_list = [str(x).strip() for x in merged["bottom_highlight"] if str(x).strip()]
        merged["bottom_highlight"] = bh_list[0] if bh_list else ""
    if merged.get("pillar") not in PILLAR_THEMES:
        merged["pillar"] = fallback["pillar"]
    merged["ai_provider"] = provider
    return merged


def _image_url_key(url: str) -> str:
    from news_extractor import _image_dedup_key

    return _image_dedup_key(url)


def _flat_gray_pixels(gray: Image.Image) -> list[int]:
    if hasattr(gray, "get_flattened_data"):
        return list(gray.get_flattened_data())
    return list(gray.getdata())


def _compute_dhash(img: Image.Image) -> str:
    gray = img.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    pixels = _flat_gray_pixels(gray)
    bits = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
    return f"{bits:016x}"


def _compute_ahash(img: Image.Image) -> str:
    gray = img.convert("L").resize((8, 8), Image.Resampling.BILINEAR)
    pixels = _flat_gray_pixels(gray)
    avg = sum(pixels) / max(len(pixels), 1)
    bits = 0
    for p in pixels:
        bits = (bits << 1) | (1 if p > avg else 0)
    return f"{bits:016x}"


def _compute_center_dhash(img: Image.Image, frac: float = 0.76) -> str:
    w, h = img.size
    cw, ch = max(9, int(w * frac)), max(8, int(h * frac))
    left, top = max(0, (w - cw) // 2), max(0, (h - ch) // 2)
    return _compute_dhash(img.crop((left, top, left + cw, top + ch)))


def _compute_luma12_b64(img: Image.Image) -> str:
    gray = img.convert("L").resize((12, 12), Image.Resampling.BILINEAR)
    return base64.b64encode(bytes(_flat_gray_pixels(gray))).decode("ascii")


def _compute_orb_signature(img: Image.Image) -> tuple[Any, Any] | None:
    """Compute in-memory ORB keypoints/descriptors to catch split-collages, zooms & corner logos."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return None
    try:
        gray = np.asarray(img.convert("L"), dtype=np.uint8)
        h, w = gray.shape[:2]
        scale = 480.0 / max(w, h, 1)
        if scale < 1.0:
            gray = cv2.resize(gray, (max(16, int(w * scale)), max(16, int(h * scale))))
        orb = cv2.ORB_create(nfeatures=600)
        kp, des = orb.detectAndCompute(gray, None)
        if des is None or len(kp) < 8:
            return None
        pts = np.float32([p.pt for p in kp])
        return (pts, des)
    except Exception:
        return None


def _orb_ransac_inliers(sig_a: Any, sig_b: Any) -> tuple[int, int]:
    """Return (good_matches, ransac_inliers) between two in-memory ORB signatures."""
    if not sig_a or not sig_b:
        return (0, 0)
    try:
        import cv2
        import numpy as np
    except Exception:
        return (0, 0)
    try:
        pts1, des1 = sig_a
        pts2, des2 = sig_b
        if des1 is None or des2 is None or len(pts1) < 8 or len(pts2) < 8:
            return (0, 0)
        matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        matches = matcher.knnMatch(des1, des2, k=2)
        good = [m for pair in matches if len(pair) == 2 for m, n in [pair] if m.distance < 0.75 * n.distance]
        if len(good) < 12:
            return (len(good), 0)
        src = np.float32([pts1[m.queryIdx] for m in good]).reshape(-1, 1, 2)
        dst = np.float32([pts2[m.trainIdx] for m in good]).reshape(-1, 1, 2)
        _, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
        inliers = int(mask.ravel().sum()) if mask is not None else 0
        return (len(good), inliers)
    except Exception:
        return (0, 0)


def _luma12_corr(b64_a: str, b64_b: str) -> float:
    if not b64_a or not b64_b:
        return 0.0
    try:
        raw_a = base64.b64decode(b64_a)
        raw_b = base64.b64decode(b64_b)
    except Exception:
        return 0.0
    if len(raw_a) != len(raw_b) or len(raw_a) < 16:
        return 0.0
    n = len(raw_a)
    ma = sum(raw_a) / n
    mb = sum(raw_b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(raw_a, raw_b))
    da = sum((x - ma) ** 2 for x in raw_a) ** 0.5
    db = sum((y - mb) ** 2 for y in raw_b) ** 0.5
    if da * db <= 1e-6:
        return 0.0
    return num / (da * db)


def _dhash_distance(h1: str, h2: str) -> int:
    if not h1 or not h2 or len(h1) != len(h2):
        return 64
    try:
        return (int(h1, 16) ^ int(h2, 16)).bit_count()
    except ValueError:
        return 64


def _is_image_fingerprint_duplicate(
    cand: dict[str, Any],
    used_fingerprints: list[dict[str, Any]],
) -> bool:
    """Return True if candidate matches any prior photo by URL, SHA, hash, luma, or ORB+RANSAC geometry."""
    c_url = cand.get("url_key") or ""
    c_sha = cand.get("sha256") or ""
    c_dhash = cand.get("dhash") or ""
    c_ahash = cand.get("ahash") or ""
    c_cdhash = cand.get("cdhash") or ""
    c_luma = cand.get("luma12") or ""
    c_orb = cand.get("_orb_sig")
    for prev in used_fingerprints:
        if c_url and prev.get("url_key") and c_url == prev["url_key"]:
            return True
        if c_sha and prev.get("sha256") and c_sha == prev["sha256"]:
            return True
        dd = _dhash_distance(c_dhash, prev.get("dhash") or "") if c_dhash and prev.get("dhash") else 64
        aa = _dhash_distance(c_ahash, prev.get("ahash") or "") if c_ahash and prev.get("ahash") else 64
        cc = _dhash_distance(c_cdhash, prev.get("cdhash") or "") if c_cdhash and prev.get("cdhash") else 64
        if dd <= 12 or cc <= 10:
            return True
        if aa <= 8 and dd <= 18:
            return True
        if c_luma and prev.get("luma12"):
            corr = _luma12_corr(c_luma, prev["luma12"])
            if corr >= 0.72:
                return True
            if corr >= 0.64 and (dd <= 18 or aa <= 10):
                return True
        if c_orb is not None and prev.get("_orb_sig") is not None:
            good, inliers = _orb_ransac_inliers(c_orb, prev["_orb_sig"])
            if inliers >= 14 and good >= 16:
                return True
    return False


def download_validated_image(url: str, timeout: float = 12.0) -> dict[str, str] | None:
    """Download remote news photo, validate dimensions/aspect via Pillow, and compute hashes."""
    if not url:
        return None
    header_variants = (
        {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
            "Accept": "image/webp,image/png,image/jpeg,*/*;q=0.8",
            "Referer": url,
        },
        {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
            "Accept": "image/webp,image/png,image/jpeg,*/*;q=0.8",
        },
    )
    for hdrs in header_variants:
        try:
            resp = requests.get(url, headers=hdrs, timeout=timeout, allow_redirects=True)
            if resp.status_code != 200 or len(resp.content) < 4000:
                continue
            ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
            raw = resp.content
            if not ctype.startswith("image/"):
                if raw[:3] == b"\xff\xd8\xff":
                    ctype = "image/jpeg"
                elif raw[:8] == b"\x89PNG\r\n\x1a\n":
                    ctype = "image/png"
                elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
                    ctype = "image/webp"
                else:
                    continue
            if ctype == "image/svg+xml":
                continue

            with Image.open(io.BytesIO(raw)) as im:
                w, h = im.size
                if w < 320 or h < 220:
                    continue
                ratio = w / max(h, 1)
                if ratio < 0.35 or ratio > 3.2:
                    continue
                dhash = _compute_dhash(im)
                ahash = _compute_ahash(im)
                cdhash = _compute_center_dhash(im)
                luma12 = _compute_luma12_b64(im)
                orb_sig = _compute_orb_signature(im)

            sha = hashlib.sha256(raw).hexdigest()
            b64 = base64.b64encode(raw).decode("ascii")
            return {
                "url": url,
                "url_key": _image_url_key(url),
                "sha256": sha,
                "dhash": dhash,
                "ahash": ahash,
                "cdhash": cdhash,
                "luma12": luma12,
                "_orb_sig": orb_sig,
                "data_uri": f"data:{ctype};base64,{b64}",
            }
        except Exception as exc:
            log.warning("Could not download story image %s: %s", url[:80], exc)
    return None


def download_image_as_data_uri(url: str, timeout: float = 12.0) -> str:
    """Download remote news photo so Playwright renders cleanly with zero CORS/hotlink issues."""
    res = download_validated_image(url, timeout=timeout)
    return res["data_uri"] if res else ""


def resolve_distinct_images(
    story: dict[str, Any],
    brief: dict[str, Any],
    stories_pool: list[dict[str, Any]],
    max_photos: int = 2,
    char_uri: str = "",
    used_fingerprints: list[dict[str, str]] | None = None,
    prefer_companion_for_second: bool = False,
    language: str = "en",
    resolved_meta: list[dict[str, str]] | None = None,
) -> list[str]:
    """Return up to `max_photos` strictly unique real photos (zero URL/SHA/dHash reuse)."""
    from news_extractor import extract_search_keywords, search_web_images

    del char_uri  # Never use dummy / AI-generated character images
    del stories_pool  # Never borrow unrelated pool photos for the lead story

    target = max(1, int(max_photos))
    blocked_fps: list[dict[str, str]] = list(used_fingerprints or [])
    tried_keys: set[str] = set()

    def _try_candidates(urls: list[str], picked_fps: list[dict[str, str]], limit: int) -> list[dict[str, str]]:
        for u in urls:
            if len(picked_fps) >= limit:
                break
            su = str(u or "").strip()
            if not su:
                continue
            uk = _image_url_key(su)
            if uk in tried_keys:
                continue
            tried_keys.add(uk)
            if any(uk and uk == fp.get("url_key") for fp in blocked_fps):
                continue
            dl = download_validated_image(su)
            if not dl:
                continue
            if _is_image_fingerprint_duplicate(dl, [*blocked_fps, *picked_fps]):
                continue
            picked_fps.append(dl)
        return picked_fps

    # 1. Story's own extracted RSS + multi-source article images
    story_urls: list[str] = []
    for u in [story.get("image_url"), *(story.get("image_candidates") or [])]:
        su = str(u or "").strip()
        if su and su not in story_urls:
            story_urls.append(su)

    chosen: list[dict[str, str]] = []
    _try_candidates(story_urls, chosen, limit=target)

    # 2. If fewer than `target` distinct real photos, search internet by story keywords
    if len(chosen) < target:
        ai_kws = [str(k).strip() for k in (brief.get("image_search_keywords") or []) if str(k).strip()]
        title_str = str(story.get("title") or "")
        extra_kws = [*ai_kws, extract_search_keywords(title_str, max_words=5)]
        web_urls = search_web_images(
            title_str,
            max_images=max(12, target * 5),
            extra_queries=extra_kws,
            language=language,
        )
        _try_candidates(web_urls, chosen, limit=target)

    # 3. For Morning broadsheet's companion column, strictly resolve a photo belonging to the second story
    if prefer_companion_for_second and len(chosen) >= 1:
        comp_chosen: list[dict[str, str]] = []
        comp_urls = [str(brief.get("second_image_url") or "")] if brief.get("second_image_url") else []
        comp_title = str(brief.get("second_story_title") or brief.get("second_headline") or "")
        for u in comp_urls:
            uk = _image_url_key(u)
            if not uk or any(uk == fp.get("url_key") for fp in [*blocked_fps, chosen[0]]):
                continue
            dl = download_validated_image(u)
            if dl and not _is_image_fingerprint_duplicate(dl, [*blocked_fps, chosen[0]]):
                comp_chosen.append(dl)
                break
        if not comp_chosen and comp_title:
            for u in search_web_images(comp_title, max_images=8, language=language):
                uk = _image_url_key(u)
                if not uk or any(uk == fp.get("url_key") for fp in [*blocked_fps, chosen[0]]):
                    continue
                dl = download_validated_image(u)
                if dl and not _is_image_fingerprint_duplicate(dl, [*blocked_fps, chosen[0]]):
                    comp_chosen.append(dl)
                    break
        if comp_chosen:
            if len(chosen) >= 2:
                chosen[1] = comp_chosen[0]
            else:
                chosen.append(comp_chosen[0])
        elif len(chosen) >= 2:
            # Never masquerade the lead story's 2nd photo as the companion story's photo
            chosen = chosen[:1]

    if resolved_meta is not None:
        for item in chosen:
            resolved_meta.append(
                {
                    "url": item["url"],
                    "url_key": item["url_key"],
                    "sha256": item["sha256"],
                    "dhash": item["dhash"],
                    "ahash": item["ahash"],
                    "cdhash": item["cdhash"],
                    "luma12": item["luma12"],
                }
            )

    return [item["data_uri"] for item in chosen]


def resolve_two_distinct_images(
    story: dict[str, Any],
    brief: dict[str, Any],
    stories_pool: list[dict[str, Any]],
    char_uri: str = "",
    used_fingerprints: list[dict[str, str]] | None = None,
    prefer_companion_for_second: bool = False,
    language: str = "en",
    resolved_meta: list[dict[str, str]] | None = None,
) -> tuple[str, str]:
    """Return (primary_uri, distinct_secondary_uri) using ONLY real extracted & keyword-searched photos."""
    uris = resolve_distinct_images(
        story=story,
        brief=brief,
        stories_pool=stories_pool,
        max_photos=2,
        char_uri=char_uri,
        used_fingerprints=used_fingerprints,
        prefer_companion_for_second=prefer_companion_for_second,
        language=language,
        resolved_meta=resolved_meta,
    )
    return (uris[0] if len(uris) >= 1 else ""), (uris[1] if len(uris) >= 2 else "")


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
    global _gemini_cooldown_until
    if not settings.gemini_api_key or not settings.gemini_image_model or time.monotonic() < _gemini_cooldown_until:
        return None
    try:
        client = _build_gemini_client(settings.gemini_api_key, timeout_ms=25_000)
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
        if _is_transient_gemini_overload(exc):
            _gemini_cooldown_until = time.monotonic() + 120.0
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
