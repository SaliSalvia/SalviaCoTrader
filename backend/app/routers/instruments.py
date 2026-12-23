"""Instrument search and daily candle endpoints."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, HTTPException, Query, Request

from ..db import (
    list_market_history,
    search_instruments_db,
    upsert_market_history_rows,
)
from ..schemas import CandleDto, CandlesResponse, InstrumentSearchItem

router = APIRouter(prefix="/instruments", tags=["instruments"])

_VALID_MARKET_TYPES = {"BOURSE", "FARABOURSE", "ETF", "FUND"}


@router.get("/search", response_model=List[InstrumentSearchItem])
async def search_instruments(
    request: Request,
    q: str = Query(default="", max_length=64),
    limit: int = Query(default=25, ge=1, le=60),
) -> List[InstrumentSearchItem]:
    tsetmc = request.app.state.tsetmc
    rows = search_instruments_db(q, limit=limit)

    # Bootstrap instruments cache from live watch on first query
    if not rows:
        await tsetmc.fetch_market_watch()
        rows = search_instruments_db(q, limit=limit)

    # Enrich live prices when available in memory cache (no extra network call)
    live_by_code = {}
    cached_watch = await tsetmc.fetch_market_watch(force=False)
    for snap in cached_watch:
        live_by_code[snap.ins_code] = snap

    items: List[InstrumentSearchItem] = []
    for row in rows:
        ins_code = str(row["ins_code"])
        snap = live_by_code.get(ins_code)
        mtype = str(row.get("market_type") or "BOURSE")
        if mtype not in _VALID_MARKET_TYPES:
            mtype = "BOURSE"
        current_price = None
        if snap is not None:
            current_price = snap.last_price_rial or snap.close_price_rial or None
        items.append(
            InstrumentSearchItem(
                ins_code=ins_code,
                isin=row.get("isin"),
                ticker=str(row["ticker"]),
                company_name=str(row["company_name"]),
                market_type=mtype,
                sector_name=row.get("sector_name"),
                current_price_rial=current_price,
                close_price_rial=(snap.close_price_rial or None) if snap else None,
                daily_change_pct=snap.daily_change_pct if snap else None,
                data_date=snap.data_date if snap else None,
            )
        )
    return items


@router.get("/{ins_code}/candles", response_model=CandlesResponse)
async def get_instrument_candles(
    ins_code: str,
    request: Request,
    days: int = Query(default=120, ge=1, le=1250),
) -> CandlesResponse:
    """Daily candles from the server history table, falling back to a live TSETMC fetch."""
    clean_code = ins_code.strip()
    if not clean_code or len(clean_code) > 64 or not clean_code.isalnum():
        raise HTTPException(status_code=400, detail="Invalid ins_code format.")

    rows = list_market_history(clean_code, limit=days)
    source = "market_history"

    # If the server table is missing or too thin for the request, fetch live and persist.
    if len(rows) < min(days, 20):
        tsetmc = request.app.state.tsetmc
        bars = await tsetmc.fetch_daily_history(clean_code, days=max(days, 120))
        if bars:
            upsert_market_history_rows(
                clean_code,
                [
                    {
                        "date_int": b.date_int,
                        "open": b.open,
                        "high": b.high,
                        "low": b.low,
                        "close": b.close,
                        "volume": b.volume,
                    }
                    for b in bars
                ],
            )
            rows = list_market_history(clean_code, limit=days)
            source = "tsetmc+market_history"

    candles = [
        CandleDto(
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
    return CandlesResponse(
        ins_code=clean_code,
        data_date=candles[-1].date_int if candles else None,
        count=len(candles),
        adjusted=any(int(r.get("adjusted") or 0) == 1 for r in rows),
        source=source,
        candles=candles,
    )
