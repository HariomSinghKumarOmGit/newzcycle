"""Cloud-ready Indian & Global Juicy News Scraper + Image Extractor.

Works identically in GitHub Actions, Render, Railway, or local Python without
requiring a GUI browser. Mirrors the psychology scoring & clustering logic from
yt-studio-bot/news_scraper.py while adding multi-strategy image extraction.
"""

from __future__ import annotations

import concurrent.futures
import email.utils
import hashlib
import html
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, quote_plus, unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from config import DEFAULT_EN_FEEDS, DEFAULT_HI_FEEDS

log = logging.getLogger("ignews.extractor")

CONFLICT_TRIGGERS = (
    "slam", "slams", "slammed", "clash", "clashes", "row", "controversy", "outrage",
    "uproar", "warn", "warning", "threat", "exposed", "expose", "scam", "arrest",
    "arrested", "raid", "ban", "banned", "suspend", "suspended", "boycott", "vs",
    "hits back", "attacks", "accuses", "furious", "shocking", "backlash", "debate",
    "supreme court", "high court", "verdict", "ultimatum", "crisis", "scandal",
    "विवाद", "हंगामा", "भड़के", "पलटवार", "टकराव", "खुलासा", "गिरफ्तार", "गिरफ्तारी",
    "बैन", "निलंबित", "घोटाला", "चेतावनी", "बड़ा फैसला", "सुप्रीम कोर्ट", "हाईकोर्ट",
    "छापा", "संसद", "बहिष्कार", "आक्रोश", "तनाव", "खतरा",
)

PUBLIC_STAKES_TRIGGERS = (
    "india", "modi", "rahul", "amit shah", "yogi", "kejriwal", "trump", "putin",
    "china", "pakistan", "usa", "election", "elections", "vote", "bjp", "congress",
    "aap", "sp", "parliament", "budget", "tax", "gst", "income tax", "rbi", "upi",
    "petrol", "diesel", "gold", "silver", "salary", "pension", "job", "jobs", "exam",
    "paper leak", "metro", "expressway", "toll", "challan", "police", "bulldozer",
    "uttar pradesh", "up", "delhi", "ncr", "noida", "lucknow", "haryana", "gurugram",
    "मोदी", "योगी", "राहुल", "अमित शाह", "केजरीवाल", "अखिलेश", "चुनाव", "लोकसभा",
    "विधानसभा", "भाजपा", "कांग्रेस", "सपा", "यूपी", "उत्तर प्रदेश", "दिल्ली", "एनसीआर",
    "नोएडा", "लखनऊ", "हरियाणा", "गुरुग्राम", "टैक्स", "महंगाई", "पेट्रोल", "सोना",
    "सैलरी", "पेंशन", "नौकरी", "भर्ती", "पेपर लीक", "मेट्रो", "एक्सप्रेसवे", "चालान",
    "पुलिस", "बुलडोजर", "योजना", "फ्री", "मुफ्त",
)

CURIOSITY_TRIGGERS = (
    "why", "how", "secret", "truth", "biggest", "first time", "shock", "viral",
    "must know", "changed", "rule", "rules", "new rule", "warning", "alert",
    "crore", "lakh", "billion", "million", "rs ", "₹", "%", "record", "massive",
    "nobody", "actually", "real reason", "dropped", "failed", "unnoticed",
    "क्यों", "कैसे", "सच", "सबसे बड़ा", "पहली बार", "वायरल", "चौंकाने", "नया नियम",
    "नियम", "अलर्ट", "करोड़", "लाख", "अरब", "बड़ा बदलाव", "रहस्य",
)

DRAMA_MASALA_TRIGGERS = (
    "bollywood", "salman", "shah rukh", "srk", "deepika", "alia", "ranbir", "katrina",
    "priyanka", "akshay", "hrithik", "prabhas", "allu arjun", "yash", "vijay", "nayanthara",
    "rashmika", "anushka", "virat", "kohli", "rohit sharma", "dhoni", "hardik", "ipl",
    "bigg boss", "bb", "samay raina", "elvish", "munawar", "carryminati", "scout",
    "urfi", "orhan", "orry", "karan johar", "kapil sharma", "diljit", "mc stan",
    "honey singh", "badshah", "box office", "teaser", "trailer", "first look", "poster",
    "comeback", "reunion", "wedding", "divorce", "breakup", "dating", "rumour", "rumor",
    "spotted", "airport", "crying", "cried", "trolled", "troll", "roast", "meme",
    "unfollow", "unfollowed", "beef", "feud", "slammed", "clapback", "drama", "gossip",
    "blind item", "leaked", "deleted", "diamond play", "ott", "netflix", "prime video",
    "hotstar", "jiohotstar", "marvel", "avengers", "doomsday", "series", "season",
    "movie", "film", "actor", "actress", "star", "celeb", "celebrity", "influencer",
    "youtuber", "streamer", "creator", "concert", "song", "viral video", "netizens",
    "बॉलीवुड", "सलमान", "शाहरुख", "दीपिका", "आलिया", "रणबीर", "विराट", "कोहली", "रोहित",
    "धोनी", "आईपीएल", "बिग बॉस", "एल्विश", "समय रैना", "मुनव्वर", "बॉक्स ऑफिस",
    "टीज़र", "ट्रेलर", "फर्स्ट लुक", "शादी", "तलाक", "ब्रेकअप", "डेटिंग", "ट्रोल",
    "मीम", "ड्रामा", "गॉसिप", "वायरल वीडियो", "यूज़र्स", "फैंस", "फ़िल्म", "फिल्म",
    "एक्टर", "एक्ट्रेस", "मूवी", "ओटीटी", "नेटफ्लिक्स", "गाना", "कंट्रोवर्सी",
)

REDDIT_HEADERS = {
    "User-Agent": "python:zennews.masala.bot:v1.0 (by /u/zennews_app)",
    "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml;q=0.9",
}

STOPWORDS = {
    "the", "a", "an", "in", "on", "at", "to", "for", "of", "and", "or", "is", "are",
    "was", "were", "with", "by", "from", "as", "that", "this", "it", "be", "has",
    "have", "will", "over", "after", "amid", "into", "says", "said", "new",
    "के", "की", "का", "को", "में", "से", "पर", "ने", "है", "हैं", "था", "और", "या",
    "एक", "इस", "कर", "हुआ", "लिए", "गया", "गई", "कहा", "अब", "भी",
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml, text/html;q=0.9",
}


