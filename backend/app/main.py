"""Main FastAPI entrypoint for Bourse Intelligence backend (Runflare-optimized)."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import time
from logging.handlers import RotatingFileHandler
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator, Deque, Dict, Optional
from zoneinfo import ZoneInfo

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

from .adapters.bale import BaleAdapter
from .adapters.codal import CodalAdapter
from .adapters.commodities import CommoditiesAdapter
from .adapters.llm import DualPathLLMAdapter
from .adapters.news import NewsAdapter
from .adapters.tsetmc import CandleBar, TsetmcAdapter
from .config import get_settings
from .db import (
    create_compressed_backup,
    delete_all_analysis_cache,
    get_close_on_or_before,
    get_instruments_with_history_gaps,
    get_recent_trading_dates,
    init_db,
    list_active_lots,
    list_market_history_after,
    list_unfinished_ledger_entries,
    prune_local_backups,
    purge_old_news_and_cache,
    update_ledger_eval,
    update_lot_high_water_mark,
    upsert_market_history_rows,
)
from .engines.hot_picks import HotPicksEngine
from .engines.portfolio_risk import evaluate_lots_against_last_prices
from .routers import analysis, health, hot_picks, instruments, ledger, portfolio
from .utils import (
    format_rial_fa,
    is_market_hours,
    jalali_date_int_for,
    net_pnl_pct,
    tehran_now,
    utc_now,
    utc_now_iso,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
# httpx/httpcore log every outgoing URL at INFO, including BrsApi ?key=... and Bale
# bot<TOKEN> URLs. Keep them at WARNING so API keys never reach stdout or bourse.log.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


def configure_file_logging(
    settings=None,
    target_logger: Optional[logging.Logger] = None,
) -> Optional[RotatingFileHandler]:
    """Attach a RotatingFileHandler in LOG_DIR (rotates at LOG_MAX_MB, keeps
    LOG_BACKUP_COUNT files). Returns the handler, or None when LOG_DIR is empty or
    not writable (local dev/tests): logs then stay on stdout only."""
    settings = settings or get_settings()
    if not settings.log_dir:
        return None
    try:
        log_dir = Path(settings.log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "bourse.log"
        probe = log_dir / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        handler = RotatingFileHandler(
            log_path,
            maxBytes=max(100_000, int(settings.log_max_mb) * 1024 * 1024),
            backupCount=max(0, int(settings.log_backup_count)),
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        )
        (target_logger or logging.getLogger()).addHandler(handler)
        return handler
    except OSError:
        return None


_FILE_LOG_HANDLER = configure_file_logging()
logger = logging.getLogger("bourse.main")

# TEDPIX overall index ins_code used as the ledger benchmark
INDEX_INS_CODE = "32097828799138957"


def _bar_to_row(bar: CandleBar) -> Dict[str, float]:
    return {
        "date_int": bar.date_int,
        "open": bar.open,
        "high": bar.high,
        "low": bar.low,
        "close": bar.close,
        "volume": bar.volume,
    }


async def _job_morning_cache_refresh(app: FastAPI) -> None:
    """08:45 Tehran — warm the market-watch cache before the trading session opens."""
    try:
        snapshots = await app.state.tsetmc.fetch_market_watch(force=True)
        logger.info("Morning market watch refresh completed: %d symbols.", len(snapshots))
    except Exception as exc:
        logger.warning("Morning market watch refresh failed: %s", type(exc).__name__)


async def _update_market_history_locked(app: FastAPI) -> tuple[int, int]:
    """Append today's candle for symbols traded today (volume > 0). Caller holds scan_lock."""
    tsetmc: TsetmcAdapter = app.state.tsetmc
    snapshots = await tsetmc.fetch_market_watch(force=True)
    traded = [s for s in snapshots if s.volume > 0]
    symbols_done = 0
    bars_upserted = 0
    for snap in traded:
        bars = await tsetmc.fetch_daily_history(snap.ins_code, days=3, force=True)
        if not bars:
            continue
        # Only the current day's candle is appended here; gaps are healed by the weekly job.
        upserted = upsert_market_history_rows(snap.ins_code, [_bar_to_row(bars[-1])])
        if upserted:
            symbols_done += 1
            bars_upserted += upserted
    # Keep the TEDPIX index history fresh so the two-condition regime can compute EMA50
    # from market_history (never from repeated live calls).
    try:
        index_bars = await tsetmc.fetch_daily_history(INDEX_INS_CODE, days=300, force=True)
        if index_bars:
            upsert_market_history_rows(INDEX_INS_CODE, [_bar_to_row(b) for b in index_bars])
    except Exception as exc:
        logger.warning("Index history update failed: %s", type(exc).__name__)
    return symbols_done, bars_upserted


