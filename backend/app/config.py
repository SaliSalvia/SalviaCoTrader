"""Environment-driven configuration for Bourse Intelligence FastAPI backend.

No secrets are ever hardcoded here; all credentials come from environment variables
or a mounted `.env` file on Runflare.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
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


@dataclass(frozen=True)
class Settings:
    app_name: str = "Bourse Intelligence API"
    app_version: str = "2.2.0"
    api_prefix: str = "/api/v1"
    # Production deployments MUST set ENVIRONMENT=production explicitly and provide
    # API_ACCESS_TOKEN; startup refuses to run production without a token. When the
    # variable is unset (local dev, CI smoke tests) the app runs in development mode.
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "development").strip().lower())
    debug: bool = field(default_factory=lambda: _env_bool("DEBUG", False))

    # Storage (Runflare persistent volume at /data)
    db_path: str = field(default_factory=lambda: os.getenv("DB_PATH", "/data/bourse.db"))
    # Optional SPA static bundle. Default resolves next to the package root
    # (backend/static locally, /app/static inside the Docker image where
    # backend/app is copied to /app/app) instead of a hardcoded /app/static,
    # so hosts that happen to have an unrelated /app directory never break
    # startup or tests.
    static_dist_dir: str = field(
        default_factory=lambda: os.getenv("STATIC_DIST_DIR", "")
        or str(Path(__file__).resolve().parent.parent / "static")
    )
    news_retention_days: int = field(default_factory=lambda: _env_int("NEWS_RETENTION_DAYS", 60))

    # CORS: explicit origin list only (no wildcard/regex).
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

    # Phase 2 deterministic signal filters (configurable via env)
    min_value_rial: int = field(default_factory=lambda: _env_int("MIN_VALUE_RIAL", 5_000_000_000))
    max_stop_dist_pct: float = field(default_factory=lambda: _env_float("MAX_STOP_DIST_PCT", 8.0))
    min_history_candles: int = 120
    min_rr_after_fees: float = 1.5
    trailing_atr_multiple: float = 2.0

    # Phase 3 honest ledger: the experimental label stays ON by default; it is the
    # project owner's explicit decision (documented in the Phase 3 report) that turns
    # it off — never an automatic threshold.
    ledger_experimental_label: bool = field(
        default_factory=lambda: os.getenv("LEDGER_EXPERIMENTAL_LABEL", "true").strip().lower()
        in ("1", "true", "yes", "on")
    )

    # Phase 3 disk budget (Runflare 2.9 GB): rotated local backups and logs.
    # Nightly gz backups are kept locally ONLY when the Bale send fails (max 3);
    # logs rotate via RotatingFileHandler inside the container.
    backup_dir: str = field(default_factory=lambda: os.getenv("BACKUP_DIR", "/data/backups"))
    local_backup_max_files: int = field(default_factory=lambda: _env_int("LOCAL_BACKUP_MAX_FILES", 3))
    log_dir: str = field(default_factory=lambda: os.getenv("LOG_DIR", "/data/logs"))
    log_max_mb: int = field(default_factory=lambda: _env_int("LOG_MAX_MB", 5))
    log_backup_count: int = field(default_factory=lambda: _env_int("LOG_BACKUP_COUNT", 3))

    # Tehran market calendar (all configurable; verify official exchange hours before deploy)
    tehran_tz: str = field(default_factory=lambda: os.getenv("TEHRAN_TZ", "Asia/Tehran"))
    market_open_time: str = field(default_factory=lambda: os.getenv("MARKET_OPEN_TIME", "09:00"))
    market_close_time: str = field(default_factory=lambda: os.getenv("MARKET_CLOSE_TIME", "12:30"))
    market_weekdays: List[str] = field(
        default_factory=lambda: _env_list("MARKET_WEEKDAYS", ["sat", "sun", "mon", "tue", "wed"])
    )
    # Endpoint rate limiting (in-memory, per bearer token)
    api_rate_limit_per_minute: int = field(default_factory=lambda: _env_int("API_RATE_LIMIT_PER_MINUTE", 60))
    # Minimum spacing between requests to cdn.tsetmc.com (anti-block)
    tsetmc_min_interval_sec: float = field(default_factory=lambda: _env_float("TSETMC_MIN_INTERVAL_SEC", 0.5))

    # Rate Limiting & Caching (Protect Runflare IP from Codal blocks)
    codal_min_interval_sec: float = field(default_factory=lambda: _env_float("CODAL_MIN_INTERVAL_SEC", 2.6))
    market_cache_ttl_sec: int = field(default_factory=lambda: _env_int("MARKET_CACHE_TTL_SEC", 240))
    codal_cache_ttl_sec: int = field(default_factory=lambda: _env_int("CODAL_CACHE_TTL_SEC", 1800))
    analysis_cache_ttl_sec: int = field(default_factory=lambda: _env_int("ANALYSIS_CACHE_TTL_SEC", 14400))
    commodity_cache_ttl_sec: int = field(default_factory=lambda: _env_int("COMMODITY_CACHE_TTL_SEC", 1800))

    # Optional External Provider API Keys (Zero-key survival mode supported)
    brsapi_key: str = field(default_factory=lambda: os.getenv("BRSAPI_KEY", "").strip())
    twelvedata_key: str = field(default_factory=lambda: os.getenv("TWELVEDATA_API_KEY", "").strip())
    exa_api_key: str = field(default_factory=lambda: os.getenv("EXA_API_KEY", "").strip())
    tavily_api_key: str = field(default_factory=lambda: os.getenv("TAVILY_API_KEY", "").strip())

    # Dual-Path AI Adapter
    cf_worker_url: str = field(default_factory=lambda: os.getenv("CF_WORKER_URL", "").strip().rstrip("/"))
    cf_worker_secret: str = field(default_factory=lambda: os.getenv("CF_WORKER_SECRET", "").strip())
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip())
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", "").strip())
    domestic_ai_base_url: str = field(
        default_factory=lambda: os.getenv("DOMESTIC_AI_BASE_URL", "").strip().rstrip("/")
    )
    domestic_ai_api_key: str = field(default_factory=lambda: os.getenv("DOMESTIC_AI_API_KEY", "").strip())
    domestic_ai_model: str = field(default_factory=lambda: os.getenv("DOMESTIC_AI_MODEL", "gpt-4o-mini").strip())

    # Notifications & Backups (Bale Messenger Bot)
    bale_bot_token: str = field(default_factory=lambda: os.getenv("BALE_BOT_TOKEN", "").strip())
    bale_chat_id: str = field(default_factory=lambda: os.getenv("BALE_CHAT_ID", "").strip())

    # Optional MinIO / S3 backup target
    s3_endpoint_url: str = field(default_factory=lambda: os.getenv("S3_ENDPOINT_URL", "").strip())
    s3_bucket: str = field(default_factory=lambda: os.getenv("S3_BUCKET", "").strip())
    s3_access_key: str = field(default_factory=lambda: os.getenv("S3_ACCESS_KEY", "").strip())
    s3_secret_key: str = field(default_factory=lambda: os.getenv("S3_SECRET_KEY", "").strip())

    # Mandatory Bearer token in production (startup fails when ENVIRONMENT=production and empty)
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