INDIA_REGION_KEYWORDS = (
    "india", "indian", "delhi", "new delhi", "mumbai", "bengaluru", "bangalore",
    "chennai", "kolkata", "hyderabad", "pune", "ahmedabad", "jaipur", "lucknow",
    "noida", "gurugram", "gurgaon", "patna", "bhopal", "chandigarh", "srinagar",
    "uttar pradesh", "maharashtra", "bihar", "tamil nadu", "kerala", "karnataka",
    "gujarat", "rajasthan", "haryana", "punjab", "west bengal", "odisha", "assam",
    "telangana", "andhra", "madhya pradesh", "modi", "pm modi", "rahul gandhi",
    "amit shah", "yogi", "adityanath", "kejriwal", "stalin", "akhilesh", "mamata",
    "nitish", "tejaswi", "lok sabha", "rajya sabha", "parliament", "supreme court",
    "high court", "rbi", "sebi", "nifty", "sensex", "rupee", "bjp", "congress",
    "aap", "dmk", "tmc", "nda", "india bloc", "delimitation", "upi", "isro",
    "bharat", "भारत", "भारतीय", "दिल्ली", "नई दिल्ली", "मुंबई", "बेंगलुरु",
    "चेन्नई", "कोलकाता", "लखनऊ", "नोएडा", "पटना", "यूपी", "उत्तर प्रदेश",
    "बिहार", "हरियाणा", "महाराष्ट्र", "तमिलनाडु", "गुजरात", "राजस्थान", "पंजाब",
    "बंगाल", "मोदी", "राहुल गांधी", "अमित शाह", "योगी", "केजरीवाल", "स्टालिन",
    "अखिलेश", "ममता", "संसद", "लोकसभा", "राज्यसभा", "सुप्रीम कोर्ट", "हाईकोर्ट",
    "आरबीआई", "रुपया", "भाजपा", "कांग्रेस", "सपा", "परिसीमन", "इसरो",
)

GLOBAL_REGION_KEYWORDS = (
    "usa", "u.s.", "united states", "america", "american", "trump", "biden",
    "white house", "pentagon", "washington", "new york", "wall street", "fed ",
    "russia", "russian", "moscow", "putin", "ukraine", "kyiv", "zelensky",
    "china", "chinese", "beijing", "xi jinping", "taiwan", "hong kong",
    "israel", "israeli", "gaza", "palestine", "hamas", "lebanon", "hezbollah",
    "iran", "iranian", "tehran", "syria", "iraq", "saudi", "uae", "dubai",
    "europe", "european", "eu ", "uk ", "britain", "british", "london", "starmer",
    "france", "french", "paris", "macron", "germany", "german", "berlin",
    "italy", "spain", "poland", "turkey", "japan", "japanese", "tokyo",
    "south korea", "north korea", "seoul", "pyongyang", "canada", "ottawa",
    "australia", "sydney", "mexico", "brazil", "africa", "sudan", "congo",
    "nato", "united nations", "unsc", "imf", "world bank", "g7", "g20", "brics",
    "अमेरिका", "अमेरिकी", "वाशिंगटन", "ट्रंप", "बाइडेन", "व्हाइट हाउस",
    "रूस", "रूसी", "मॉस्को", "पुतिन", "यूक्रेन", "कीव", "ज़ेलेंस्की",
    "चीन", "चीनी", "बीजिंग", "शी जिनपिंग", "ताइवान", "इज़राइल", "गाज़ा",
    "हमास", "ईरान", "तेहरान", "लेबनान", "सीरिया", "सऊदी", "दुबई",
    "यूरोप", "ब्रिटेन", "लंदन", "फ्रांस", "पेरिस", "जर्मनी", "बर्लिन",
    "जापान", "टोक्यो", "दक्षिण कोरिया", "उत्तर कोरिया", "कनाडा", "ऑस्ट्रेलिया",
    "नाटो", "संयुक्त राष्ट्र", "विश्व बैंक", "अंतरराष्ट्रीय", "दुनिया",
)


def classify_story_region(title: str, summary: str = "", feed_regions: list[str] | None = None) -> str:
    """Classify a story as 'global' (international) or 'india' (national)."""
    text = f" {title} {summary} ".lower()
    in_hits = sum(1 for kw in INDIA_REGION_KEYWORDS if kw in text)
    gl_hits = sum(1 for kw in GLOBAL_REGION_KEYWORDS if kw in text)
    regs = [r for r in (feed_regions or []) if r in ("india", "global")]

    if gl_hits > in_hits:
        return "global"
    if in_hits > gl_hits:
        return "india"
    if regs:
        global_votes = sum(1 for r in regs if r == "global")
        india_votes = sum(1 for r in regs if r == "india")
        if global_votes > india_votes:
            return "global"
        if india_votes > global_votes:
            return "india"
    return "india"


def classify_topic_bucket(title: str, summary: str = "", feed_buckets: list[str] | None = None) -> str:
    """Classify a story as 'masala' (trending/drama/pop-culture/sports/memes) or 'news' (hard news)."""
    text = f" {title} {summary} ".lower()
    masala_hits = sum(1 for kw in DRAMA_MASALA_TRIGGERS if kw in text)
    buckets = [b for b in (feed_buckets or []) if b in ("masala", "news")]
    if buckets:
        masala_votes = sum(1 for b in buckets if b == "masala")
        news_votes = sum(1 for b in buckets if b == "news")
        if masala_votes > news_votes:
            return "masala"
        if news_votes > masala_votes and masala_hits < 2:
            return "news"
    if masala_hits >= 1:
        return "masala"
    return "news"


