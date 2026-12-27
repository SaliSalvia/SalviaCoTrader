"""Single-symbol dual-role (Buyer + Holder) analysis endpoint with 4h cache.

Phase 2: builds the canonical `SignalContract` through `signal_engine.evaluate_signal`
(7 deterministic filters, real swing-pivot target/stop, fixed confluence weights), then
builds the dual-role cards on top of that evaluation.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Query, Request

from ..adapters.tsetmc import CandleBar
from ..config import get_settings
from ..db import (
    get_cached_analysis,
    get_recent_trading_dates,
    insert_ledger_entry,
    list_active_lots,
    list_flow_history,
    list_market_history,
    save_news_cluster,
    set_cached_analysis,
)
from ..engines.decision import evaluate_dual_role_analysis
from ..engines.fundamental import evaluate_fundamentals
from ..engines.hot_picks import INDEX_INS_CODE, detect_market_regime
from ..engines.rumor_verifier import verify_and_cluster_news
from ..engines.signal_engine import evaluate_signal, index_return_20d_pct
from ..schemas import SymbolAnalysisResponse
from ..utils import jalali_date_int_for, stable_hash, tehran_now, utc_now_iso

router = APIRouter(prefix="/analysis", tags=["analysis"])


def _history_to_bars(rows) -> list[CandleBar]:
    return [
        CandleBar(
            date_int=int(r["d_even"]),
            open=float(r["open"] or 0.0),
            high=float(r["high"] or 0.0),
            low=float(r["low"] or 0.0),
            close=float(r["close"] or 0.0),
            volume=float(r["volume"] or 0.0),
        )
        for r in rows
        if r.get("close") is not None
    ]


@router.post("/{ins_code}", response_model=SymbolAnalysisResponse)
async def analyze_symbol(
    ins_code: str,
    request: Request,
    force: bool = Query(default=False),
    horizon: str = Query(default="SHORT", pattern="^(SHORT|MEDIUM)$"),
) -> SymbolAnalysisResponse:
    clean_code = ins_code.strip()
    if not clean_code or len(clean_code) > 64 or not clean_code.isalnum():
        raise HTTPException(status_code=400, detail="Invalid ins_code format.")

    settings = get_settings()
    owned_lots = list_active_lots(ins_code=clean_code)
    lots_fingerprint = stable_hash(
        "|".join(
            f"{l['id']}:{l['quantity']}:{l['buy_price_rial']}:{l.get('stop_loss_rial')}:{l.get('high_water_mark_rial')}"
            for l in owned_lots
        ),
        length=8,
    )
    # v3: fingerprint now includes trailing-stop fields so PATCH stop-loss invalidates cache.
    cache_key = f"analysis:v3:{horizon}:{clean_code}:{lots_fingerprint}"

    if not force:
        cached = get_cached_analysis(cache_key)
        if cached:
            return SymbolAnalysisResponse.model_validate(cached)

    tsetmc = request.app.state.tsetmc
    codal = request.app.state.codal
    commodities = request.app.state.commodities
    news_adapter = request.app.state.news

    snapshot = await tsetmc.fetch_symbol_snapshot(clean_code)
    if snapshot is None:
        raise HTTPException(
            status_code=404,
            detail="Symbol not found in upstream market sources (TSETMC / BrsApi).",
        )

    watch = await tsetmc.fetch_market_watch(force=False)
    sector_pes = [
        s.pe
        for s in watch
        if snapshot.sector_name
        and s.sector_name == snapshot.sector_name
        and s.pe is not None
        and 0.5 < s.pe < 60.0
    ]
    # Fewer than 3 industry peers -> honest None (never a default 7.2)
    sector_pe = round(sum(sector_pes) / float(len(sector_pes)), 2) if len(sector_pes) >= 3 else None

    bars_raw, codal_result, raw_news, macro = await asyncio.gather(
        tsetmc.fetch_daily_history(clean_code, days=160),
        codal.fetch_recent_disclosures_checked(snapshot.ticker, limit=8),
        news_adapter.fetch_symbol_news(snapshot.ticker, snapshot.company_name),
        commodities.get_macro_snapshot(),
    )
    bars = bars_raw or _history_to_bars(list_market_history(clean_code, limit=160))

    index_bars = list_market_history(INDEX_INS_CODE, limit=400)
    regime = detect_market_regime(watch, index_bars)
    fund = evaluate_fundamentals(snapshot.market_type, snapshot.pe, sector_pe, codal_result.disclosures)
    verified_news = verify_and_cluster_news(raw_news, codal_result.disclosures)
    macro_score = macro.sector_score(snapshot.sector_name)

    signal_eval = evaluate_signal(
        snapshot,
        bars,
        horizon=horizon,  # type: ignore[arg-type]
        codal=codal_result,
        news=verified_news,
        fund=fund,
        macro_score=macro_score,
        regime_defensive=(regime.state == "BEARISH_DEFENSIVE"),
        index_return_20d_pct=index_return_20d_pct(index_bars),
        flow_history=list_flow_history(clean_code, limit=6),
        recent_trading_dates=get_recent_trading_dates(limit=7),
        today_jalali=jalali_date_int_for(tehran_now(settings.tehran_tz), settings.tehran_tz),
        market_weekdays=settings.market_weekdays,
        settings=settings,
    )

    # Persist verified news clusters for 60-day auditing (evidence only)
    for item in verified_news.items:
        chash = stable_hash(item.title, 16)
        save_news_cluster(
            {
                "id": stable_hash(f"{clean_code}:{chash}", 20),
                "ins_code": clean_code,
                "cluster_hash": chash,
                "title_fa": item.title,
                "summary_fa": item.title,
                "source_name": "CODAL" if item.tier == "OFFICIAL_CODAL" else "NEWS_CLUSTER",
                "source_url": item.url,
                "source_tier": item.tier,
                "impact_direction": item.impact,
                "corroboration_count": item.corroboration_count,
                "published_at_utc": utc_now_iso(),
            }
        )

    response = evaluate_dual_role_analysis(
        snapshot=snapshot,
        tech=signal_eval.technical,
        fund=fund,
        news=verified_news,
        macro_score=macro_score,
        owned_lots=owned_lots,
        signal_eval=signal_eval,
    )

    set_cached_analysis(
        cache_key=cache_key,
        payload=response.model_dump(),
        market_regime=regime.state,
        ttl_seconds=settings.analysis_cache_ttl_sec,
    )

    # Log honest recommendation ledger entry once per symbol/day/horizon
    day_stamp = utc_now_iso()[:10]
    stop_for_ledger = response.buyer_card.stop_loss_rial if response.buyer_card.stop_loss_rial > 0 else None
    target_for_ledger = response.buyer_card.target_rial if response.buyer_card.target_rial > 0 else None
    insert_ledger_entry(
        {
            "id": stable_hash(f"{day_stamp}:ANALYSIS:{horizon}:{clean_code}", 20),
            "source_type": "ANALYSIS",
            "ins_code": clean_code,
            "ticker": snapshot.ticker,
            "role": "HOLDER" if owned_lots else "BUYER",
            "action_code": response.signal.action,
            "confluence_score": response.metrics_3d.confluence_score,
            "price_at_rec_rial": response.signal.entry_zone_rial[0]
            if response.signal.entry_zone_rial and response.signal.entry_zone_rial[0] > 0
            else response.current_price_rial,
            "stop_loss_rial": stop_for_ledger,
            "target_rial": target_for_ledger,
            "horizon": response.signal.horizon,
            "engine_version": response.signal.engine_version,
            "created_at": utc_now_iso(),
        }
    )

    return response
