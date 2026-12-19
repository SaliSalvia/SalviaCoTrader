"""Portfolio lot CRUD and live anti-loss summary endpoints."""
from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import timedelta
from typing import Dict, List

from fastapi import APIRouter, HTTPException, Request, status

from ..adapters.tsetmc import MarketSnapshot
from ..config import get_settings
from ..db import insert_portfolio_lot, list_active_lots, soft_delete_lot
from ..engines.decision import evaluate_dual_role_analysis
from ..engines.fundamental import evaluate_fundamentals
from ..engines.rumor_verifier import verify_and_cluster_news
from ..engines.technical import analyze_technicals
from ..schemas import (
    AddPortfolioLotRequest,
    PortfolioHoldingDto,
    PortfolioLotDto,
    PortfolioSummaryResponse,
)
from ..utils import estimated_buy_fee_rial, net_pnl_pct, net_pnl_rial, utc_now

router = APIRouter(prefix="/portfolio", tags=["portfolio"])


def _compute_sector_avg_pe(snapshots: List[MarketSnapshot], sector_name: str) -> float:
    if not sector_name:
        return 7.2
    pes = [
        s.pe
        for s in snapshots
        if s.sector_name == sector_name and s.pe is not None and 0.5 < s.pe < 60.0
    ]
    if len(pes) < 3:
        return 7.2
    return round(sum(pes) / float(len(pes)), 2)


@router.get("", response_model=PortfolioSummaryResponse)
async def get_portfolio(request: Request) -> PortfolioSummaryResponse:
    settings = get_settings()
    lots_raw = list_active_lots()
    if not lots_raw:
        return PortfolioSummaryResponse(
            total_value_rial=0,
            total_invested_rial=0,
            total_net_pnl_rial=0,
            total_net_pnl_pct=0.0,
            weekly_commissions_paid_rial=0,
            holdings=[],
            lots=[],
        )

    week_cutoff = (utc_now() - timedelta(days=7)).isoformat().replace("+00:00", "Z")
    weekly_fees = sum(
        int(lot.get("fee_paid_rial") or 0)
        for lot in lots_raw
        if str(lot.get("buy_date_utc") or "") >= week_cutoff
    )

    grouped: Dict[str, List[dict]] = defaultdict(list)
    for lot in lots_raw:
        grouped[str(lot["ins_code"])].append(lot)

    tsetmc = request.app.state.tsetmc
    codal = request.app.state.codal
    commodities = request.app.state.commodities
    news_adapter = request.app.state.news

    snapshots = await tsetmc.fetch_market_watch()
    snap_by_code = {s.ins_code: s for s in snapshots}
    macro = await commodities.get_macro_snapshot()

    holdings: List[PortfolioHoldingDto] = []
    total_value = 0
    total_invested = 0
    total_net_pnl = 0

    for ins_code, symbol_lots in grouped.items():
        qty = sum(int(l["quantity"]) for l in symbol_lots)
        if qty <= 0:
            continue
        cost_basis = sum(int(l["quantity"]) * int(l["buy_price_rial"]) for l in symbol_lots)
        avg_buy = int(round(cost_basis / float(qty)))
        paid_fees = sum(int(l.get("fee_paid_rial") or 0) for l in symbol_lots)

        snap = snap_by_code.get(ins_code)
        if snap is None:
            snap = await tsetmc.fetch_symbol_snapshot(ins_code)
        if snap is None:
            # Survival fallback when upstream market is temporarily unreachable
            snap = MarketSnapshot(
                ins_code=ins_code,
                ticker=str(symbol_lots[0]["ticker"]),
                company_name=str(symbol_lots[0]["company_name"]),
                last_price_rial=avg_buy,
                close_price_rial=avg_buy,
                yesterday_price_rial=avg_buy,
                source_used="portfolio_fallback",
            )
        else:
            await tsetmc.enrich_client_type(snap)

        price = max(snap.last_price_rial, snap.close_price_rial, avg_buy, 1)
        bars, disclosures, raw_news = await asyncio.gather(
            tsetmc.fetch_daily_history(ins_code, days=90),
            codal.fetch_recent_disclosures(snap.ticker, limit=5),
            news_adapter.fetch_symbol_news(snap.ticker, snap.company_name),
        )
        tech = analyze_technicals(bars, price, snap.volume_ratio)
        sector_pe = _compute_sector_avg_pe(snapshots, snap.sector_name)
        fund = evaluate_fundamentals(snap.market_type, snap.pe, sector_pe, disclosures)
        verified_news = verify_and_cluster_news(raw_news, disclosures)
        macro_score = macro.sector_score(snap.sector_name)

        analysis = evaluate_dual_role_analysis(
            snapshot=snap,
            tech=tech,
            fund=fund,
            news=verified_news,
            macro_score=macro_score,
            owned_lots=symbol_lots,
        )

        cur_val = qty * price
        pnl_r = net_pnl_rial(
            qty,
            avg_buy,
            price,
            settings.buy_commission_rate,
            settings.sell_commission_and_tax_rate,
        )
        pnl_p = round(
            net_pnl_pct(
                avg_buy,
                price,
                settings.buy_commission_rate,
                settings.sell_commission_and_tax_rate,
            ),
            2,
        )
        total_value += cur_val
        total_invested += cost_basis + paid_fees
        total_net_pnl += pnl_r

        holdings.append(
            PortfolioHoldingDto(
                ins_code=ins_code,
                ticker=snap.ticker,
                company_name=snap.company_name,
                quantity=qty,
                avg_buy_price_rial=avg_buy,
                current_price_rial=price,
                current_value_rial=cur_val,
                break_even_price_rial=analysis.holder_card.break_even_price_rial,
                net_pnl_rial=pnl_r,
                net_pnl_pct=pnl_p,
                paid_fees_rial=paid_fees,
                action_code=analysis.holder_card.action_code,
                averaging_down_locked=analysis.holder_card.averaging_down_locked,
                evidence=analysis.holder_card.evidence,
            )
        )

    holdings.sort(key=lambda h: h.current_value_rial, reverse=True)
    total_pnl_pct = round((total_net_pnl / float(total_invested)) * 100.0, 2) if total_invested > 0 else 0.0

    lot_dtos = [
        PortfolioLotDto(
            id=int(l["id"]),
            ins_code=str(l["ins_code"]),
            ticker=str(l["ticker"]),
            company_name=str(l["company_name"]),
            quantity=int(l["quantity"]),
            buy_price_rial=int(l["buy_price_rial"]),
            fee_paid_rial=int(l.get("fee_paid_rial") or 0),
            buy_date_utc=str(l["buy_date_utc"]),
            notes=l.get("notes"),
        )
        for l in lots_raw
    ]

    return PortfolioSummaryResponse(
        total_value_rial=total_value,
        total_invested_rial=total_invested,
        total_net_pnl_rial=total_net_pnl,
        total_net_pnl_pct=total_pnl_pct,
        weekly_commissions_paid_rial=weekly_fees,
        holdings=holdings,
        lots=lot_dtos,
    )