def is_valid_image_url(url: str | None) -> bool:
    if not url:
        return False
    u = str(url).strip()
    if not u.startswith(("http://", "https://")):
        return False
    low = u.lower()
    bad_tokens = (
        "1x1", "pixel", "spacer", "blank.", "favicon", ".svg", "sprite",
        "doubleclick", "googlesyndication", "sb.scorecardresearch",
        "avatar", "emoji", "badge", "button", "placeholder", "lazy",
        "/logo", "site-logo", "brand-logo", "default-thumb", "default_image",
        "default-image", "no-image", "noimage", "fallback", "apple-touch-icon",
        "google-preferred", "preferred-source", "whatsapp", "telegram",
        "subscribe", "follow-us", "banner-ad", "/ads/", "clipart", "vector",
        "shutterstock", "alamy", "istockphoto", "dreamstime", "123rf",
        "gettyimages", "xxx", "porn", "adult", "nsfw",
    )
    return not any(tok in low for tok in bad_tokens)


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    txt = html.unescape(raw)
    if "<" in txt and ">" in txt:
        txt = BeautifulSoup(txt, "html.parser").get_text(" ", strip=True)
    # Repair common UTF-8-as-Latin1/CP1252 mojibake from Indian entertainment RSS feeds
    for bad, good in (
        ("â€™", "’"), ("â€˜", "‘"), ("â€œ", "“"), ("â€\x9d", "”"), ("â€\"", "”"),
        ("â€”", "—"), ("â€“", "–"), ("â€¦", "…"), ("âs ", "’s "), ("âs", "’s"),
        ("\xa0", " "), ("\u200b", ""), ("\ufeff", ""),
    ):
        if bad in txt:
            txt = txt.replace(bad, good)
    if "â€" in txt or "Ã" in txt:
        try:
            fixed = txt.encode("latin-1", errors="ignore").decode("utf-8", errors="ignore")
            if fixed and len(fixed) >= len(txt) * 0.7:
                txt = fixed
        except Exception:
            pass
    return re.sub(r"\s+", " ", txt).strip()


def _story_tokens(title: str) -> set[str]:
    words = re.findall(r"[\w\u0900-\u097F]+", title.lower())
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def _story_id_for(title: str, url: str) -> str:
    norm = re.sub(r"[^a-z0-9\u0900-\u097F]+", "", title.lower())[:64] or url.lower()
    return hashlib.sha1(norm.encode("utf-8", errors="ignore")).hexdigest()[:14]


