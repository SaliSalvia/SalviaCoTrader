"""Portfolio lot CRUD, per-lot stop-loss and live anti-loss summary endpoints."""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request, status

from ..adapters.tsetmc import CandleBar, MarketSnapshot
from ..config import get_settings
from ..db import (
    get_recent_trading_dates,
    insert_portfolio_lot,
    list_active_lots,
    list_flow_history,
    list_market_history,
    soft_delete_lot,
    update_lot_stop_loss_ratchet,
)
from ..engines.decision import evaluate_dual_role_analysis
from ..engines.fundamental import evaluate_fundamentals
from ..engines.hot_picks import INDEX_INS_CODE, detect_market_regime
from ..engines.rumor_verifier import verify_and_cluster_news
from ..engines.signal_engine import evaluate_signal, index_return_20d_pct
from ..engines.technical import compute_stop_loss_from_bars_before
from ..schemas import (
    AddPortfolioLotRequest,
    CodalEvidence,
    EvidenceBundle,
    PortfolioHoldingDto,
    PortfolioLotDto,
    PortfolioSummaryResponse,
    SetStopLossRequest,
)
from ..utils import (
    estimated_buy_fee_rial,
    jalali_date_int_for,
    net_pnl_pct,
    net_pnl_rial,
    tehran_now,
    utc_now,
    utc_now_iso,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/portfolio", tags=["portfolio"])


def _lot_to_dto(lot: Dict[str, Any]) -> PortfolioLotDto:
    stop = lot.get("stop_loss_rial")
    hwm = lot.get("high_water_mark_rial")
    return PortfolioLotDto(
        id=int(lot["id"]),
        ins_code=str(lot["ins_code"]),
        ticker=str(lot["ticker"]),
        company_name=str(lot["company_name"]),
        quantity=int(lot["quantity"]),
        buy_price_rial=int(lot["buy_price_rial"]),
        fee_paid_rial=int(lot.get("fee_paid_rial") or 0),
        buy_date_utc=str(lot["buy_date_utc"]),
        notes=lot.get("notes"),
        stop_loss_rial=int(stop) if stop is not None else None,
        high_water_mark_rial=int(hwm) if hwm is not None else None,
        stop_loss_status="set" if stop is not None else "unavailable",
    )


def _compute_sector_avg_pe(snapshots: List[MarketSnapshot], sector_name: str) -> Optional[float]:
    """Industry average P/E, or None when fewer than 3 real peers exist."""
    if not sector_name:
        return None
    pes = [
        s.pe
        for s in snapshots
        if s.sector_name == sector_name and s.pe is not None and 0.5 < s.pe < 60.0
    ]
    if len(pes) < 3:
        return None
    return round(sum(pes) / float(len(pes)), 2)


def _unpriced_evidence(lot: Dict[str, Any]) -> EvidenceBundle:
    return EvidenceBundle(
        technical_summary="داده تاریخی این نماد برای تحلیل تکنیکال در دسترس نیست.",
        orderbook_flow_summary="قیمت لحظه‌ای و جریان سفارش از منبع بازار دریافت نشد.",
        fundamental_codal=CodalEvidence(
            summary="اطلاعیه‌های کدال برای این نماد در این لحظه دریافت نشد.",
            codal_url="https://codal.ir",
        ),
        news_and_rumors=[],
        invalidation_and_risk="تا دریافت قیمت واقعی، هیچ عدد قیمت یا سودی نمایش داده نمی‌شود.",
    )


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
            unpriced_holdings_count=0,
            generated_at_utc=utc_now_iso(),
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
    index_bars = list_market_history(INDEX_INS_CODE, limit=400)
    regime = detect_market_regime(snapshots, index_bars)
    index_return = index_return_20d_pct(index_bars)
    recent_dates = get_recent_trading_dates(limit=7)
    today_jalali = jalali_date_int_for(tehran_now(settings.tehran_tz), settings.tehran_tz)

    holdings: List[PortfolioHoldingDto] = []
    total_value = 0
    total_invested = 0
    total_net_pnl = 0
    unpriced_count = 0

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
        if snap is not None:
            await tsetmc.enrich_client_type(snap)

        price = 0
        if snap is not None:
            price = snap.last_price_rial if snap.last_price_rial > 0 else snap.close_price_rial

        if snap is None or price <= 0:
            # Never fabricate a price: mark the holding as unpriced and exclude it from totals.
            unpriced_count += 1
            first_lot = symbol_lots[0]
            holdings.append(
                PortfolioHoldingDto(
                    ins_code=ins_code,
                    ticker=str(first_lot["ticker"]),
                    company_name=str(first_lot["company_name"]),
                    quantity=qty,
                    avg_buy_price_rial=avg_buy,
                    current_price_rial=0,
                    current_value_rial=0,
                    break_even_price_rial=int(round(avg_buy * (1.0 + settings.round_trip_commission_rate))),
                    net_pnl_rial=0,
                    net_pnl_pct=0.0,
                    paid_fees_rial=paid_fees,
                    action_code=None,
                    averaging_down_locked=False,
                    price_available=False,
                    price_unavailable_reason_fa=(
                        "قیمت لحظه‌ای این نماد از منبع بازار در دسترس نیست؛ ارزش و سود محاسبه نشد."
                    ),
                    evidence=_unpriced_evidence(first_lot),
                )
            )
            continue

        bars, codal_result, raw_news = await asyncio.gather(
            tsetmc.fetch_daily_history(ins_code, days=160),
            codal.fetch_recent_disclosures_checked(snap.ticker, limit=5),
            news_adapter.fetch_symbol_news(snap.ticker, snap.company_name),
        )
        if not bars:
            bars = [
                CandleBar(
                    date_int=int(r["d_even"]),
                    open=float(r["open"] or 0.0),
                    high=float(r["high"] or 0.0),
                    low=float(r["low"] or 0.0),
                    close=float(r["close"] or 0.0),
                    volume=float(r["volume"] or 0.0),
                )
                for r in list_market_history(ins_code, limit=160)
            ]
        sector_pe = _compute_sector_avg_pe(snapshots, snap.sector_name)
        fund = evaluate_fundamentals(snap.market_type, snap.pe, sector_pe, codal_result.disclosures)
        verified_news = verify_and_cluster_news(raw_news, codal_result.disclosures)
        macro_score = macro.sector_score(snap.sector_name)
        signal_eval = evaluate_signal(
            snap,
            bars,
            horizon="SHORT",
            codal=codal_result,
            news=verified_news,
            fund=fund,
            macro_score=macro_score,
            regime_defensive=(regime.state == "BEARISH_DEFENSIVE"),
            index_return_20d_pct=index_return,
            flow_history=list_flow_history(ins_code, limit=6),
            recent_trading_dates=recent_dates,
            today_jalali=today_jalali,
            market_weekdays=settings.market_weekdays,
            settings=settings,
        )

        analysis = evaluate_dual_role_analysis(
            snapshot=snap,
            tech=signal_eval.technical,
            fund=fund,
            news=verified_news,
            macro_score=macro_score,
            owned_lots=symbol_lots,
            signal_eval=signal_eval,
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
                price_available=True,
                price_unavailable_reason_fa=None,
                evidence=analysis.holder_card.evidence,
            )
        )

    holdings.sort(key=lambda h: h.current_value_rial, reverse=True)
    total_pnl_pct = round((total_net_pnl / float(total_invested)) * 100.0, 2) if total_invested > 0 else 0.0

    return PortfolioSummaryResponse(
        total_value_rial=total_value,
        total_invested_rial=total_invested,
        total_net_pnl_rial=total_net_pnl,
        total_net_pnl_pct=total_pnl_pct,
        weekly_commissions_paid_rial=weekly_fees,
        unpriced_holdings_count=unpriced_count,
        generated_at_utc=utc_now_iso(),
        holdings=holdings,
        lots=[_lot_to_dto(l) for l in lots_raw],
    )