async def _job_post_close_scan(app: FastAPI) -> None:
    """13:00 Tehran — incremental history update, clear stale analysis cache, refresh hot picks."""
    try:
        async with app.state.scan_lock:
            symbols_done, bars_upserted = await _update_market_history_locked(app)
        purged = delete_all_analysis_cache()
        logger.info(
            "Post-close history update: %d symbols, %d candles; %d cached analyses invalidated.",
            symbols_done,
            bars_upserted,
            purged,
        )
    except Exception as exc:
        logger.warning("Post-close history update failed: %s", type(exc).__name__)
        return

    # Warm the hot-picks cache so the next app visit gets fresh, honest results.
    try:
        async for _ in app.state.hot_picks_engine.stream_hot_picks(force=True):
            pass
    except Exception as exc:
        logger.warning("Post-close hot picks scan failed: %s", type(exc).__name__)


async def _job_weekly_history_gap_fill(app: FastAPI) -> None:
    """Friday — full refresh (60 days) only for symbols that have gaps in recent history."""
    try:
        async with app.state.scan_lock:
            recent = get_recent_trading_dates(limit=5)
            if not recent:
                logger.info("Weekly history gap fill skipped: market_history is empty.")
                return
            codes = get_instruments_with_history_gaps(recent)
            tsetmc: TsetmcAdapter = app.state.tsetmc
            refreshed = 0
            for code in codes:
                bars = await tsetmc.fetch_daily_history(code, days=60, force=True)
                if bars and upsert_market_history_rows(code, [_bar_to_row(b) for b in bars]):
                    refreshed += 1
        logger.info("Weekly history gap fill: %d of %d gap symbols refreshed.", refreshed, len(codes))
    except Exception as exc:
        logger.warning("Weekly history gap fill failed: %s", type(exc).__name__)


def _created_jalali_date(created_at: str, tz_name: str) -> Optional[int]:
    try:
        dt = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return jalali_date_int_for(dt, tz_name)
    except Exception:
        return None


def _eval_return_pct(price_then: int, exit_price: float, settings) -> float:
    return round(
        net_pnl_pct(
            price_then,
            int(round(float(exit_price))),
            settings.buy_commission_rate,
            settings.sell_commission_and_tax_rate,
        ),
        2,
    )


