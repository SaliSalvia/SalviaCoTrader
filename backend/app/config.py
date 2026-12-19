"""Environment-driven configuration for Bourse Intelligence FastAPI backend.

No secrets are ever hardcoded here; all credentials come from environment variables
or a mounted `.env` file on Runflare.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import List


def _env_bool(key: str, default: bool = False) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except ValueError:
        return default


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except ValueError:
        return default


def _env_list(key: str, default: List[str]) -> List[str]:
    raw = os.getenv(key, "")
    if not raw.strip():
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


def _env_keys(*names: str) -> List[str]:
    """Read one or more API keys from comma-separated env vars (order kept, duplicates removed)."""
    keys: List[str] = []
    for name in names:
        raw = os.getenv(name, "")
        for item in raw.split(","):
            value = item.strip()
            if value and value not in keys:
                keys.append(value)
    return keys


@dataclass(frozen=True)
class Settings:
    app_name: str = "Bourse Intelligence API"
    app_version: str = "2.1.0"
    api_prefix: str = "/api/v1"
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "production"))
    debug: bool = field(default_factory=lambda: _env_bool("DEBUG", False))

    # Storage (Runflare persistent volume at /data)
    db_path: str = field(default_factory=lambda: os.getenv("DB_PATH", "/data/bourse.db"))
    static_dist_dir: str = field(default_factory=lambda: os.getenv("STATIC_DIST_DIR", "/app/static"))
    news_retention_days: int = field(default_factory=lambda: _env_int("NEWS_RETENTION_DAYS", 60))

    # CORS (Android WebView, Capacitor, local dev, and user .ir domain)
    cors_origins: List[str] = field(
        default_factory=lambda: _env_list(
            "CORS_ORIGINS",
            [
                "https://localhost",
                "http://localhost",
                "http://localhost:5173",
                "capacitor://localhost",
                "http://10.0.2.2:8000",
            ],
        )
    )

    # Financial Reality & Risk Constants (TSE)
    buy_commission_rate: float = 0.003712
    sell_commission_and_tax_rate: float = 0.008788
    round_trip_commission_rate: float = 0.0125
    min_safe_gross_upside_pct: float = 2.8
    safe_confluence_threshold: int = 75
    max_risk_per_trade_pct: float = 1.0

    # Rate Limiting & Caching (Protect Runflare IP from Codal blocks)
    codal_min_interval_sec: float = field(default_factory=lambda: _env_float("CODAL_MIN_INTERVAL_SEC", 2.6))
    market_cache_ttl_sec: int = field(default_factory=lambda: _env_int("MARKET_CACHE_TTL_SEC", 240))
    codal_cache_ttl_sec: int = field(default_factory=lambda: _env_int("CODAL_CACHE_TTL_SEC", 1800))
    analysis_cache_ttl_sec: int = field(default_factory=lambda: _env_int("ANALYSIS_CACHE_TTL_SEC", 14400))
    commodity_cache_ttl_sec: int = field(default_factory=lambda: _env_int("COMMODITY_CACHE_TTL_SEC", 1800))

    # Optional External Provider API Keys (Zero-key survival mode supported)
    brsapi_key: str = field(default_factory=lambda: os.getenv("BRSAPI_KEY", "").strip())
    twelvedata_key: str = field(default_factory=lambda: os.getenv("TWELVEDATA_API_KEY", "").strip())

    # Optional free search providers (multiple providers + multiple comma-separated keys each)
    tavily_api_keys: List[str] = field(
        default_factory=lambda: _env_keys("TAVILY_API_KEYS", "TAVILY_API_KEY")
    )
    brave_search_api_keys: List[str] = field(
        default_factory=lambda: _env_keys("BRAVE_SEARCH_API_KEYS", "BRAVE_SEARCH_API_KEY")
    )

    # Optional free AI providers (multiple providers + multiple comma-separated keys each)
    gemini_api_keys: List[str] = field(
        default_factory=lambda: _env_keys("GEMINI_API_KEYS", "GEMINI_API_KEY")
    )
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip())
    groq_api_keys: List[str] = field(
        default_factory=lambda: _env_keys("GROQ_API_KEYS", "GROQ_API_KEY")
    )
    groq_model: str = field(
        default_factory=lambda: os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
    )

    # Optional OpenAI-compatible relay / gateway (Cloudflare Worker or domestic gateway)
    cf_worker_url: str = field(default_factory=lambda: os.getenv("CF_WORKER_URL", "").strip().rstrip("/"))
    cf_worker_secret: str = field(default_factory=lambda: os.getenv("CF_WORKER_SECRET", "").strip())
    ai_model: str = field(default_factory=lambda: os.getenv("AI_MODEL", "gpt-4o-mini").strip())
    domestic_ai_base_url: str = field(
        default_factory=lambda: os.getenv("DOMESTIC_AI_BASE_URL", "").strip().rstrip("/")
    )
    domestic_ai_api_keys: List[str] = field(
        default_factory=lambda: _env_keys("DOMESTIC_AI_API_KEYS", "DOMESTIC_AI_API_KEY")
    )
    domestic_ai_model: str = field(default_factory=lambda: os.getenv("DOMESTIC_AI_MODEL", "gpt-4o-mini").strip())

    @property
    def tavily_api_key(self) -> str:
        """Backward-compatible first Tavily key."""
        return self.tavily_api_keys[0] if self.tavily_api_keys else ""

    @property
    def domestic_ai_api_key(self) -> str:
        """Backward-compatible first OpenAI-compatible gateway key."""
        return self.domestic_ai_api_keys[0] if self.domestic_ai_api_keys else ""

    # Notifications & Backups (Bale Messenger Bot)
    bale_bot_token: str = field(default_factory=lambda: os.getenv("BALE_BOT_TOKEN", "").strip())
    bale_chat_id: str = field(default_factory=lambda: os.getenv("BALE_CHAT_ID", "").strip())

    # Optional MinIO / S3 backup target
    s3_endpoint_url: str = field(default_factory=lambda: os.getenv("S3_ENDPOINT_URL", "").strip())
    s3_bucket: str = field(default_factory=lambda: os.getenv("S3_BUCKET", "").strip())
    s3_access_key: str = field(default_factory=lambda: os.getenv("S3_ACCESS_KEY", "").strip())
    s3_secret_key: str = field(default_factory=lambda: os.getenv("S3_SECRET_KEY", "").strip())

    # Optional API Auth Token (recommended when exposed on public .ir domain)
    api_access_token: str = field(default_factory=lambda: os.getenv("API_ACCESS_TOKEN", "").strip())

    # HTTP Client defaults
    http_timeout_sec: float = field(default_factory=lambda: _env_float("HTTP_TIMEOUT_SEC", 8.0))
    enable_scheduler: bool = field(default_factory=lambda: _env_bool("ENABLE_SCHEDULER", True))
    rss_feeds: List[str] = field(
        default_factory=lambda: _env_list(
            "RSS_FEEDS",
            [
                "https://www.sena.ir/rss",
                "https://www.boursenews.ir/fa/rss/allnews",
                "https://donya-e-eqtesad.com/fa/feeds/?p=Y2F0ZWdvcmllcz0yNw,,",
            ],
        )
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