@router.post("/lots", response_model=PortfolioLotDto, status_code=status.HTTP_201_CREATED)
async def add_portfolio_lot(req: AddPortfolioLotRequest, request: Request) -> PortfolioLotDto:
    settings = get_settings()
    ins_code = req.ins_code.strip()
    buy_fee = estimated_buy_fee_rial(req.quantity, req.buy_price_rial, settings.buy_commission_rate)

    # Per-lot stop-loss is computed once, from candles dated BEFORE this purchase.
    # If history is unavailable we store NULL and report stop_loss_status="unavailable".
    stop_loss: Optional[int] = None
    try:
        tsetmc = request.app.state.tsetmc
        bars = await tsetmc.fetch_daily_history(ins_code, days=120)
        if not bars:
            bars = [
                CandleBar(
                    date_int=int(r["d_even"]),
                    open=float(r["open"] or 0.0),
                    high=float(r["high"] or 0.0),
                    low=float(r["low"] or 0.0),
                    close=float(r["close"] or 0.0),
                    volume=float(r["volume"] or 0.0),
                )
                for r in list_market_history(ins_code, limit=120)
            ]
        purchase_date_int = jalali_date_int_for(tehran_now(settings.tehran_tz), settings.tehran_tz)
        stop_loss = compute_stop_loss_from_bars_before(bars, purchase_date_int)
    except Exception as exc:
        # Provider failures are already recorded by the adapter; never log portfolio values.
        logger.warning("Stop-loss unavailable while recording a new lot: %s", type(exc).__name__)
        stop_loss = None

    row = insert_portfolio_lot(
        ins_code=ins_code,
        ticker=req.ticker.strip(),
        company_name=req.company_name.strip(),
        quantity=req.quantity,
        buy_price_rial=req.buy_price_rial,
        fee_paid_rial=buy_fee,
        notes=req.notes.strip() if req.notes else None,
        stop_loss_rial=stop_loss,
    )
    return _lot_to_dto(row)


@router.patch("/lots/{lot_id}/stop-loss", response_model=PortfolioLotDto)
async def set_portfolio_lot_stop_loss(lot_id: int, req: SetStopLossRequest) -> PortfolioLotDto:
    result, lot = update_lot_stop_loss_ratchet(lot_id, req.stop_loss_rial)
    if result == "not_found" or lot is None:
        raise HTTPException(status_code=404, detail="لات مورد نظر پیدا نشد یا حذف شده است.")
    if result == "not_increased":
        raise HTTPException(status_code=422, detail="حد ضرر فقط قابل افزایش است")
    return _lot_to_dto(lot)


@router.delete("/lots/{lot_id}", status_code=status.HTTP_200_OK)
async def delete_portfolio_lot(lot_id: int) -> dict:
    deleted = soft_delete_lot(lot_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Lot not found or already deleted.")
    return {"deleted": True, "id": lot_id}
