"""Single-symbol dual-role (Buyer + Holder) analysis endpoint with 4h cache."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Query, Request

from ..config import get_settings
from ..db import (
    get_cached_analysis,
    insert_ledger_entry,
    list_active_lots,
    save_news_cluster,
    set_cached_analysis,
)
from ..engines.decision import evaluate_dual_role_analysis
from ..engines.fundamental import evaluate_fundamentals
from ..engines.rumor_verifier import verify_and_cluster_news
from ..engines.technical import analyze_technicals
from ..schemas import (
    CandleDto,
    CodalReportDto,
    InstrumentDetailDto,
    SymbolAnalysisResponse,
)
from ..utils import stable_hash, utc_now_iso

router = APIRouter(prefix="/analysis", tags=["analysis"])


@router.post("/{ins_code}", response_model=SymbolAnalysisResponse)
async def analyze_symbol(
    ins_code: str,
    request: Request,
    force: bool = Query(default=False),
) -> SymbolAnalysisResponse:
    clean_code = ins_code.strip()
    if not clean_code or len(clean_code) > 64 or not clean_code.isalnum():
        raise HTTPException(status_code=400, detail="Invalid ins_code format.")

    settings = get_settings()
    owned_lots = list_active_lots(ins_code=clean_code)
    lots_fingerprint = stable_hash(
        "|".join(f"{l['id']}:{l['quantity']}:{l['buy_price_rial']}" for l in owned_lots),
        length=8,
    )
    cache_key = f"analysis:{clean_code}:{lots_fingerprint}"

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
    sector_pe = round(sum(sector_pes) / float(len(sector_pes)), 2) if len(sector_pes) >= 3 else 7.2

    price = max(snapshot.last_price_rial, snapshot.close_price_rial, 1)
    bars, disclosures, raw_news, macro = await asyncio.gather(
        tsetmc.fetch_daily_history(clean_code, days=120),
        codal.fetch_recent_disclosures(snapshot.ticker, limit=8),
        news_adapter.fetch_symbol_news(snapshot.ticker, snapshot.company_name),
        commodities.get_macro_snapshot(),
    )

    tech = analyze_technicals(bars, price, snapshot.volume_ratio)
    fund = evaluate_fundamentals(snapshot.market_type, snapshot.pe, sector_pe, disclosures)
    verified_news = verify_and_cluster_news(raw_news, disclosures)
    macro_score = macro.sector_score(snapshot.sector_name)

    # Persist verified news clusters for 60-day auditing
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
        tech=tech,
        fund=fund,
        news=verified_news,
        macro_score=macro_score,
        owned_lots=owned_lots,
    )

    response.instrument = InstrumentDetailDto(
        sector_name=snapshot.sector_name or "",
        pe=snapshot.pe,
        sector_pe=sector_pe,
        rsi_14=round(tech.rsi_14, 2),
        support_rial=tech.support_rial,
        resistance_rial=tech.resistance_rial,
        atr_stop_loss_rial=tech.atr_stop_loss_rial,
        volume_ratio=round(snapshot.volume_ratio, 2),
        buyer_power_ratio=round(snapshot.buyer_power_ratio, 2),
        real_money_flow_billion_toman=round(snapshot.real_money_flow_billion_toman, 2),
        data_quality_pct=tech.data_quality_pct,
        candles=[
            CandleDto(
                label=str(b.date_int),
                open=round(b.open, 1),
                high=round(b.high, 1),
                low=round(b.low, 1),
                close=round(b.close, 1),
                volume_million=round(b.volume / 1_000_000.0, 2),
            )
            for b in bars[-60:]
        ],
        codal_reports=[
            CodalReportDto(
                title=d.title,
                period=d.publish_date_fa or d.published_at,
                sales_growth_pct=0.0,
                date_jalali=d.publish_date_fa or d.published_at,
                url=d.url,
            )
            for d in disclosures[:6]
        ],
    )

    set_cached_analysis(
        cache_key=cache_key,
        payload=response.model_dump(),
        market_regime=response.metrics_3d.risk_level,
        ttl_seconds=settings.analysis_cache_ttl_sec,
    )

    # Log honest recommendation ledger entry once per symbol/day
    day_stamp = utc_now_iso()[:10]
    insert_ledger_entry(
        {
            "id": stable_hash(f"{day_stamp}:ANALYSIS:{clean_code}", 20),
            "source_type": "ANALYSIS",
            "ins_code": clean_code,
            "ticker": snapshot.ticker,
            "role": "HOLDER" if owned_lots else "BUYER",
            "action_code": (
                response.holder_card.action_code if owned_lots else response.buyer_card.action_code
            ),
            "confluence_score": response.metrics_3d.confluence_score,
            "price_at_rec_rial": price,
            "stop_loss_rial": response.buyer_card.stop_loss_rial,
            "target_rial": response.buyer_card.target_rial,
            "created_at": utc_now_iso(),
        }
    )

    return response