async def _job_evaluate_ledger(app: FastAPI) -> None:
    """Evaluate ALL unfinished ledger picks (no LIMIT) from market_history.

    Phase 3 rules (step 3.2):
      - 5/20/60-day returns use the CLOSE of the 5th/20th/60th trading day after the
        recommendation date (never today's price when the job happens to run).
      - target_hit / stop_hit come from comparing subsequent daily high/low with the
        stored target/stop and keep the first hit date (trading-date int).
      - benchmark is the index return over the same 20-trading-day window.
      - Idempotent: values are filled once via COALESCE and a re-run never overwrites.
      - `evaluated_at` is set when all of 5/20/60-day returns exist.
    """
    settings = get_settings()
    entries = list_unfinished_ledger_entries()
    if not entries:
        return

    updated = 0
    for entry in entries:
        try:
            created_d = _created_jalali_date(str(entry.get("created_at") or ""), settings.tehran_tz)
            price_then = int(entry.get("price_at_rec_rial") or 0)
            if created_d is None or price_then <= 0:
                continue
            ins_code = str(entry["ins_code"])

            new_5: Optional[float] = None
            new_20: Optional[float] = None
            new_60: Optional[float] = None
            new_bench_20: Optional[float] = None
            target_hit: Optional[int] = None
            stop_hit: Optional[int] = None
            target_hit_date: Optional[int] = None
            stop_hit_date: Optional[int] = None
            evaluated_at: Optional[str] = None

            rows_after = list_market_history_after(ins_code, created_d, limit=60)

            if entry.get("eval_5d_return_pct") is None and len(rows_after) >= 5 and rows_after[4].get("close"):
                new_5 = _eval_return_pct(price_then, rows_after[4]["close"], settings)
            if entry.get("eval_20d_return_pct") is None and len(rows_after) >= 20 and rows_after[19].get("close"):
                new_20 = _eval_return_pct(price_then, rows_after[19]["close"], settings)
            if entry.get("eval_60d_return_pct") is None and len(rows_after) >= 60 and rows_after[59].get("close"):
                new_60 = _eval_return_pct(price_then, rows_after[59]["close"], settings)

            if entry.get("benchmark_20d_pct") is None:
                idx_base = get_close_on_or_before(INDEX_INS_CODE, created_d)
                idx_after = list_market_history_after(INDEX_INS_CODE, created_d, limit=20)
                if idx_base and len(idx_after) >= 20 and idx_after[19].get("close"):
                    idx_end = float(idx_after[19]["close"])
                    new_bench_20 = round(((idx_end - idx_base) / idx_base) * 100.0, 2)

            # Target/stop touch detection (first touch only; conservative data: daily high/low).
            if entry.get("target_hit") is None or entry.get("stop_hit") is None:
                target_level = float(entry.get("target_rial") or 0)
                stop_level = float(entry.get("stop_loss_rial") or 0)
                th: Optional[int] = None
                sh: Optional[int] = None
                thd: Optional[int] = None
                shd: Optional[int] = None
                for bar in rows_after:
                    high = float(bar.get("high") or 0)
                    low = float(bar.get("low") or 0)
                    if th is None and target_level > 0 and high >= target_level:
                        th = 1
                        thd = int(bar["d_even"])
                    if sh is None and stop_level > 0 and low > 0 and low <= stop_level:
                        sh = 1
                        shd = int(bar["d_even"])
                    if (th is not None or target_level <= 0) and (sh is not None or stop_level <= 0):
                        break
                conclusive = len(rows_after) >= 60
                if th is not None or sh is not None or conclusive:
                    if entry.get("target_hit") is None:
                        target_hit = th if th is not None else 0
                    if entry.get("stop_hit") is None:
                        stop_hit = sh if sh is not None else 0
                    target_hit_date = thd
                    stop_hit_date = shd

            # evaluated_at once every return horizon has a value (old or freshly computed).
            final_5 = entry.get("eval_5d_return_pct") if entry.get("eval_5d_return_pct") is not None else new_5
            final_20 = entry.get("eval_20d_return_pct") if entry.get("eval_20d_return_pct") is not None else new_20
            final_60 = entry.get("eval_60d_return_pct") if entry.get("eval_60d_return_pct") is not None else new_60
            if (
                entry.get("evaluated_at") is None
                and final_5 is not None
                and final_20 is not None
                and final_60 is not None
            ):
                evaluated_at = utc_now_iso()

            if any(
                v is not None
                for v in (
                    new_5,
                    new_20,
                    new_60,
                    new_bench_20,
                    target_hit,
                    stop_hit,
                    target_hit_date,
                    stop_hit_date,
                    evaluated_at,
                )
            ):
                update_ledger_eval(
                    entry_id=str(entry["id"]),
                    eval_5d=new_5,
                    eval_20d=new_20,
                    eval_60d=new_60,
                    benchmark_20d=new_bench_20,
                    target_hit=target_hit,
                    stop_hit=stop_hit,
                    target_hit_date=target_hit_date,
                    stop_hit_date=stop_hit_date,
                    evaluated_at=evaluated_at,
                )
                updated += 1
        except Exception:
            continue
    logger.info("Ledger evaluation: %d unfinished entries checked, %d updated.", len(entries), updated)


async def _job_portfolio_stop_loss_check(app: FastAPI) -> None:
    """Per-lot stop-loss check using the stored stop-loss (no re-analysis of technicals).

    Runs only during configured Tehran market hours. Updates each lot's high-water mark
    and sends a Bale alert when last_price <= stored stop_loss_rial.
    """
    settings = get_settings()
    now_local = tehran_now(settings.tehran_tz)
    if not is_market_hours(
        now_local,
        settings.market_open_time,
        settings.market_close_time,
        settings.market_weekdays,
    ):
        return

    lots = list_active_lots()
    if not lots:
        return

    tsetmc: TsetmcAdapter = app.state.tsetmc
    snapshots = await tsetmc.fetch_market_watch(force=True)
    last_price_by_code = {
        s.ins_code: int(s.last_price_rial) for s in snapshots if s.last_price_rial > 0
    }
    evaluation = evaluate_lots_against_last_prices(lots, last_price_by_code, format_rial_fa)
    for lot_id, new_hwm in evaluation.high_water_updates.items():
        update_lot_high_water_mark(lot_id, new_hwm)

    bale: BaleAdapter = app.state.bale
    if evaluation.alerts and bale.is_configured():
        await bale.send_message("هشدار حد ضرر سبد:\n" + "\n".join(evaluation.alerts))


