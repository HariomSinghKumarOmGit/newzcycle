"""Module 1: News Intelligence Engine — 48h Deduplication, Categorization, Scoring & Verification Gate."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

CATEGORIES: dict[str, list[str]] = {
    "indian_politics": [
        "modi", "rahul", "bjp", "congress", "parliament", "lok sabha", "rajya sabha",
        "election", "ec", "supreme court", "cabinet", "pmo", "minister", "bill", "ordinance",
        "भाजपा", "कांग्रेस", "मोदी", "राहुल", "संसद", "चुनाव", "सुप्रीम कोर्ट", "मंत्रिमंडल",
    ],
    "state_politics": [
        "up ", "uttar pradesh", "yogi", "delhi", "kejriwal", "haryana", "bihar", "nitish",
        "maharashtra", "bengal", "mamata", "cm ", "chief minister", "vidhan sabha",
        "यूपी", "उत्तर प्रदेश", "योगी", "दिल्ली", "हरियाणा", "बिहार", "मुख्यमंत्री", "विधानसभा",
    ],
    "geopolitics": [
        "us ", "usa", "china", "russia", "ukraine", "israel", "iran", "pakistan", "un ",
        "nato", "g7", "g20", "brics", "tariff", "sanction", "diplomacy", "border", "trump",
        "अमेरिका", "चीन", "रूस", "पाकिस्तान", "यूक्रेन", "इजरायल", "विदेश", "ट्रंप",
    ],
    "finance": [
        "rbi", "repo rate", "inflation", "gdp", "sensex", "nifty", "sebi", "rupee", "tax",
        "gst", "budget", "bond", "gold", "silver", "bank", "emi", "loan", "interest rate",
        "आरबीआई", "रेपो रेट", "महंगाई", "जीडीपी", "सेंसेक्स", "निफ्टी", "बजट", "जीएसटी", "रुपया",
    ],
    "fintech": [
        "upi", "npci", "paytm", "phonepe", "gpay", "razorpay", "crypto", "cbdc", "digital rupee",
        "fintech", "neobank", "kyc", "payment", "यूपीआई", "पेटीएम", "फिनटेक", "डिजिटल",
    ],
    "business": [
        "tata", "reliance", "adani", "ambani", "infosys", "wipro", "ipo", "merger", "acquisition",
        "startup", "funding", "layoff", "revenue", "profit", "quarterly", "apple", "tesla",
        "टाटा", "रिलायंस", "अडानी", "अंबानी", "आईपीओ", "स्टार्टअप", "कंपनी",
    ],
    "technology": [
        "ai ", "artificial intelligence", "openai", "google", "meta", "microsoft", "apple",
        "isro", "space", "5g", "6g", "semiconductor", "chip", "cyber", "iphone", "android",
        "एआई", "इसरो", "अंतरिक्ष", "चिप", "साइबर", "टेक",
    ],
    "national_news": [
        "india", "railway", "metro", "highway", "weather", "monsoon", "imd", "army", "defence",
        "भारत", "रेलवे", "मेट्रो", "मौसम", "मानसून", "सेना", "रक्षा", "देश",
    ],
}

RELIABLE_SOURCES: set[str] = {
    "reuters", "pti", "ani", "bbc", "associated press", "ap", "bloomberg", "financial times",
    "the hindu", "indian express", "livemint", "mint", "economic times", "business standard",
    "ndtv", "times of india", "hindustan times", "pib", "rbi", "sebi", "isro",
    "dainik bhaskar", "amar ujala", "dainik jagran", "navbharat times", "aaj tak",
}

UNVERIFIED_CLAIM_MARKERS: tuple[str, ...] = (
    "rumour", "rumor", "unconfirmed", "allegedly", "sources claim", "viral claim",
    "unverified", "speculation", "leaked", "forwarded as received",
    "अफवाह", "कथित तौर पर", "सूत्रों का दावा", "अपुष्ट", "वायरल दावा",
)

_OUTLET_SUFFIX_RE = re.compile(
    r"\s*[-|]\s*(?:Times of India|Indian Express|NDTV|Aaj Tak|BBC.*|Hindustan Times|"
    r"Amar Ujala|Dainik Jagran|Live Hindustan|News18|Reuters|Mint|Economic Times).*$",
    re.IGNORECASE,
)

_STOPWORDS = {
    "the", "a", "an", "in", "on", "at", "to", "for", "of", "and", "or", "is", "are",
    "was", "were", "be", "been", "with", "by", "from", "as", "it", "its", "this", "that",
    "new", "says", "said", "over", "after", "amid", "into", "will", "has", "have",
    "के", "की", "का", "को", "में", "से", "पर", "ने", "और", "है", "हैं", "था", "थी", "थे",
}


@dataclass
class IntelligenceResult:
    story_id: str
    language: str
    category: str
    score: int
    decision: str  # "priority" (80-100), "normal" (65-79), "reject" (<65)
    verification_status: str  # "verified" | "unverified"
    is_duplicate: bool
    duplicate_reason: str = ""
    is_breaking: bool = False
    entities: list[str] = field(default_factory=list)
    normalized_title: str = ""
    normalized_url: str = ""
    score_breakdown: dict[str, int] = field(default_factory=dict)


def normalize_title(title: str) -> str:
    cleaned = _OUTLET_SUFFIX_RE.sub("", title or "")
    return re.sub(r"[^a-z0-9\u0900-\u097f\s]+", " ", cleaned.lower()).strip()


def normalize_url(url: str | None) -> str:
    s = str(url or "").strip()
    if not s:
        return ""
    return s.split("?", 1)[0].split("#", 1)[0].rstrip("/").lower()


def extract_entities(text: str) -> list[str]:
    """Extract key proper nouns, acronyms, and numbers for entity-based deduplication."""
    if not text:
        return []
    entities: set[str] = set()
    # Acronyms & Capitalized words (English)
    for m in re.findall(r"\b[A-Z][A-Za-z0-9]{1,}\b", text):
        if m.lower() not in _STOPWORDS:
            entities.add(m.lower())
    # Numbers / percentages / currency figures
    for m in re.findall(r"\b\d+(?:\.\d+)?%?\b", text):
        entities.add(m)
    # Devanagari tokens >= 3 chars (excluding stopwords)
    for m in re.findall(r"[\u0900-\u097f]{3,}", text):
        if m not in _STOPWORDS:
            entities.add(m)
    return sorted(entities)[:25]


def _token_set(norm_title: str) -> set[str]:
    return {t for t in norm_title.split() if len(t) > 2 and t not in _STOPWORDS}


def check_duplicate_48h(
    story: dict[str, Any],
    recent_stories: list[dict[str, Any]],
    now_utc: datetime | None = None,
) -> tuple[bool, str]:
    """Check if story is a duplicate within a 48-hour window.

    Allows genuinely new developments to pass if new entities/numbers appear.
    """
    now = now_utc or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=48)

    norm_url = normalize_url(story.get("url"))
    norm_title = normalize_title(story.get("title", ""))
    tokens = _token_set(norm_title)
    entities = set(extract_entities(f"{story.get('title', '')} {story.get('summary', '')}"))

    for prev in recent_stories:
        scraped_raw = prev.get("scraped_at")
        if scraped_raw:
            try:
                prev_dt = datetime.fromisoformat(str(scraped_raw).replace("Z", "+00:00"))
                if prev_dt.tzinfo is None:
                    prev_dt = prev_dt.replace(tzinfo=timezone.utc)
                if prev_dt < cutoff:
                    continue
            except Exception:
                pass

        prev_url = prev.get("normalized_url") or normalize_url(prev.get("url"))
        if norm_url and prev_url and norm_url == prev_url:
            return True, "exact_url_48h"

        prev_title = prev.get("normalized_title") or normalize_title(prev.get("title", ""))
        if norm_title and prev_title and norm_title == prev_title:
            return True, "exact_title_48h"

        prev_tokens = _token_set(prev_title)
        if tokens and prev_tokens:
            overlap = len(tokens & prev_tokens) / max(1, min(len(tokens), len(prev_tokens)))
            if overlap >= 0.72:
                prev_entities = set(prev.get("entities") or extract_entities(prev.get("title", "")))
                new_entities = entities - prev_entities
                # Allow genuinely new developments if significant new entities/numbers appear
                if len(new_entities) >= 3 and overlap < 0.88:
                    continue
                return True, f"headline_similarity_{overlap:.2f}"

        prev_entities = set(prev.get("entities") or [])
        if entities and prev_entities and len(entities) >= 3:
            ent_overlap = len(entities & prev_entities) / max(1, min(len(entities), len(prev_entities)))
            if ent_overlap >= 0.80 and tokens and prev_tokens:
                tok_overlap = len(tokens & prev_tokens) / max(1, min(len(tokens), len(prev_tokens)))
                if tok_overlap >= 0.45:
                    return True, f"entity_match_{ent_overlap:.2f}"

    return False, ""


def categorize_story(title: str, summary: str, language: str = "en") -> str:
    """Classify story into ZENNEWS categories; HI prioritizes national & state_politics."""
    text = f" {title} {summary} ".lower()
    scores: dict[str, int] = {}
    for cat, keywords in CATEGORIES.items():
        if language == "en" and cat == "state_politics":
            continue
        hits = sum(1 for kw in keywords if kw in text)
        if hits > 0:
            scores[cat] = hits
    if not scores:
        return "national_news"
    return max(scores, key=lambda k: scores[k])


def verify_story_gate(story: dict[str, Any]) -> str:
    """Verification gate: unverified allegations/financial claims must not auto-publish."""
    text = f"{story.get('title', '')} {story.get('summary', '')}".lower()
    if any(marker in text for marker in UNVERIFIED_CLAIM_MARKERS):
        return "unverified"

    primary = str(story.get("primary_source") or "").lower()
    sources = [str(s).lower() for s in (story.get("sources") or [])]
    all_sources = " ".join([primary, *sources])

    if any(rel in all_sources for rel in RELIABLE_SOURCES) or len(sources) >= 2:
        return "verified"
    return "unverified"


def score_story(story: dict[str, Any], category: str, verification_status: str) -> tuple[int, dict[str, int]]:
    """Score story 0-100: Importance(25) + Audience(25) + Freshness(20) + Reliability(20) + Explainer(10)."""
    title = str(story.get("title") or "")
    summary = str(story.get("summary") or "")
    text = f"{title} {summary}".lower()

    # 1. Importance (0-25)
    importance = 14
    if any(k in text for k in ("breaking", "urgent", "rbi", "supreme court", "parliament", "budget", "war", "ब्रेकिंग")):
        importance = 23
    elif category in ("geopolitics", "finance", "indian_politics"):
        importance = 19

    # 2. Audience relevance (0-25)
    psych = int(story.get("psychology_score") or 0)
    audience = min(25, max(10, round(psych * 0.25))) if psych > 0 else 16

    # 3. Freshness (0-20)
    age_label = str(story.get("age_label") or "Recent").lower()
    if any(k in age_label for k in ("just", "min", "1h", "2h", "recent")):
        freshness = 18
    elif any(k in age_label for k in ("3h", "4h", "5h", "6h", "today")):
        freshness = 14
    else:
        freshness = 9

    # 4. Source reliability (0-20)
    reliability = 18 if verification_status == "verified" else 8

    # 5. Explainer potential (0-10)
    explainer = 8 if len(summary) >= 80 or category in ("finance", "fintech", "geopolitics", "technology") else 5

    total = max(0, min(100, importance + audience + freshness + reliability + explainer))
    breakdown = {
        "importance": importance,
        "audience_relevance": audience,
        "freshness": freshness,
        "source_reliability": reliability,
        "explainer_potential": explainer,
    }
    return total, breakdown


def evaluate_story(
    story: dict[str, Any],
    recent_stories: list[dict[str, Any]],
    language: str = "en",
) -> IntelligenceResult:
    """Run full Module 1 intelligence pipeline on a scraped story."""
    norm_t = normalize_title(story.get("title", ""))
    norm_u = normalize_url(story.get("url"))
    entities = extract_entities(f"{story.get('title', '')} {story.get('summary', '')}")
    is_dup, dup_reason = check_duplicate_48h(story, recent_stories)
    category = categorize_story(story.get("title", ""), story.get("summary", ""), language=language)
    verification = verify_story_gate(story)
    total_score, breakdown = score_story(story, category, verification)

    if is_dup or verification == "unverified" or total_score < 65:
        decision = "reject"
    elif total_score >= 80:
        decision = "priority"
    else:
        decision = "normal"

    is_breaking = total_score >= 90 and verification == "verified" and not is_dup

    return IntelligenceResult(
        story_id=str(story.get("story_id") or ""),
        language=language,
        category=category,
        score=total_score,
        decision=decision,
        verification_status=verification,
        is_duplicate=is_dup,
        duplicate_reason=dup_reason,
        is_breaking=is_breaking,
        entities=entities,
        normalized_title=norm_t,
        normalized_url=norm_u,
        score_breakdown=breakdown,
    )