def _parse_pubdate(raw_date: str | None) -> tuple[float, str]:
    if not raw_date:
        return 6.0, "Recent"
    s = raw_date.strip()
    dt: datetime | None = None
    try:
        dt = email.utils.parsedate_to_datetime(s)
    except Exception:
        pass
    if dt is None:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            pass
    if dt is None:
        return 6.0, "Recent"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    diff_sec = max(0.0, (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds())
    hrs = diff_sec / 3600.0
    if hrs < 1.0:
        return hrs, f"{max(1, int(diff_sec // 60))}m ago"
    if hrs < 24.0:
        return hrs, f"{int(hrs)}h ago"
    return hrs, f"{int(hrs // 24)}d ago"


def _extract_img_from_html_fragment(fragment: str | None, base_url: str = "") -> str:
    if not fragment or "<img" not in fragment.lower():
        return ""
    try:
        soup = BeautifulSoup(fragment, "html.parser")
        for img in soup.find_all("img"):
            for attr in ("src", "data-src", "data-lazy-src", "data-original"):
                cand = str(img.get(attr) or "").strip()
                if cand.startswith("//"):
                    cand = "https:" + cand
                elif cand.startswith("/") and base_url:
                    cand = urljoin(base_url, cand)
                if is_valid_image_url(cand):
                    return cand
    except Exception:
        pass
    return ""


def _extract_xml_item_image(item_el: ET.Element, base_url: str = "") -> str:
    media_ns = "{http://search.yahoo.com/mrss/}"
    content_ns = "{http://purl.org/rss/1.0/modules/content/}"
    atom_ns = "{http://www.w3.org/2005/Atom}"

    candidates: list[str] = []
    for tag in (f"{media_ns}content", f"{media_ns}thumbnail"):
        for el in item_el.findall(f".//{tag}"):
            u = str(el.attrib.get("url") or "").strip()
            if u:
                candidates.append(u)

    for enc in item_el.findall(".//enclosure"):
        etype = str(enc.attrib.get("type") or "").lower()
        u = str(enc.attrib.get("url") or "").strip()
        if u and ("image" in etype or any(u.lower().split("?")[0].endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp"))):
            candidates.append(u)

    for link_el in item_el.findall(f".//{atom_ns}link"):
        rel = str(link_el.attrib.get("rel") or "").lower()
        ltype = str(link_el.attrib.get("type") or "").lower()
        u = str(link_el.attrib.get("href") or "").strip()
        if u and (rel == "enclosure" or "image" in ltype):
            candidates.append(u)

    for img_el in item_el.findall(".//image"):
        u = (img_el.findtext("url") or img_el.text or "").strip()
        if u:
            candidates.append(u)

    for tag in ("description", f"{content_ns}encoded", f"{atom_ns}summary", f"{atom_ns}content"):
        frag = item_el.findtext(tag)
        u = _extract_img_from_html_fragment(frag, base_url=base_url)
        if u:
            candidates.append(u)

    for cand in candidates:
        if cand.startswith("//"):
            cand = "https:" + cand
        elif cand.startswith("/") and base_url:
            cand = urljoin(base_url, cand)
        if is_valid_image_url(cand):
            return cand
    return ""


def _image_dedup_key(url: str) -> str:
    """Canonical dedup key that preserves identifying query params (e.g. bing.com/th?id=...) while stripping resize params."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
        path = re.sub(r"\.(?:jpe?g|png|webp|avif)$", "", parsed.path.rstrip("/").lower())
        base = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path}"
        qs = parse_qs(parsed.query)
        id_parts: list[str] = []
        for key in ("id", "img", "image", "url", "src", "media", "file", "asset"):
            vals = qs.get(key)
            if vals and vals[0].strip():
                id_parts.append(f"{key}={vals[0].strip().lower()}")
        if id_parts:
            return f"{base}?{'&'.join(id_parts)}"
        return base
    except Exception:
        base = raw.split("?", 1)[0].rstrip("/").lower()
        return re.sub(r"\.(?:jpe?g|png|webp|avif)$", "", base)


_BAD_IMAGE_CONTAINER_TOKENS = (
    "related", "more-on", "more_on", "morestories", "more-stories", "promo",
    "recommend", "recirc", "sidebar", "trending", "most-read", "most_read",
    "also-read", "read-more", "readmore", "up-next", "outbrain", "taboola",
    "newsletter", "widget", "teaser", "author-bio", "byline-avatar",
)


def _is_inside_unrelated_container(tag: Any) -> bool:
    cur = tag.parent
    depth = 0
    while cur is not None and depth < 7:
        name = str(getattr(cur, "name", "") or "").lower()
        if name in ("aside", "nav", "footer", "header"):
            return True
        if name in ("article", "body", "html"):
            break
        attrs_txt = " ".join(
            str(cur.get(k) or "") for k in ("class", "id", "data-testid", "data-component", "aria-label", "role")
        ).lower()
        if any(tok in attrs_txt for tok in _BAD_IMAGE_CONTAINER_TOKENS):
            return True
        cur = cur.parent
        depth += 1
    return False


def resolve_article_images(article_url: str, timeout: float = 8.0, max_images: int = 4) -> list[str]:
    """Collect multiple distinct valid image URLs from an article page."""
    if not article_url or not article_url.startswith(("http://", "https://")):
        return []
    found: list[str] = []
    seen_keys: set[str] = set()

    def _add(cand: str) -> None:
        if len(found) >= max_images or not is_valid_image_url(cand):
            return
        key = _image_dedup_key(cand)
        if key not in seen_keys:
            seen_keys.add(key)
            found.append(cand)

    try:
        resp = requests.get(article_url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        if resp.status_code != 200 or not resp.text:
            return []
        final_url = resp.url or article_url
        if "news.google.com" in urlparse(final_url).netloc.lower():
            return []
        soup = BeautifulSoup(resp.text[:250000], "html.parser")
        for attr_name, attr_val in (
            ("property", "og:image:secure_url"),
            ("property", "og:image"),
            ("name", "twitter:image:src"),
            ("name", "twitter:image"),
            ("itemprop", "image"),
        ):
            tag = soup.find("meta", attrs={attr_name: attr_val})
            if tag and tag.get("content"):
                _add(urljoin(final_url, str(tag["content"]).strip()))
        link_img = soup.find("link", attrs={"rel": "image_src"})
        if link_img and link_img.get("href"):
            _add(urljoin(final_url, str(link_img["href"]).strip()))

        # Prefer <article> body images only; fall back to <main> only if <article> is absent
        # (prevents scraping "More on this story" / related-article cards inside <main>).
        has_article = bool(soup.find("article"))
        img_selector = "article img" if has_article else "main img, figure img"
        for img in soup.select(img_selector)[:16]:
            if _is_inside_unrelated_container(img):
                continue
            meta_txt = " ".join(
                str(img.get(k) or "") for k in ("alt", "class", "id", "title")
            ).lower()
            if any(tok in meta_txt for tok in ("logo", "avatar", "author", "promo", "whatsapp", "telegram", "subscribe", "google", "icon", "badge")):
                continue
            try:
                w_attr = int(str(img.get("width") or "0").rstrip("px"))
                h_attr = int(str(img.get("height") or "0").rstrip("px"))
                if (w_attr and w_attr < 240) or (h_attr and h_attr < 180):
                    continue
            except ValueError:
                pass
            for attr in ("src", "data-src", "data-original"):
                raw = str(img.get(attr) or "").strip()
                if raw and not raw.startswith("data:"):
                    _add(urljoin(final_url, raw))
                    break
            if len(found) >= max_images:
                break
        return found
    except Exception:
        return found


def resolve_article_og_image(article_url: str, timeout: float = 8.0) -> str:
    imgs = resolve_article_images(article_url, timeout=timeout, max_images=1)
    return imgs[0] if imgs else ""


def fetch_single_feed(source_cfg: dict[str, str]) -> list[dict[str, Any]]:
    name = str(source_cfg.get("name") or source_cfg.get("url") or "News").strip()
    url = str(source_cfg.get("url") or "").strip()
    feed_region = str(source_cfg.get("region") or "mix").strip().lower()
    feed_bucket = str(source_cfg.get("bucket") or "news").strip().lower()
    feed_type = str(source_cfg.get("feed_type") or "").strip().lower()
    if not feed_type:
        if "reddit.com" in url:
            feed_type = "reddit"
        elif "trends.google.com" in url:
            feed_type = "trends"
    if not url:
        return []
    out: list[dict[str, Any]] = []
    req_headers = REDDIT_HEADERS if feed_type == "reddit" else HEADERS
    try:
        resp = requests.get(url, headers=req_headers, timeout=12)
        if resp.status_code != 200 or not resp.content:
            return []
        content_bytes = resp.content
        items_parsed: list[dict[str, Any]] = []

        try:
            root = ET.fromstring(content_bytes)
            if feed_type == "trends":
                ht_ns = "{https://trends.google.com/trending/rss}"
                for it in root.findall(".//item")[:20]:
                    topic_title = _clean_text(it.findtext("title"))
                    approx_traffic = _clean_text(it.findtext(f"{ht_ns}approx_traffic"))
                    pic = (it.findtext(f"{ht_ns}picture") or "").strip()
                    pub = it.findtext("pubDate") or ""
                    news_items = it.findall(f"{ht_ns}news_item")
                    if news_items:
                        ni = news_items[0]
                        ni_title = _clean_text(ni.findtext(f"{ht_ns}news_item_title"))
                        ni_url = (ni.findtext(f"{ht_ns}news_item_url") or "").strip()
                        ni_pic = (ni.findtext(f"{ht_ns}news_item_picture") or pic).strip()
                        ni_src = _clean_text(ni.findtext(f"{ht_ns}news_item_source"))
                        headline = ni_title or topic_title
                        if headline:
                            summary_bits = [f"Trending in India: {topic_title}"]
                            if approx_traffic:
                                summary_bits.append(f"({approx_traffic} searches)")
                            if ni_src:
                                summary_bits.append(f"via {ni_src}")
                            items_parsed.append(
                                {
                                    "title": headline,
                                    "link": ni_url or it.findtext("link") or "",
                                    "summary": " ".join(summary_bits),
                                    "pub": pub,
                                    "image_url": ni_pic or pic,
                                    "engagement_hint": 40 if "+" in approx_traffic else 20,
                                    "trend_topic": topic_title,
                                }
                            )
                    elif topic_title:
                        items_parsed.append(
                            {
                                "title": topic_title,
                                "link": it.findtext("link") or "",
                                "summary": f"Trending in India ({approx_traffic or 'rising searches'})",
                                "pub": pub,
                                "image_url": pic,
                                "engagement_hint": 20,
                                "trend_topic": topic_title,
                            }
                        )
            else:
                rss_items = root.findall(".//item")
                if rss_items:
                    for it in rss_items[:30]:
                        items_parsed.append(
                            {
                                "title": it.findtext("title") or "",
                                "link": it.findtext("link") or "",
                                "summary": it.findtext("description") or "",
                                "pub": it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date") or "",
                                "image_url": _extract_xml_item_image(it, base_url=url),
                            }
                        )
                else:
                    ns = "{http://www.w3.org/2005/Atom}"
                    for entry in root.findall(f".//{ns}entry")[:30]:
                        link_el = entry.find(f"{ns}link")
                        href = link_el.attrib.get("href", "") if link_el is not None else ""
                        items_parsed.append(
                            {
                                "title": entry.findtext(f"{ns}title") or "",
                                "link": href,
                                "summary": entry.findtext(f"{ns}summary") or entry.findtext(f"{ns}content") or "",
                                "pub": entry.findtext(f"{ns}updated") or entry.findtext(f"{ns}published") or "",
                                "image_url": _extract_xml_item_image(entry, base_url=url),
                            }
                        )
        except ET.ParseError:
            soup = BeautifulSoup(content_bytes, "html.parser")
            rss_tags = soup.find_all("item")
            if rss_tags:
                for it in rss_tags[:30]:
                    bs_img = ""
                    for mtag in it.find_all(["media:content", "media:thumbnail", "enclosure"]):
                        cand = str(mtag.get("url") or "").strip()
                        if is_valid_image_url(cand):
                            bs_img = cand
                            break
                    desc_txt = it.find("description").get_text(" ", strip=True) if it.find("description") else ""
                    if not bs_img and it.find("description"):
                        bs_img = _extract_img_from_html_fragment(str(it.find("description")), base_url=url)
                    items_parsed.append(
                        {
                            "title": (it.find("title").get_text(strip=True) if it.find("title") else ""),
                            "link": (it.find("link").get_text(strip=True) if it.find("link") else ""),
                            "summary": desc_txt,
                            "pub": (it.find("pubdate").get_text(strip=True) if it.find("pubdate") else ""),
                            "image_url": bs_img,
                        }
                    )

        for row in items_parsed:
            title = _clean_text(row["title"])
            # Skip Reddit meta/mod sticky threads or tiny titles
            if feed_type == "reddit" and re.match(r"^(?:daily|weekly|monthly|megathread|reminder|mod\s+post|rules|thread)\b", title.lower()):
                continue
            link = str(row["link"] or "").strip()
            if len(title) < 15 or not link:
                continue
            hrs_old, age_label = _parse_pubdate(row["pub"])
            summary = _clean_text(row["summary"])[:360]
            summary = re.sub(r"\s*submitted by\s+/u/\S+.*$", "", summary, flags=re.IGNORECASE).strip()
            summary = re.sub(r"\s*\[link\]\s*\[comments\]\s*$", "", summary, flags=re.IGNORECASE).strip()
            img_u = str(row.get("image_url") or "").strip()
            out.append(
                {
                    "title": title,
                    "summary": summary,
                    "url": link,
                    "source": name,
                    "feed_region": feed_region,
                    "feed_bucket": feed_bucket,
                    "platform": feed_type or "website",
                    "hours_old": hrs_old,
                    "age_label": age_label,
                    "engagement_hint": int(row.get("engagement_hint") or (15 if feed_type == "reddit" else 0)),
                    "image_url": img_u if is_valid_image_url(img_u) else "",
                }
            )
    except Exception:
        return []
    return out


def score_and_cluster(raw_items: list[dict[str, Any]], language: str) -> list[dict[str, Any]]:
    clusters: list[dict[str, Any]] = []
    for item in raw_items:
        title = item["title"]
        tokens = _story_tokens(title)
        if not tokens:
            continue

        matched = None
        for cl in clusters:
            overlap = len(tokens & cl["_tokens"])
            union = len(tokens | cl["_tokens"])
            if union > 0 and (overlap / union >= 0.38 or overlap >= 4):
                matched = cl
                break

        cand_img = str(item.get("image_url") or "").strip()
        valid_img = cand_img if is_valid_image_url(cand_img) else ""
        item_region = str(item.get("feed_region") or "mix").lower()
        item_bucket = str(item.get("feed_bucket") or "news").lower()

        if matched:
            if item["source"] not in matched["sources"]:
                matched["sources"].append(item["source"])
            matched["_feed_regions"].append(item_region)
            matched["_feed_buckets"].append(item_bucket)
            if len(item.get("summary", "")) > len(matched.get("summary", "")):
                matched["summary"] = item["summary"]
            matched["hours_old"] = min(matched["hours_old"], float(item.get("hours_old", 6.0)))
            matched["engagement_hint"] = max(int(matched.get("engagement_hint") or 0), int(item.get("engagement_hint") or 0))
            if valid_img:
                if valid_img not in matched["image_candidates"]:
                    matched["image_candidates"].append(valid_img)
                if not matched["image_url"]:
                    matched["image_url"] = valid_img
        else:
            clusters.append(
                {
                    "_tokens": tokens,
                    "_feed_regions": [item_region],
                    "_feed_buckets": [item_bucket],
                    "story_id": _story_id_for(title, item["url"]),
                    "title": title,
                    "summary": item.get("summary", ""),
                    "url": item["url"],
                    "primary_source": item["source"],
                    "sources": [item["source"]],
                    "platform": item.get("platform", "website"),
                    "hours_old": float(item.get("hours_old", 6.0)),
                    "age_label": item.get("age_label", "Recent"),
                    "engagement_hint": int(item.get("engagement_hint", 0)),
                    "image_url": valid_img,
                    "image_candidates": [valid_img] if valid_img else [],
                }
            )

    scored: list[dict[str, Any]] = []
    for cl in clusters:
        cl.pop("_tokens", None)
        feed_regs = cl.pop("_feed_regions", [])
        feed_buckets = cl.pop("_feed_buckets", [])
        text = f"{cl['title']} {cl.get('summary', '')}".lower()
        tags: list[str] = []
        coverage = len(cl["sources"])
        score = 22.0

        if coverage >= 4:
            score += 28
            tags.append(f"Breaking ({coverage} outlets)")
        elif coverage >= 2:
            score += 16
            tags.append(f"Trending ({coverage} outlets)")

        conflict_hits = sum(1 for kw in CONFLICT_TRIGGERS if kw in text)
        if conflict_hits:
            score += min(24, conflict_hits * 9)
            tags.append("High Debate" if language == "en" else "बड़ी बहस / विवाद")

        masala_hits = sum(1 for kw in DRAMA_MASALA_TRIGGERS if kw in text)
        if masala_hits:
            score += min(28, masala_hits * 9)
            tags.append("Masala & Drama" if language == "en" else "मसाला और ड्रामा")

        stake_hits = sum(1 for kw in PUBLIC_STAKES_TRIGGERS if kw in text)
        if stake_hits:
            score += min(20, stake_hits * 6)
            tags.append("Public & Politics" if language == "en" else "यूपी/दिल्ली/जनता मुद्दा")

        curiosity_hits = sum(1 for kw in CURIOSITY_TRIGGERS if kw in text) + (1 if re.search(r"\d+", text) else 0)
        if curiosity_hits:
            score += min(18, curiosity_hits * 5)
            tags.append("Curiosity / Numbers" if language == "en" else "चौंकाने वाले आंकड़े")

        eng_hint = int(cl.get("engagement_hint") or 0)
        if eng_hint >= 30:
            score += 14
            tags.append("Search Spike" if language == "en" else "तेज़ ट्रेंड")
        elif eng_hint >= 10:
            score += 8

        hrs = cl["hours_old"]
        score += 14 if hrs <= 3 else (9 if hrs <= 8 else (4 if hrs <= 24 else 0))

        final_score = int(round(min(100, max(15, score))))
        if not tags:
            tags.append("Breaking Headline" if language == "en" else "ताज़ा खबर")

        region = classify_story_region(cl["title"], cl.get("summary", ""), feed_regs)
        topic_bucket = classify_topic_bucket(cl["title"], cl.get("summary", ""), feed_buckets)

        scored.append(
            {
                **cl,
                "language": language,
                "region": region,
                "topic_bucket": topic_bucket,
                "coverage_count": coverage,
                "psychology_score": final_score,
                "psychology_tags": tags[:4],
                "scraped_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
        )

    scored.sort(key=lambda x: (x["psychology_score"], x["coverage_count"], -x["hours_old"]), reverse=True)
    return scored


def enrich_story_images(stories: list[dict[str, Any]], max_fetch: int = 16) -> None:
    targets = [
        st
        for st in stories[:max_fetch]
        if not is_valid_image_url(st.get("image_url")) or len(st.get("image_candidates") or []) < 2
    ]
    if not targets:
        return
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(resolve_article_images, st["url"], 8.0, 4): st for st in targets}
        for fut in concurrent.futures.as_completed(futs):
            st = futs[fut]
            try:
                imgs = fut.result()
                cands = st.setdefault("image_candidates", [])
                for img in imgs:
                    if img not in cands:
                        cands.append(img)
                if not is_valid_image_url(st.get("image_url")) and cands:
                    st["image_url"] = cands[0]
            except Exception:
                pass


def _select_diverse_bucket(ranked_bucket: list[dict[str, Any]], target_count: int) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    overflow: list[dict[str, Any]] = []
    anchor_counts: dict[str, int] = {}
    generic = STOPWORDS | {"india", "indian", "delhi", "news", "live", "updates", "report", "bjp", "congress", "modi", "rahul", "भारत", "मोदी", "राहुल", "संसद", "दिल्ली", "यूपी", "सरकार"}
    for st in ranked_bucket:
        toks = [w for w in _story_tokens(st["title"]) if w not in generic and len(w) >= 5]
        if any(anchor_counts.get(w, 0) >= 3 for w in toks):
            overflow.append(st)
            continue
        selected.append(st)
        for w in toks:
            anchor_counts[w] = anchor_counts.get(w, 0) + 1
        if len(selected) >= target_count:
            break
    if len(selected) < target_count:
        selected.extend(overflow[: target_count - len(selected)])
    return selected


def scrape_news_profile(language: str, feeds: list[dict[str, str]] | None = None, top_count: int = 30) -> list[dict[str, Any]]:
    source_list = feeds or (DEFAULT_HI_FEEDS if language == "hi" else DEFAULT_EN_FEEDS)
    raw_items: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(fetch_single_feed, w) for w in source_list]
        for fut in concurrent.futures.as_completed(futs):
            try:
                raw_items.extend(fut.result())
            except Exception:
                pass

    ranked = score_and_cluster(raw_items, language=language)
    masala_ranked = [st for st in ranked if st.get("topic_bucket") == "masala"]
    news_ranked = [st for st in ranked if st.get("topic_bucket") != "masala"]

    # 60% masala / viral / drama + 40% big breaking news (India + Global mixed inside news)
    masala_target = max(1, round(top_count * 0.60))
    news_target = max(1, top_count - masala_target)
    sel_masala = _select_diverse_bucket(masala_ranked, masala_target)

    news_global = [st for st in news_ranked if st.get("region") == "global"]
    news_india = [st for st in news_ranked if st.get("region") != "global"]
    g_half = max(1, news_target // 2)
    sel_news_g = _select_diverse_bucket(news_global, g_half)
    sel_news_i = _select_diverse_bucket(news_india, max(0, news_target - len(sel_news_g)))
    sel_news: list[dict[str, Any]] = []
    for i in range(max(len(sel_news_g), len(sel_news_i))):
        if i < len(sel_news_g):
            sel_news.append(sel_news_g[i])
        if i < len(sel_news_i):
            sel_news.append(sel_news_i[i])

    # Interleave 60/40 pattern: M, M, N, M, N
    selected: list[dict[str, Any]] = []
    mi = ni = 0
    pattern = ("m", "m", "n", "m", "n")
    step = 0
    while len(selected) < top_count and (mi < len(sel_masala) or ni < len(sel_news)):
        want = pattern[step % len(pattern)]
        step += 1
        if want == "m" and mi < len(sel_masala):
            selected.append(sel_masala[mi])
            mi += 1
        elif want == "n" and ni < len(sel_news):
            selected.append(sel_news[ni])
            ni += 1
        elif mi < len(sel_masala):
            selected.append(sel_masala[mi])
            mi += 1
        elif ni < len(sel_news):
            selected.append(sel_news[ni])
            ni += 1

    if len(selected) < top_count:
        chosen_ids = {s["story_id"] for s in selected}
        for st in ranked:
            if st["story_id"] not in chosen_ids:
                selected.append(st)
                chosen_ids.add(st["story_id"])
            if len(selected) >= top_count:
                break

    enrich_story_images(selected, max_fetch=len(selected))
    log.info(
        "Scraped language=%s -> %d top stories (masala=%d, news=%d, global=%d, with_images=%d)",
        language,
        len(selected),
        sum(1 for s in selected if s.get("topic_bucket") == "masala"),
        sum(1 for s in selected if s.get("topic_bucket") != "masala"),
        sum(1 for s in selected if s.get("region") == "global"),
        sum(1 for s in selected if s.get("image_url")),
    )
    return selected


def _clean_search_query(raw_title: str, max_words: int = 9) -> str:
    cleaned = re.sub(
        r"\s*[-|]\s*(?:Times of India|Indian Express|NDTV|Aaj Tak|BBC.*|Hindustan Times|Decrypt|CoinDesk|News18|Live Hindustan|Amar Ujala|Dainik Jagran).*$",
        "",
        raw_title or "",
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"[\"'`“”‘’!?()\[\]:;,]", " ", cleaned)
    words = [w for w in cleaned.split() if len(w) > 1]
    return " ".join(words[:max_words]).strip()


def extract_search_keywords(raw_title: str, max_words: int = 5) -> str:
    """Extract high-signal keywords (proper nouns / topic words) for internet image search."""
    clean = _clean_search_query(raw_title, max_words=14)
    tokens = [w for w in clean.split() if w.lower() not in STOPWORDS and len(w) > 2]
    # Prioritize capitalized proper nouns / acronyms first while preserving order
    proper = [w for w in tokens if w[0].isupper() or w.isupper()]
    rest = [w for w in tokens if w not in proper]
    chosen = (proper[:3] + rest)[:max_words]
    return " ".join(chosen).strip() or _clean_search_query(raw_title, max_words=max_words)


def _extract_bing_real_url(bing_link: str) -> str:
    try:
        parsed = urlparse(bing_link)
        qs = parse_qs(parsed.query)
        if "url" in qs and qs["url"]:
            return unquote(qs["url"][0]).strip()
    except Exception:
        pass
    return bing_link


def _find_child_text_by_local_name(el: ET.Element, local_name: str) -> str:
    target = local_name.lower()
    for child in el:
        tag_local = child.tag.rsplit("}", 1)[-1].lower()
        if tag_local == target and child.text:
            return child.text.strip()
    return ""


def _normalize_bing_news_image(raw_img: str) -> str:
    u = html.unescape((raw_img or "").strip())
    if not u:
        return ""
    if u.startswith("/"):
        u = urljoin("https://www.bing.com", u)
    elif u.startswith("http://www.bing.com"):
        u = "https://" + u[len("http://"):]
    if "bing.com/th" in u and "w=" not in u:
        sep = "&" if "?" in u else "?"
        u = f"{u}{sep}w=1080"
    return u if is_valid_image_url(u) else ""


def _fetch_bing_news_rss(query: str, mkt: str = "en-IN", max_items: int = 10) -> list[dict[str, str]]:
    rss_url = f"https://www.bing.com/news/search?q={quote_plus(query)}&format=rss&mkt={mkt}"
    rows: list[dict[str, str]] = []
    try:
        resp = requests.get(rss_url, headers=HEADERS, timeout=10)
        if resp.status_code != 200 or not resp.content:
            return []
        root = ET.fromstring(resp.content)
        for it in root.findall(".//item")[:max_items]:
            title = _clean_text(it.findtext("title"))
            desc = _clean_text(it.findtext("description"))
            raw_link = (it.findtext("link") or "").strip()
            real_url = _extract_bing_real_url(raw_link)
            src_name = _clean_text(_find_child_text_by_local_name(it, "Source") or it.findtext("source"))
            if not src_name and real_url:
                src_name = urlparse(real_url).netloc.replace("www.", "")
            img_u = _normalize_bing_news_image(_find_child_text_by_local_name(it, "Image"))
            rows.append(
                {
                    "title": title,
                    "desc": desc,
                    "url": real_url,
                    "source": src_name,
                    "image_url": img_u,
                }
            )
    except Exception as exc:
        log.warning("Bing News RSS fetch failed for '%s': %s", query[:50], exc)
    return rows


def _is_clean_wiki_photo(url: str, width: int = 0, height: int = 0) -> bool:
    if not is_valid_image_url(url):
        return False
    low = url.lower()
    if ".svg" in low or "flag_of_" in low or "coat_of_arms" in low or "seal_of_" in low or "locator_map" in low:
        return False
    if width and width < 450:
        return False
    if height and height < 280:
        return False
    return True


def search_web_images(
    query: str,
    max_images: int = 8,
    extra_queries: list[str] | None = None,
    language: str = "en",
) -> list[str]:
    """Search the internet by story keywords via Bing News RSS + News Articles + Wikipedia/Wikimedia."""
    queries: list[str] = []
    for raw_q in [query, extract_search_keywords(query, max_words=5), *(extra_queries or [])]:
        cq = _clean_search_query(str(raw_q or ""), max_words=8)
        if cq and cq.lower() not in {q.lower() for q in queries}:
            queries.append(cq)
    if not queries:
        return []

    found: list[str] = []
    seen: set[str] = set()

    def _add(u: str) -> None:
        if len(found) >= max_images or not is_valid_image_url(u):
            return
        key = _image_dedup_key(u)
        if key not in seen:
            seen.add(key)
            found.append(u)

    # 1. Keyword search across Bing News RSS (news thumbnails + matching news articles)
    article_urls: list[str] = []
    mkts = ["hi-IN", "en-IN"] if language == "hi" else ["en-IN", "en-US"]
    for idx, q in enumerate(queries[:3]):
        mkt = mkts[0] if idx == 0 else mkts[-1]
        rows = _fetch_bing_news_rss(q, mkt=mkt, max_items=8)
        for r in rows:
            if r["image_url"]:
                _add(r["image_url"])
            u = r["url"]
            if u and u not in article_urls and "bing.com" not in urlparse(u).netloc.lower() and "msn.com" not in urlparse(u).netloc.lower():
                article_urls.append(u)
        if len(found) >= max_images:
            break

    if len(found) < max_images and article_urls:
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            futs = [pool.submit(resolve_article_images, u, 7.0, 2) for u in article_urls[:6]]
            for fut in concurrent.futures.as_completed(futs):
                try:
                    for img in fut.result():
                        _add(img)
                except Exception:
                    pass

    # 2. Wikipedia PageImages & Wikimedia Commons for editorial people/places/topics
    if len(found) < max_images:
        for q in queries[:2]:
            if len(found) >= max_images:
                break
            try:
                wp = requests.get(
                    "https://en.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "generator": "search",
                        "gsrsearch": q,
                        "gsrlimit": "5",
                        "prop": "pageimages",
                        "pithumbsize": "1200",
                        "format": "json",
                    },
                    headers={"User-Agent": "IGnewsAutomator/1.0"},
                    timeout=8,
                )
                if wp.status_code == 200:
                    pages = (wp.json().get("query") or {}).get("pages") or {}
                    for page in pages.values():
                        thumb = page.get("thumbnail") or {}
                        u = str(thumb.get("source") or "")
                        if _is_clean_wiki_photo(u, int(thumb.get("width") or 0), int(thumb.get("height") or 0)):
                            _add(u)
            except Exception as exc:
                log.warning("Wikipedia image search failed for '%s': %s", q[:40], exc)

    if len(found) < max_images:
        for q in queries[:2]:
            if len(found) >= max_images:
                break
            try:
                wiki_resp = requests.get(
                    "https://commons.wikimedia.org/w/api.php",
                    params={
                        "action": "query",
                        "generator": "search",
                        "gsrnamespace": "6",
                        "gsrsearch": q,
                        "gsrlimit": "8",
                        "prop": "imageinfo",
                        "iiprop": "url|size|mime",
                        "format": "json",
                    },
                    headers={"User-Agent": "IGnewsAutomator/1.0"},
                    timeout=8,
                )
                if wiki_resp.status_code == 200:
                    pages = (wiki_resp.json().get("query") or {}).get("pages") or {}
                    for page in pages.values():
                        for info in page.get("imageinfo") or []:
                            mime = str(info.get("mime") or "").lower()
                            if mime not in ("image/jpeg", "image/png", "image/webp"):
                                continue
                            u = str(info.get("url") or "")
                            if _is_clean_wiki_photo(u, int(info.get("width") or 0), int(info.get("height") or 0)):
                                _add(u)
            except Exception as exc:
                log.warning("Wikimedia image search failed for '%s': %s", q[:40], exc)

    return found


def enrich_story_from_web_sources(
    story: dict[str, Any],
    language: str = "en",
    max_sources: int = 5,
) -> dict[str, Any]:
    """Search 4-5 internet news sources for the story's keywords to gather facts and real photos."""
    query = _clean_search_query(str(story.get("title") or ""), max_words=9)
    if not query:
        return story

    mkt = "hi-IN" if language == "hi" else "en-IN"
    matched_urls: list[str] = []
    multi_facts: list[str] = []
    sources: list[str] = list(story.get("sources") or [])
    cands: list[str] = list(story.get("image_candidates") or [])
    seen_keys: set[str] = {_image_dedup_key(u) for u in cands if is_valid_image_url(u)}

    def _add_cand(img: str) -> None:
        if not is_valid_image_url(img):
            return
        k = _image_dedup_key(img)
        if k not in seen_keys:
            seen_keys.add(k)
            cands.append(img)

    if is_valid_image_url(story.get("image_url")):
        _add_cand(str(story["image_url"]))

    if story.get("url") and "news.google.com" not in str(story.get("url")).lower():
        matched_urls.append(str(story["url"]))

    news_thumbs: list[str] = []
    rows = _fetch_bing_news_rss(query, mkt=mkt, max_items=max_sources * 2)
    for row in rows:
        src_name = row["source"]
        desc = row["desc"]
        title = row["title"]
        real_url = row["url"]
        if src_name and src_name not in sources:
            sources.append(src_name)
        if desc and len(multi_facts) < max_sources:
            fact_line = f"{src_name or 'News'}: {desc[:220]}"
            if fact_line not in multi_facts:
                multi_facts.append(fact_line)
        elif title and len(multi_facts) < max_sources:
            fact_line = f"{src_name or 'News'}: {title[:180]}"
            if fact_line not in multi_facts:
                multi_facts.append(fact_line)
        if row["image_url"]:
            news_thumbs.append(row["image_url"])
        if real_url and real_url not in matched_urls and "bing.com" not in urlparse(real_url).netloc.lower() and "msn.com" not in urlparse(real_url).netloc.lower():
            matched_urls.append(real_url)
        if len(matched_urls) >= max_sources and len(multi_facts) >= max_sources:
            break

    if matched_urls:
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            futs = [pool.submit(resolve_article_images, u, 7.0, 3) for u in matched_urls[:max_sources]]
            for fut in concurrent.futures.as_completed(futs):
                try:
                    for img in fut.result():
                        _add_cand(img)
                except Exception:
                    pass

    # Add Bing News RSS high-res photos after full article og:images
    for thumb in news_thumbs:
        _add_cand(thumb)

    if len(cands) < 4:
        kw_query = extract_search_keywords(str(story.get("title") or ""), max_words=5)
        for img in search_web_images(query, max_images=8, extra_queries=[kw_query], language=language):
            _add_cand(img)

    story["sources"] = sources[:6]
    story["multi_source_facts"] = multi_facts[:max_sources]
    story["image_candidates"] = cands
    if not is_valid_image_url(story.get("image_url")) and cands:
        story["image_url"] = cands[0]
    if not story.get("summary") and multi_facts:
        story["summary"] = " ".join(multi_facts[:2])[:360]

    log.info(
        "Enriched '%s' from %d source(s) -> %d image candidate(s)",
        query[:45],
        len(story["sources"]),
        len(cands),
    )
    return story