async def _job_nightly_maintenance(app: FastAPI) -> None:
    """23:30 Tehran — purge old news/cache, ship compressed SQLite backup to Bale and
    enforce the disk budget: delete the gz after a successful send and keep at most
    BACKUP_MAX_LOCAL (default 3) local backup files."""
    settings = get_settings()
    try:
        removed = purge_old_news_and_cache(settings.news_retention_days)
        logger.info("Purged %d expired news clusters.", removed)
    except Exception as exc:
        logger.warning("Cleanup job error: %s", exc)

    bale: BaleAdapter = app.state.bale
    if bale.is_configured():
        gz_path = ""
        sent_ok = False
        try:
            gz_path = create_compressed_backup()
            sent_ok = await bale.send_backup_file(
                gz_path,
                caption=f"پشتیبان شبانه پایگاه داده تحلیلگر شخصی ({utc_now().strftime('%Y-%m-%d %H:%M UTC')})",
            )
        except Exception as exc:
            logger.warning("Nightly backup job error: %s", exc)
        finally:
            # Local gz is removed only after a successful send; failed sends stay for the
            # next attempt, and the local folder never keeps more than the configured cap.
            if sent_ok and gz_path and os.path.exists(gz_path):
                try:
                    os.remove(gz_path)
                except OSError:
                    pass
    try:
        pruned = prune_local_backups(settings.backup_max_local)
        if pruned:
            logger.info("Pruned %d old local backups (keep=%d).", pruned, settings.backup_max_local)
    except Exception as exc:
        logger.warning("Backup prune error: %s", exc)