@router.post("/lots", response_model=PortfolioLotDto, status_code=status.HTTP_201_CREATED)
async def add_portfolio_lot(req: AddPortfolioLotRequest) -> PortfolioLotDto:
    settings = get_settings()
    buy_fee = estimated_buy_fee_rial(req.quantity, req.buy_price_rial, settings.buy_commission_rate)
    row = insert_portfolio_lot(
        ins_code=req.ins_code.strip(),
        ticker=req.ticker.strip(),
        company_name=req.company_name.strip(),
        quantity=req.quantity,
        buy_price_rial=req.buy_price_rial,
        fee_paid_rial=buy_fee,
        notes=req.notes.strip() if req.notes else None,
    )
    return PortfolioLotDto(
        id=int(row["id"]),
        ins_code=str(row["ins_code"]),
        ticker=str(row["ticker"]),
        company_name=str(row["company_name"]),
        quantity=int(row["quantity"]),
        buy_price_rial=int(row["buy_price_rial"]),
        fee_paid_rial=int(row.get("fee_paid_rial") or 0),
        buy_date_utc=str(row["buy_date_utc"]),
        notes=row.get("notes"),
    )


@router.delete("/lots/{lot_id}", status_code=status.HTTP_200_OK)
async def delete_portfolio_lot(lot_id: int) -> dict:
    deleted = soft_delete_lot(lot_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Lot not found or already deleted.")
    return {"deleted": True, "id": lot_id}
