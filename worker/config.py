"""Central configuration for IGnews Automator cloud & local pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")
load_dotenv(ROOT_DIR / "worker" / ".env")


DEFAULT_EN_FEEDS = [
    {"name": "Times of India", "url": "https://timesofindia.indiatimes.com/rssfeeds/-2128936835.cms"},
    {"name": "Times of India World", "url": "https://timesofindia.indiatimes.com/rssfeeds/296589292.cms"},
    {"name": "Indian Express", "url": "https://indianexpress.com/section/india/feed/"},
    {"name": "Indian Express World", "url": "https://indianexpress.com/section/world/feed/"},
    {"name": "NDTV India", "url": "https://feeds.feedburner.com/ndtvnews-india-news"},
    {"name": "NDTV World", "url": "https://feeds.feedburner.com/ndtvnews-world-news"},
    {"name": "Hindustan Times", "url": "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml"},
    {"name": "News18 Politics", "url": "https://www.news18.com/commonfeeds/v1/eng/rss/politics.xml"},
    {"name": "Google News India EN", "url": "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"},
]

DEFAULT_HI_FEEDS = [
    {"name": "Aaj Tak", "url": "https://www.aajtak.in/rssfeeds/?id=home"},
    {"name": "Amar Ujala UP", "url": "https://www.amarujala.com/rss/uttar-pradesh.xml"},
    {"name": "Amar Ujala Delhi", "url": "https://www.amarujala.com/rss/delhi-ncr.xml"},
    {"name": "Amar Ujala Haryana", "url": "https://www.amarujala.com/rss/haryana.xml"},
    {"name": "Live Hindustan UP", "url": "https://api.livehindustan.com/feeds/rss/uttar-pradesh/rssfeed.xml"},
    {"name": "Live Hindustan NCR", "url": "https://api.livehindustan.com/feeds/rss/ncr/rssfeed.xml"},
    {"name": "Dainik Jagran", "url": "https://rss.jagran.com/rss/news/national.xml"},
    {"name": "BBC Hindi", "url": "https://feeds.bbci.co.uk/hindi/rss.xml"},
    {"name": "Google News India HI", "url": "https://news.google.com/rss?hl=hi&gl=IN&ceid=IN:hi"},
]


@dataclass
class Settings:
    brand_name: str = os.getenv("BRAND_NAME", "ZENNEWS")
    brand_handle: str = os.getenv("BRAND_HANDLE", "@zennews.daily")
    brand_mark: str = os.getenv("BRAND_MARK", "ZN")

    # Free-tier Text AI keys (in priority order)
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_text_model: str = os.getenv("GEMINI_TEXT_MODEL", "gemini-3.8-flash").strip()
    groq_api_key: str = os.getenv("GROQ_API_KEY", "").strip()
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()

    # Free-tier Character / Image AI keys (optional; Pollinations works with no key!)
    image_ai_provider: str = os.getenv("IMAGE_AI_PROVIDER", "auto").strip().lower()
    hf_api_token: str = os.getenv("HF_API_TOKEN", "").strip()
    cf_account_id: str = os.getenv("CF_ACCOUNT_ID", "").strip()
    cf_api_token: str = os.getenv("CF_API_TOKEN", "").strip()
    gemini_image_model: str = os.getenv("GEMINI_IMAGE_MODEL", "").strip()  # Paid tier only if explicitly set

    # Supabase
    supabase_url: str = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    supabase_service_role_key: str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    supabase_storage_bucket: str = os.getenv("SUPABASE_STORAGE_BUCKET", "ig-media").strip()

    # Meta / Instagram Graph API
    meta_app_id: str = os.getenv("META_APP_ID", "").strip()
    meta_app_secret: str = os.getenv("META_APP_SECRET", "").strip()
    ig_en_user_id: str = os.getenv("IG_EN_USER_ID", "").strip()
    ig_en_access_token: str = os.getenv("IG_EN_ACCESS_TOKEN", "").strip()
    ig_hi_user_id: str = os.getenv("IG_HI_USER_ID", "").strip()
    ig_hi_access_token: str = os.getenv("IG_HI_ACCESS_TOKEN", "").strip()

    # Worker security & behavior
    worker_secret: str = os.getenv("WORKER_SECRET", "").strip()
    posts_per_cycle: int = int(os.getenv("POSTS_PER_CYCLE", "2"))
    reel_duration_seconds: float = float(os.getenv("REEL_DURATION_SECONDS", "8.0"))
    publish_mode: str = os.getenv("PUBLISH_MODE", "reel_and_post").strip().lower()  # reel | post | reel_and_post
    cleanup_storage_after_publish: bool = os.getenv("CLEANUP_STORAGE_AFTER_PUBLISH", "true").lower() == "true"

    # Hourly Scheduler (4 AM to 12 AM / 00:00 IST) & Persistent Error Alerts
    auto_scheduler_enabled: bool = os.getenv("AUTO_SCHEDULER_ENABLED", "true").lower() == "true"
    schedule_start_hour: int = int(os.getenv("SCHEDULE_START_HOUR", "4"))
    schedule_end_hour: int = int(os.getenv("SCHEDULE_END_HOUR", "0"))
    morning_post_hour: int = int(os.getenv("MORNING_POST_HOUR", "7"))
    schedule_timezone: str = os.getenv("SCHEDULE_TIMEZONE", "Asia/Kolkata").strip()
    persistent_error_threshold: int = int(os.getenv("PERSISTENT_ERROR_THRESHOLD", "2"))
    admin_alert_webhook_url: str = os.getenv("ADMIN_ALERT_WEBHOOK_URL", "").strip()

    # Local directories
    extracted_dir: Path = field(default_factory=lambda: ROOT_DIR / "extracted_news")
    output_dir: Path = field(default_factory=lambda: ROOT_DIR / "output_samples")
    music_dir: Path = field(default_factory=lambda: ROOT_DIR / "worker" / "music")
    assets_dir: Path = field(default_factory=lambda: ROOT_DIR / "worker" / "assets")
    data_dir: Path = field(default_factory=lambda: ROOT_DIR / "worker" / "data")

    def ensure_dirs(self) -> None:
        self.extracted_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.music_dir.mkdir(parents=True, exist_ok=True)
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s
