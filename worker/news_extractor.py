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
    "क्यों", "कैसे", "सच", "सबसे बड़ा", "पहली बार", "वायरल", "चौंकाने", "नया नियम",
    "नियम", "अलर्ट", "करोड़", "लाख", "अरब", "बड़ा बदलाव", "रहस्य",
)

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
        "avatar", "emoji", "badge", "button", "placeholder",
        "/logo", "site-logo", "brand-logo", "default-thumb", "apple-touch-icon",
    )
    return not any(tok in low for tok in bad_tokens)


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    txt = html.unescape(raw)
    if "<" in txt and ">" in txt:
        txt = BeautifulSoup(txt, "html.parser").get_text(" ", strip=True)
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


def resolve_article_images(article_url: str, timeout: float = 8.0, max_images: int = 4) -> list[str]:
    """Collect multiple distinct valid image URLs from an article page."""
    if not article_url or not article_url.startswith(("http://", "https://")):
        return []
    found: list[str] = []
    seen_keys: set[str] = set()

    def _add(cand: str) -> None:
        if len(found) >= max_images or not is_valid_image_url(cand):
            return
        key = cand.split("?", 1)[0].rstrip("/")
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
        for img in soup.select("article img, main img, figure img")[:16]:
            for attr in ("src", "data-src", "data-original"):
                raw = str(img.get(attr) or "").strip()
                if raw:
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
    if not url:
        return []
    out: list[dict[str, Any]] = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=12)
        if resp.status_code != 200 or not resp.content:
            return []
        content_bytes = resp.content
        items_parsed: list[dict[str, str]] = []

        try:
            root = ET.fromstring(content_bytes)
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
            link = str(row["link"] or "").strip()
            if len(title) < 15 or not link:
                continue
            hrs_old, age_label = _parse_pubdate(row["pub"])
            summary = _clean_text(row["summary"])[:360]
            img_u = str(row.get("image_url") or "").strip()
            out.append(
                {
                    "title": title,
                    "summary": summary,
                    "url": link,
                    "source": name,
                    "platform": "website",
                    "hours_old": hrs_old,
                    "age_label": age_label,
                    "engagement_hint": 0,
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

        if matched:
            if item["source"] not in matched["sources"]:
                matched["sources"].append(item["source"])
            if len(item.get("summary", "")) > len(matched.get("summary", "")):
                matched["summary"] = item["summary"]
            matched["hours_old"] = min(matched["hours_old"], float(item.get("hours_old", 6.0)))
            if valid_img:
                if valid_img not in matched["image_candidates"]:
                    matched["image_candidates"].append(valid_img)
                if not matched["image_url"]:
                    matched["image_url"] = valid_img
        else:
            clusters.append(
                {
                    "_tokens": tokens,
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

        stake_hits = sum(1 for kw in PUBLIC_STAKES_TRIGGERS if kw in text)
        if stake_hits:
            score += min(20, stake_hits * 6)
            tags.append("Public & Politics" if language == "en" else "यूपी/दिल्ली/जनता मुद्दा")

        curiosity_hits = sum(1 for kw in CURIOSITY_TRIGGERS if kw in text) + (1 if re.search(r"\d+", text) else 0)
        if curiosity_hits:
            score += min(16, curiosity_hits * 5)
            tags.append("Curiosity / Numbers" if language == "en" else "चौंकाने वाले आंकड़े")

        hrs = cl["hours_old"]
        score += 14 if hrs <= 3 else (9 if hrs <= 8 else (4 if hrs <= 24 else 0))

        final_score = int(round(min(100, max(15, score))))
        if not tags:
            tags.append("Breaking Headline" if language == "en" else "ताज़ा खबर")

        scored.append(
            {
                **cl,
                "language": language,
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


def scrape_news_profile(language: str, feeds: list[dict[str, str]] | None = None, top_count: int = 12) -> list[dict[str, Any]]:
    source_list = feeds or (DEFAULT_HI_FEEDS if language == "hi" else DEFAULT_EN_FEEDS)
    raw_items: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(fetch_single_feed, w) for w in source_list]
        for fut in concurrent.futures.as_completed(futs):
            try:
                raw_items.extend(fut.result())
            except Exception:
                pass

    ranked = score_and_cluster(raw_items, language=language)

    selected: list[dict[str, Any]] = []
    overflow: list[dict[str, Any]] = []
    anchor_counts: dict[str, int] = {}
    generic = STOPWORDS | {"india", "indian", "delhi", "news", "live", "updates", "report", "bjp", "congress", "modi", "rahul", "भारत", "मोदी", "राहुल", "संसद", "दिल्ली", "यूपी", "सरकार"}
    for st in ranked:
        toks = [w for w in _story_tokens(st["title"]) if w not in generic and len(w) >= 5]
        if any(anchor_counts.get(w, 0) >= 3 for w in toks):
            overflow.append(st)
            continue
        selected.append(st)
        for w in toks:
            anchor_counts[w] = anchor_counts.get(w, 0) + 1
        if len(selected) >= top_count:
            break
    if len(selected) < top_count:
        selected.extend(overflow[: top_count - len(selected)])

    enrich_story_images(selected, max_fetch=len(selected))
    log.info("Scraped language=%s -> %d top stories (%d with images)", language, len(selected), sum(1 for s in selected if s.get("image_url")))
    return selected


def _clean_search_query(raw_title: str, max_words: int = 9) -> str:
    cleaned = re.sub(
        r"\s*[-|]\s*(?:Times of India|Indian Express|NDTV|Aaj Tak|BBC.*|Hindustan Times|Decrypt|CoinDesk|News18|Live Hindustan|Amar Ujala|Dainik Jagran).*$",
        "",
        raw_title or "",
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"[\"'`“”‘’!?()\[\]:;]", " ", cleaned)
    words = [w for w in cleaned.split() if len(w) > 1]
    return " ".join(words[:max_words]).strip()


def _extract_bing_real_url(bing_link: str) -> str:
    try:
        parsed = urlparse(bing_link)
        qs = parse_qs(parsed.query)
        if "url" in qs and qs["url"]:
            return unquote(qs["url"][0]).strip()
    except Exception:
        pass
    return bing_link


def _is_preferred_photo_url(url: str) -> bool:
    low = url.lower()
    clipart_tokens = ("pngimg.com", "logosmarcas", "clipart", "vector", "freepik", "shutterstock", "alamy", "istockphoto", "dreamstime", "123rf")
    return not any(tok in low for tok in clipart_tokens)


def search_web_images(query: str, max_images: int = 8) -> list[str]:
    """Search the internet (Bing Images + Wikimedia Commons) for real story photos by keyword."""
    clean_q = _clean_search_query(query, max_words=8)
    if not clean_q:
        return []
    found: list[str] = []
    seen: set[str] = set()

    def _add(u: str) -> None:
        if len(found) >= max_images or not is_valid_image_url(u):
            return
        key = u.split("?", 1)[0].rstrip("/")
        if key not in seen:
            seen.add(key)
            found.append(u)

    try:
        bing_url = f"https://www.bing.com/images/search?q={quote_plus(clean_q)}&qft=+filterui:photo-photo&first=1"
        resp = requests.get(bing_url, headers=HEADERS, timeout=10)
        if resp.status_code == 200 and resp.text:
            murls = re.findall(r"murl&quot;:&quot;(https?://[^&]+?)&quot;", resp.text)
            preferred = [u for u in murls if _is_preferred_photo_url(u)]
            others = [u for u in murls if not _is_preferred_photo_url(u)]
            for u in [*preferred, *others]:
                _add(u)
    except Exception as exc:
        log.warning("Bing image search failed for '%s': %s", clean_q[:50], exc)

    if len(found) < 2:
        try:
            wiki_resp = requests.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrnamespace": "6",
                    "gsrsearch": clean_q,
                    "gsrlimit": "6",
                    "prop": "imageinfo",
                    "iiprop": "url",
                    "format": "json",
                },
                headers={"User-Agent": "IGnewsAutomator/1.0"},
                timeout=8,
            )
            if wiki_resp.status_code == 200:
                pages = (wiki_resp.json().get("query") or {}).get("pages") or {}
                for page in pages.values():
                    for info in page.get("imageinfo") or []:
                        _add(str(info.get("url") or ""))
        except Exception as exc:
            log.warning("Wikimedia image search failed for '%s': %s", clean_q[:50], exc)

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
    rss_url = f"https://www.bing.com/news/search?q={quote_plus(query)}&format=rss&mkt={mkt}"
    matched_urls: list[str] = []
    multi_facts: list[str] = []
    sources: list[str] = list(story.get("sources") or [])
    if story.get("url") and "news.google.com" not in str(story.get("url")).lower():
        matched_urls.append(str(story["url"]))

    try:
        resp = requests.get(rss_url, headers=HEADERS, timeout=10)
        if resp.status_code == 200 and resp.content:
            root = ET.fromstring(resp.content)
            for it in root.findall(".//item")[: max_sources * 2]:
                title = _clean_text(it.findtext("title"))
                desc = _clean_text(it.findtext("description"))
                raw_link = (it.findtext("link") or "").strip()
                real_url = _extract_bing_real_url(raw_link)
                src_name = _clean_text(it.findtext("{http://schemas.microsoft.com/news/2008/01/rss}Source") or it.findtext("source"))
                if not src_name and real_url:
                    src_name = urlparse(real_url).netloc.replace("www.", "")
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
                if real_url and real_url not in matched_urls and "bing.com" not in urlparse(real_url).netloc.lower():
                    matched_urls.append(real_url)
                if len(matched_urls) >= max_sources and len(multi_facts) >= max_sources:
                    break
    except Exception as exc:
        log.warning("Multi-source Bing News enrichment failed for '%s': %s", query[:50], exc)

    cands: list[str] = list(story.get("image_candidates") or [])
    if is_valid_image_url(story.get("image_url")) and story["image_url"] not in cands:
        cands.insert(0, str(story["image_url"]))

    if matched_urls:
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            futs = [pool.submit(resolve_article_images, u, 7.0, 3) for u in matched_urls[:max_sources]]
            for fut in concurrent.futures.as_completed(futs):
                try:
                    for img in fut.result():
                        if img not in cands:
                            cands.append(img)
                except Exception:
                    pass

    if len(cands) < 3:
        for img in search_web_images(query, max_images=8):
            if img not in cands:
                cands.append(img)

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