def create_app() -> FastAPI:
    settings = get_settings()
    prefix = settings.api_prefix

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Production must never start without a bearer token.
        if settings.environment == "production" and not settings.api_access_token:
            raise RuntimeError("API_ACCESS_TOKEN is required in production")

        init_db()

        # One shared connection pool for every adapter (closed on shutdown).
        shared_client = httpx.AsyncClient(
            timeout=settings.http_timeout_sec,
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            follow_redirects=True,
        )
        app.state.http_client = shared_client
        app.state.scan_lock = asyncio.Lock()
        app.state.tsetmc = TsetmcAdapter(client=shared_client)
        app.state.codal = CodalAdapter(client=shared_client)
        app.state.commodities = CommoditiesAdapter(client=shared_client)
        app.state.news = NewsAdapter(client=shared_client)
        app.state.llm = DualPathLLMAdapter(client=shared_client)
        app.state.bale = BaleAdapter(client=shared_client)
        app.state.hot_picks_engine = HotPicksEngine(
            tsetmc=app.state.tsetmc,
            codal=app.state.codal,
            commodities=app.state.commodities,
            news=app.state.news,
            llm=app.state.llm,
            scan_lock=app.state.scan_lock,
        )

        scheduler: AsyncIOScheduler | None = None
        if settings.enable_scheduler:
            # Iran has no DST since 2022; zoneinfo still resolves the correct offset.
            scheduler = AsyncIOScheduler(timezone=ZoneInfo(settings.tehran_tz))
            scheduler.add_job(
                _job_morning_cache_refresh,
                "cron",
                hour=8,
                minute=45,
                args=[app],
                id="morning_refresh",
                max_instances=1,
                coalesce=True,
            )
            scheduler.add_job(
                _job_post_close_scan,
                "cron",
                hour=13,
                minute=0,
                args=[app],
                id="post_close_scan",
                max_instances=1,
                coalesce=True,
            )
            scheduler.add_job(
                _job_evaluate_ledger,
                "cron",
                hour=14,
                minute=0,
                args=[app],
                id="ledger_eval",
                max_instances=1,
                coalesce=True,
            )
            scheduler.add_job(
                _job_nightly_maintenance,
                "cron",
                hour=23,
                minute=30,
                args=[app],
                id="nightly_backup",
                max_instances=1,
                coalesce=True,
            )
            scheduler.add_job(
                _job_weekly_history_gap_fill,
                "cron",
                day_of_week="fri",
                hour=10,
                minute=0,
                args=[app],
                id="weekly_history_gap_fill",
                max_instances=1,
                coalesce=True,
            )
            scheduler.add_job(
                _job_portfolio_stop_loss_check,
                "interval",
                minutes=20,
                args=[app],
                id="stop_loss_watch",
                max_instances=1,
                coalesce=True,
            )
            scheduler.start()
            logger.info("APScheduler started (timezone=%s) with 6 maintenance jobs.", settings.tehran_tz)

        try:
            yield
        finally:
            if scheduler and scheduler.running:
                scheduler.shutdown(wait=False)
            await shared_client.aclose()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/docs" if settings.debug else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    # Explicit CORS origins only — no origin regex/wildcard.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )

    # In-memory sliding-window rate limit for /analysis and /hot-picks, keyed per token.
    rate_buckets: Dict[str, Deque[float]] = {}
    rate_lock = asyncio.Lock()
    rate_limit = max(1, settings.api_rate_limit_per_minute)
    rate_window_sec = 60.0
    protected_prefixes = (f"{prefix}/analysis", f"{prefix}/hot-picks")

    def _rate_key(request: Request) -> str:
        auth_header = request.headers.get("Authorization", "")
        token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
        if token:
            return "tok:" + hashlib.sha256(token.encode("utf-8")).hexdigest()
        host = request.client.host if request.client else "unknown"
        return f"ip:{host}"

    # Registered BEFORE auth so the auth middleware stays outermost (401 for bad tokens).
    @app.middleware("http")
    async def rate_limit_middleware(request: Request, call_next):
        path = request.url.path
        if request.method == "OPTIONS" or not any(
            path == p or path.startswith(p + "/") for p in protected_prefixes
        ):
            return await call_next(request)
        now = time.monotonic()
        key = _rate_key(request)
        async with rate_lock:
            bucket = rate_buckets.get(key)
            if bucket is None:
                bucket = deque()
                rate_buckets[key] = bucket
            while bucket and now - bucket[0] >= rate_window_sec:
                bucket.popleft()
            if len(bucket) >= rate_limit:
                retry_after = max(1, int(rate_window_sec - (now - bucket[0])))
                return JSONResponse(
                    status_code=429,
                    content={"detail": "تعداد درخواست‌ها بیش از حد مجاز است؛ کمی بعد دوباره تلاش کنید."},
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)
            if len(rate_buckets) > 1024:
                stale_keys = [k for k, v in rate_buckets.items() if not v or now - v[-1] >= rate_window_sec]
                for k in stale_keys:
                    if k != key:
                        rate_buckets.pop(k, None)
        return await call_next(request)

    if settings.api_access_token:
        expected_token = settings.api_access_token

        @app.middleware("http")
        async def bearer_auth_middleware(request: Request, call_next):
            path = request.url.path
            # Health check, preflight, and static assets stay accessible
            if (
                request.method == "OPTIONS"
                or path == f"{prefix}/system/health"
                or not path.startswith(prefix)
            ):
                return await call_next(request)

            auth_header = request.headers.get("Authorization", "")
            token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
            if not token or not hmac.compare_digest(token, expected_token):
                return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
            return await call_next(request)

    app.include_router(health.router, prefix=prefix)
    app.include_router(portfolio.router, prefix=prefix)
    app.include_router(instruments.router, prefix=prefix)
    app.include_router(analysis.router, prefix=prefix)
    app.include_router(hot_picks.router, prefix=prefix)
    app.include_router(ledger.router, prefix=prefix)

    # Optional static SPA bundle serving (if built into STATIC_DIST_DIR)
    dist_dir = Path(settings.static_dist_dir)
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and dist_dir.resolve() in candidate.parents:
                return FileResponse(str(candidate))
            index_file = dist_dir / "index.html"
            if index_file.is_file():
                return FileResponse(str(index_file))
            return JSONResponse(status_code=404, content={"detail": "Not found"})

    return app


app = create_app()
