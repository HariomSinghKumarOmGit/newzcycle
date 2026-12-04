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
    return m.group(0) if m else s


def _build_copy_prompt(story: dict[str, Any], language: str, brand_name: str) -> str:
    lang_name = "Hindi (Devanagari script only, natural punchy newsroom Hindi)" if language == "hi" else "English (crisp editorial Indian/Global news English)"
    facts = story.get("multi_source_facts") or []
    facts_block = ("\nMulti-source reporting:\n- " + "\n- ".join(facts[:5])) if facts else ""
    return (
        f"You are the Lead Visual Editor & Viral News Copywriter for '{brand_name}'.\n"
        f"Convert this news story into an ultra-high-engagement Instagram 9:16 post, Carousel & Reel copy in {lang_name}.\n\n"
        f"Title: {story.get('title', '')}\n"
        f"Summary: {story.get('summary', '')}\n"
        f"Sources: {', '.join(story.get('sources', [])[:5])}\n"
        f"Tags: {', '.join(story.get('psychology_tags', []))}"
        f"{facts_block}\n\n"
        "Return ONLY valid JSON with these exact keys:\n"
        "{\n"
        '  "pillar": "politics" | "finance" | "global" | "breaking" | "viral",\n'
        '  "kicker": "2-3 word uppercase/punchy badge in target language",\n'
        '  "headline_top": "3-5 impactful words (top title lines)",\n'
        '  "headline_highlight": "2-4 punchy payoff words (highlighted accent)",\n'
        '  "subheadline": "1 crisp context sentence under 16 words in target language",\n'
        '  "bullets": ["3 to 4 crisp bullet takeaways under 12 words each in target language for carousel slides"],\n'
        '  "quote_text": "1 sharp verbatim or editorialized statement under 28 words for Tweet card",\n'
        '  "quote_author": "Key speaker or source name",\n'
        '  "quote_handle": "@handle • short role in target language",\n'
        '  "debate_cta": "Short sharp comment question under 10 words in target language",\n'
        '  "caption": "2-3 sentence engaging Instagram caption in target language + 5 relevant hashtags",\n'
        '  "image_search_keywords": ["3-5 word English search query naming key person/place/topic for real news photo", "alternative 3-5 word English search query for second distinct photo"],\n'
        '  "character_prompt": "Detailed 1-sentence English image prompt for a stylized editorial dark-studio foreground character or symbolic illustration matching this story (dramatic rim lighting, solid pitch black background #07090e, magazine illustration style, no text)"\n'
        "}\n"
    )


