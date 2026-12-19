"""Main FastAPI entrypoint for Bourse Intelligence backend (Runflare-optimized)."""
from __future__ import annotations

import hmac
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator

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
from .adapters.tsetmc import TsetmcAdapter
from .config import get_settings
from .db import (
    create_compressed_backup,
    init_db,
    list_active_lots,
    list_ledger_entries,
    purge_old_news_and_cache,
    update_ledger_eval,
)
from .engines.hot_picks import HotPicksEngine
from .engines.technical import analyze_technicals
from .routers import analysis, health, hot_picks, instruments, ledger, portfolio
from .utils import format_rial_fa, net_pnl_pct, utc_now

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("bourse.main")


async def _job_nightly_maintenance(app: FastAPI) -> None:
    """Purge old news/cache and ship compressed SQLite WAL backup to Bale."""
    settings = get_settings()
    try:
        removed = purge_old_news_and_cache(settings.news_retention_days)
        logger.info("Purged %d expired news clusters.", removed)
    except Exception as exc:
        logger.warning("Cleanup job error: %s", exc)

    bale: BaleAdapter = app.state.bale
    if bale.is_configured():
        gz_path = ""
        try:
            gz_path = create_compressed_backup()
            await bale.send_backup_file(
                gz_path,
                caption=f"پشتیبان شبانه پایگاه داده تحلیلگر شخصی ({utc_now().strftime('%Y-%m-%d %H:%M UTC')})",
            )
        except Exception as exc:
            logger.warning("Nightly backup job error: %s", exc)
        finally:
            if gz_path and os.path.exists(gz_path):
                try:
                    os.remove(gz_path)
                except OSError:
                    pass


async def _job_evaluate_ledger(app: FastAPI) -> None:
    """Compute honest 5/20/60-day net returns (after 1.25% TSE fee) for recorded picks."""
    settings = get_settings()
    tsetmc: TsetmcAdapter = app.state.tsetmc
    now = utc_now()
    entries = list_ledger_entries(limit=120)
    if not entries:
        return

    snapshots = await tsetmc.fetch_market_watch()
    snap_map = {s.ins_code: s for s in snapshots}

    # Fetch real 20-trading-day return for overall index proxy (TEDPIX: 32097828799138957)
    bench_20d: float | None = None
    try:
        idx_bars = await tsetmc.fetch_daily_history("32097828799138957", days=30)
        if len(idx_bars) >= 21 and idx_bars[-21].close > 0:
            bench_20d = round(((idx_bars[-1].close - idx_bars[-21].close) / idx_bars[-21].close) * 100.0, 2)
    except Exception:
        bench_20d = None

    for entry in entries:
        try:
            created = datetime.fromisoformat(str(entry["created_at"]).replace("Z", "+00:00"))
            age_days = (now - created.astimezone(timezone.utc)).days
            if age_days < 5:
                continue
            snap = snap_map.get(str(entry["ins_code"]))
            if not snap or snap.close_price_rial <= 0:
                continue
            price_then = int(entry["price_at_rec_rial"])
            net_ret = round(
                net_pnl_pct(
                    price_then,
                    snap.close_price_rial,
                    settings.buy_commission_rate,
                    settings.sell_commission_and_tax_rate,
                ),
                2,
            )
            update_ledger_eval(
                entry_id=str(entry["id"]),
                eval_5d=net_ret if age_days >= 5 and entry.get("eval_5d_return_pct") is None else None,
                eval_20d=net_ret if age_days >= 20 and entry.get("eval_20d_return_pct") is None else None,
                eval_60d=net_ret if age_days >= 60 and entry.get("eval_60d_return_pct") is None else None,
                benchmark_20d=bench_20d if age_days >= 20 and entry.get("benchmark_20d_pct") is None else None,
            )
        except Exception:
            continue


async def _job_portfolio_stop_loss_check(app: FastAPI) -> None:
    """Alert on Bale if any active holding breaches its ATR stop-loss during market hours."""
    bale: BaleAdapter = app.state.bale
    if not bale.is_configured():
        return

    # Tehran trading hours: Sat–Wed 09:00–12:30 IRST (UTC+3:30 => ~05:30–09:00 UTC)
    now_utc = utc_now()
    # Python weekday: Mon=0..Sun=6; Tehran Sat-Wed is {5, 6, 0, 1, 2}
    if now_utc.weekday() not in {5, 6, 0, 1, 2}:
        return
    hhmm = now_utc.hour * 100 + now_utc.minute
    if not (530 <= hhmm <= 915):
        return

    lots = list_active_lots()
    if not lots:
        return

    tsetmc: TsetmcAdapter = app.state.tsetmc
    snapshots = await tsetmc.fetch_market_watch()
    snap_map = {s.ins_code: s for s in snapshots}
    seen_codes = set()
    alerts = []

    for lot in lots:
        code = str(lot["ins_code"])
        if code in seen_codes:
            continue
        seen_codes.add(code)
        snap = snap_map.get(code)
        if not snap or snap.is_halted or snap.close_price_rial <= 0:
            continue
        bars = await tsetmc.fetch_daily_history(code, days=60)
        tech = analyze_technicals(bars, snap.close_price_rial, snap.volume_ratio)
        if snap.close_price_rial <= tech.atr_stop_loss_rial:
            alerts.append(
                f"⚠️ {snap.ticker}: قیمت {format_rial_fa(snap.close_price_rial)} ریال "
                f"به حد ضرر ATR ({format_rial_fa(tech.atr_stop_loss_rial)} ریال) رسیده است."
            )

    if alerts:
        await bale.send_message("هشدار ضدضرر سبد:\n" + "\n".join(alerts))


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        init_db()

        app.state.tsetmc = TsetmcAdapter()
        app.state.codal = CodalAdapter()
        app.state.commodities = CommoditiesAdapter()
        app.state.news = NewsAdapter()
        app.state.llm = DualPathLLMAdapter()
        app.state.bale = BaleAdapter()
        app.state.hot_picks_engine = HotPicksEngine(
            tsetmc=app.state.tsetmc,
            codal=app.state.codal,
            commodities=app.state.commodities,
            news=app.state.news,
            llm=app.state.llm,
        )

        scheduler: AsyncIOScheduler | None = None
        if settings.enable_scheduler:
            scheduler = AsyncIOScheduler(timezone="UTC")
            scheduler.add_job(_job_nightly_maintenance, "cron", hour=20, minute=30, args=[app], id="nightly_backup")
            scheduler.add_job(_job_evaluate_ledger, "cron", hour=10, minute=15, args=[app], id="ledger_eval")
            scheduler.add_job(_job_portfolio_stop_loss_check, "interval", minutes=20, args=[app], id="stop_loss_watch")
            scheduler.start()
            logger.info("APScheduler started with 3 lightweight maintenance jobs.")

        try:
            yield
        finally:
            if scheduler and scheduler.running:
                scheduler.shutdown(wait=False)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/docs" if settings.debug else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=r"^https://([a-z0-9-]+\.)*[a-z0-9-]+\.ir$",
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )

    if settings.api_access_token:
        expected_token = settings.api_access_token

        @app.middleware("http")
        async def bearer_auth_middleware(request: Request, call_next):
            path = request.url.path
            # Health check, preflight, and static assets stay accessible
            if (
                request.method == "OPTIONS"
                or path == f"{settings.api_prefix}/system/health"
                or not path.startswith(settings.api_prefix)
            ):
                return await call_next(request)

            auth_header = request.headers.get("Authorization", "")
            token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
            if not token or not hmac.compare_digest(token, expected_token):
                return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
            return await call_next(request)

    prefix = settings.api_prefix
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
