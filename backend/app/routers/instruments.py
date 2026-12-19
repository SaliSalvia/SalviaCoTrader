"""Instrument search endpoint with Persian character normalization."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Query, Request

from ..db import search_instruments_db
from ..schemas import InstrumentSearchItem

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
        items.append(
            InstrumentSearchItem(
                ins_code=ins_code,
                isin=row.get("isin"),
                ticker=str(row["ticker"]),
                company_name=str(row["company_name"]),
                market_type=mtype,
                sector_name=row.get("sector_name"),
                current_price_rial=snap.last_price_rial if snap else None,
                daily_change_pct=snap.daily_change_pct if snap else None,
            )
        )
    return items