def _call_gemini_copy(prompt: str, settings: Settings) -> dict[str, Any] | None:
    global _gemini_cooldown_until
    if not settings.gemini_api_key or time.monotonic() < _gemini_cooldown_until:
        return None
    try:
        client = _build_gemini_client(settings.gemini_api_key, timeout_ms=45_000)
        interaction = client.interactions.create(
            model=settings.gemini_text_model or "gemini-3.8-flash",
            input=prompt,
        )
        raw = interaction.output_text or ""
        parsed = json.loads(_strip_json_fences(raw))
        if isinstance(parsed, dict) and parsed.get("headline_top"):
            return parsed
    except Exception as exc:
        if _is_transient_gemini_overload(exc):
            _gemini_cooldown_until = time.monotonic() + 120.0
            log.warning("Gemini overloaded (503/429); cooling down 120s and falling back immediately: %s", exc)
        else:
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
    t = re.sub(
        r"\s*[-|]\s*(?:Times of India|The Times of India|Indian Express|The Indian Express|NDTV|Aaj Tak|BBC.*|Hindustan Times|Live Hindustan|Amar Ujala|Dainik Jagran|News18|India TV(?:\s+Hindi)?|The Hindu|Mint|Business Standard|Moneycontrol|Decrypt|CoinDesk|Al Jazeera|Reuters|AP News).*$",
        "",
        t,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", t).strip()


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

    # Split into a punchy 2-part visual headline without cutting off mid-sentence
    parts = re.split(r"[:;|—–]\s*", clean, maxsplit=1)
    if len(parts) == 2 and len(parts[0].split()) >= 2 and len(parts[1].split()) >= 2:
        top_raw, hi_raw = parts[0], _trim_words(parts[1], 88)
    else:
        words = clean.split()
        if len(words) <= 4:
            mid = max(1, len(words) // 2)
            top_raw = " ".join(words[:mid])
            hi_raw = " ".join(words[mid:]) or clean
        else:
            if len(clean) > 145:
                capped = _trim_words(clean, 145).split()
            else:
                capped = words
            split_idx = max(3, int(len(capped) * 0.52))
            top_raw = " ".join(capped[:split_idx])
            hi_raw = " ".join(capped[split_idx:])

    summary = str(story.get("summary") or "").strip()
    sentences = _extract_sentences(summary) if summary else []
    cleaned_sum = " ".join(sentences) if sentences else summary
    if sentences:
        first_sent = sentences[0]
        sub_words = first_sent.split()[:15]
        subheadline = " ".join(sub_words) + ("..." if len(first_sent.split()) > 15 else "")
    else:
        subheadline = ""
    if not subheadline or subheadline.lower() == clean.lower()[: len(subheadline)]:
        subheadline = (
            f"{story.get('primary_source', 'News')} विश्लेषण • पूरा अपडेट"
            if language == "hi"
            else f"Verified multi-outlet report • {', '.join(story.get('sources', ['Top Outlets'])[:2])}"
        )

    # Avoid repeating the exact same opening sentence in broadsheet subheadline + body
    if len(sentences) >= 2:
        body_summary = _trim_words(" ".join(sentences[1:]), 235)
    elif sentences:
        body_summary = _trim_words(sentences[0], 235)
    else:
        body_summary = subheadline

    bullets = sentences[:4]
    while len(bullets) < 3:
        if language == "hi":
            defaults = [
                clean,
                f"मुख्य स्रोत: {story.get('primary_source', 'न्यूज़ डेस्क')}",
                "आगे के घटनाक्रम और विशेषज्ञ विश्लेषण पर नज़र।",
            ]
        else:
            defaults = [
                clean,
                f"Reported across {', '.join(story.get('sources', ['Leading Outlets'])[:2])}",
                "Key policy and public impact developments expected next.",
            ]
        bullets.append(defaults[len(bullets) % len(defaults)])

    quote_match = re.search(r"[‘'“\"]([^’'”\"]{16,160})[’'”\"]", f"{clean}. {cleaned_sum}")
    quote_text = quote_match.group(1).strip() if quote_match else (subheadline or clean)
    quote_author = str(story.get("primary_source") or "ZENNEWS DESK").upper()
    quote_handle = f"{brand_handle}  •  {story.get('age_label') or ('ताज़ा अपडेट' if language == 'hi' else 'Verified Report')}"

    if language == "hi":
        kicker = theme["kicker_hi"]
        pillar_ctas = {
            "politics": "इस सियासी कदम पर आपकी क्या राय है? कमेंट में बताएं!",
            "finance": "क्या इसका सीधा असर आपकी जेब पर पड़ेगा? कमेंट करें!",
            "global": "भारत और दुनिया के लिए यह कितना बड़ा मोड़ है?",
            "breaking": "इस बड़ी खबर पर आपकी पहली प्रतिक्रिया क्या है?",
            "viral": "क्या आप इस बात से सहमत हैं? अपनी राय लिखें!",
        }
        pillar_tags = {
            "politics": "#HindiNews #IndianPolitics #BreakingNews #UPNews #DelhiNews",
            "finance": "#BusinessNews #PersonalFinance #IndiaEconomy #HindiNews #MoneyUpdate",
            "global": "#WorldNews #Geopolitics #GlobalUpdate #HindiNews #IndiaGlobal",
            "breaking": "#BreakingNews #HindiNews #LatestNews #IndiaNews #TopStory",
            "viral": "#TrendingIndia #ViralNews #HindiNews #DailyUpdate #India",
        }
        debate_cta = pillar_ctas.get(pillar, pillar_ctas["viral"])
        tags = pillar_tags.get(pillar, pillar_tags["viral"])
        cap_summary = cleaned_sum[:220].rstrip(" ,;:") + ("." if cleaned_sum and not cleaned_sum[:220].endswith((".", "।")) else "") if summary else subheadline
        caption = f"{clean}\n\n{cap_summary}\n\n💬 {debate_cta}\n\n📲 रोज़ाना तेज़ और बेबाक खबरों के लिए फॉलो करें {brand_handle}\n\n{tags}"
    else:
        kicker = theme["kicker_en"]
        pillar_ctas = {
            "politics": "Fair move or political drama? Drop your take!",
            "finance": "Smart reform or hidden cost? Share your view!",
            "global": "Major shift or temporary noise? Weigh in below!",
            "breaking": "What's your immediate reaction to this update?",
            "viral": "Do you agree with this? Let's hear it below!",
        }
        pillar_tags = {
            "politics": "#IndianPolitics #IndiaNews #BreakingNews #CurrentAffairs #ZenNews",
            "finance": "#IndiaFinance #MarketWatch #EconomyNews #PersonalFinance #ZenNews",
            "global": "#WorldNews #Geopolitics #GlobalAffairs #IndiaGlobal #ZenNews",
            "breaking": "#BreakingNews #IndiaNews #LatestUpdates #TopStory #ZenNews",
            "viral": "#TrendingIndia #IndiaNews #DailyBrief #ViralUpdate #ZenNews",
        }
        debate_cta = pillar_ctas.get(pillar, pillar_ctas["viral"])
        tags = pillar_tags.get(pillar, pillar_tags["viral"])
        cap_summary = cleaned_sum[:220].rstrip(" ,;:") + ("." if cleaned_sum and not cleaned_sum[:220].endswith(".") else "") if summary else subheadline
        caption = f"{clean}\n\n{cap_summary}\n\n💬 {debate_cta}\n\n📲 Follow {brand_handle} for daily unfiltered news.\n\n{tags}"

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

    from news_extractor import extract_search_keywords

    return {
        "pillar": pillar,
        "kicker": kicker,
        "headline_top": top_raw.strip(),
        "headline_highlight": hi_raw.strip(),
        "subheadline": subheadline,
        "body_summary": body_summary,
        "bullets": bullets[:4],
        "quote_text": quote_text,
        "quote_author": quote_author,
        "quote_handle": quote_handle,
        "debate_cta": debate_cta,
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


def _image_url_key(url: str) -> str:
    from news_extractor import _image_dedup_key

    return _image_dedup_key(url)


def _compute_dhash(img: Image.Image) -> str:
    gray = img.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    pixels = list(gray.getdata())
    bits = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
    return f"{bits:016x}"


def _dhash_distance(h1: str, h2: str) -> int:
    if not h1 or not h2 or len(h1) != len(h2):
        return 64
    try:
        return (int(h1, 16) ^ int(h2, 16)).bit_count()
    except ValueError:
        return 64


def _is_image_fingerprint_duplicate(
    cand: dict[str, str],
    used_fingerprints: list[dict[str, str]],
) -> bool:
    c_url = cand.get("url_key") or ""
    c_sha = cand.get("sha256") or ""
    c_dhash = cand.get("dhash") or ""
    for prev in used_fingerprints:
        if c_url and prev.get("url_key") and c_url == prev["url_key"]:
            return True
        if c_sha and prev.get("sha256") and c_sha == prev["sha256"]:
            return True
        if c_dhash and prev.get("dhash") and _dhash_distance(c_dhash, prev["dhash"]) <= 6:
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

            sha = hashlib.sha256(raw).hexdigest()
            b64 = base64.b64encode(raw).decode("ascii")
            return {
                "url": url,
                "url_key": _image_url_key(url),
                "sha256": sha,
                "dhash": dhash,
                "data_uri": f"data:{ctype};base64,{b64}",
            }
        except Exception as exc:
            log.warning("Could not download story image %s: %s", url[:80], exc)
    return None


def download_image_as_data_uri(url: str, timeout: float = 12.0) -> str:
    """Download remote news photo so Playwright renders cleanly with zero CORS/hotlink issues."""
    res = download_validated_image(url, timeout=timeout)
    return res["data_uri"] if res else ""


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
    from news_extractor import extract_search_keywords, search_web_images

    del char_uri  # Never use dummy / AI-generated character images
    del stories_pool  # Never borrow unrelated pool photos for the lead story

    blocked_fps: list[dict[str, str]] = list(used_fingerprints or [])
    tried_keys: set[str] = set()

    def _try_candidates(urls: list[str], picked_fps: list[dict[str, str]], limit: int = 2) -> list[dict[str, str]]:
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
    _try_candidates(story_urls, chosen, limit=2)

    # 2. If fewer than 2 distinct real photos, search internet by story keywords
    if len(chosen) < 2:
        ai_kws = [str(k).strip() for k in (brief.get("image_search_keywords") or []) if str(k).strip()]
        title_str = str(story.get("title") or "")
        extra_kws = [*ai_kws, extract_search_keywords(title_str, max_words=5)]
        web_urls = search_web_images(
            title_str,
            max_images=12,
            extra_queries=extra_kws,
            language=language,
        )
        _try_candidates(web_urls, chosen, limit=2)

    # 3. For Morning broadsheet's companion column, optionally resolve a distinct photo for the second story
    if prefer_companion_for_second and len(chosen) >= 1 and brief.get("second_image_url"):
        comp_chosen: list[dict[str, str]] = []
        comp_urls = [str(brief.get("second_image_url") or "")]
        comp_title = str(brief.get("second_story_title") or brief.get("second_headline") or "")
        # Temporarily check against blocked + chosen[0]
        for u in comp_urls:
            uk = _image_url_key(u)
            if not uk or any(uk == fp.get("url_key") for fp in [*blocked_fps, chosen[0]]):
                continue
            dl = download_validated_image(u)
            if dl and not _is_image_fingerprint_duplicate(dl, [*blocked_fps, chosen[0]]):
                comp_chosen.append(dl)
                break
        if not comp_chosen and comp_title:
            for u in search_web_images(comp_title, max_images=6, language=language):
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

    if resolved_meta is not None:
        for item in chosen:
            resolved_meta.append(
                {
                    "url": item["url"],
                    "url_key": item["url_key"],
                    "sha256": item["sha256"],
                    "dhash": item["dhash"],
                }
            )

    img1_uri = chosen[0]["data_uri"] if len(chosen) >= 1 else ""
    img2_uri = chosen[1]["data_uri"] if len(chosen) >= 2 else ""
    return img1_uri, img2_uri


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
