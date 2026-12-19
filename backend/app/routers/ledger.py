"""Transparent 5/20/60-day Recommendation Ledger performance endpoint."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Query

from ..db import list_ledger_entries
from ..schemas import LedgerPerformanceResponse, LedgerRecordDto

router = APIRouter(prefix="/ledger", tags=["ledger"])


def _avg(values: List[float]) -> float:
    return round(sum(values) / float(len(values)), 2) if values else 0.0


@router.get("/performance", response_model=LedgerPerformanceResponse)
async def get_ledger_performance(
    limit: int = Query(default=60, ge=5, le=200),
) -> LedgerPerformanceResponse:
    rows = list_ledger_entries(limit=limit)
    records = [
        LedgerRecordDto(
            id=str(r["id"]),
            source_type=str(r["source_type"]),
            ins_code=str(r["ins_code"]),
            ticker=str(r["ticker"]),
            role=str(r["role"]),
            action_code=str(r["action_code"]),
            confluence_score=int(r["confluence_score"]),
            price_at_rec_rial=int(r["price_at_rec_rial"]),
            stop_loss_rial=r.get("stop_loss_rial"),
            target_rial=r.get("target_rial"),
            eval_5d_return_pct=r.get("eval_5d_return_pct"),
            eval_20d_return_pct=r.get("eval_20d_return_pct"),
            eval_60d_return_pct=r.get("eval_60d_return_pct"),
            benchmark_20d_pct=r.get("benchmark_20d_pct"),
            created_at=str(r["created_at"]),
        )
        for r in rows
    ]

    r5 = [float(r["eval_5d_return_pct"]) for r in rows if r.get("eval_5d_return_pct") is not None]
    r20 = [float(r["eval_20d_return_pct"]) for r in rows if r.get("eval_20d_return_pct") is not None]
    r60 = [float(r["eval_60d_return_pct"]) for r in rows if r.get("eval_60d_return_pct") is not None]
    bench20 = [float(r["benchmark_20d_pct"]) for r in rows if r.get("benchmark_20d_pct") is not None]

    evaluated_source = r20 if r20 else r5
    wins = sum(1 for v in evaluated_source if v > 0)
    win_rate = round((wins / float(len(evaluated_source))) * 100.0, 1) if evaluated_source else 0.0
    avg_20 = _avg(r20)
    avg_bench = _avg(bench20)

    return LedgerPerformanceResponse(
        total_recommendations=len(records),
        evaluated_count=len(evaluated_source),
        win_rate_pct=win_rate,
        avg_5d_return_pct=_avg(r5),
        avg_20d_return_pct=avg_20,
        avg_60d_return_pct=_avg(r60),
        tedpix_20d_benchmark_pct=avg_bench,
        alpha_vs_index_pct=round(avg_20 - avg_bench, 2) if r20 and bench20 else 0.0,
        records=records,
    )
