"""Transparent 5/20/60-day Recommendation Ledger performance endpoint (Phase 3).

All numbers come from `recommendation_ledger` evaluations computed from real
`market_history` closes. When there are no evaluated records the endpoint returns zeros
and an empty list — never a fabricated result.

Phase 3 changes (step 3.2):
  - top-level win rate / averages cover ONLY `BUY_CANDIDATE` rows, so WAIT / NO_DATA
    rows can never pollute the win rate;
  - `by_action` reports every action_code separately (total, evaluated, win rate,
    average/median net returns, target hit %, stop hit %).
"""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Query

from ..config import get_settings
from ..db import list_all_ledger_entries, list_ledger_entries
from ..schemas import LedgerActionBreakdown, LedgerPerformanceResponse, LedgerRecordDto
from ..utils import median_or_none

router = APIRouter(prefix="/ledger", tags=["ledger"])

BUY_ACTION = "BUY_CANDIDATE"


def _avg(values: List[float]) -> float:
    return round(sum(values) / float(len(values)), 2) if values else 0.0


def _median(values: List[float]) -> float:
    value = median_or_none(values)
    return value if value is not None else 0.0


def _has_eval(row: Dict[str, Any]) -> bool:
    return any(
        row.get(key) is not None
        for key in ("eval_5d_return_pct", "eval_20d_return_pct", "eval_60d_return_pct")
    )


def _hit_pct(rows: List[Dict[str, Any]], column: str) -> float:
    decided = [int(r[column]) for r in rows if r.get(column) is not None]
    if not decided:
        return 0.0
    return round((sum(1 for v in decided if v == 1) / float(len(decided))) * 100.0, 1)


def _stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    r5 = [float(r["eval_5d_return_pct"]) for r in rows if r.get("eval_5d_return_pct") is not None]
    r20 = [float(r["eval_20d_return_pct"]) for r in rows if r.get("eval_20d_return_pct") is not None]
    r60 = [float(r["eval_60d_return_pct"]) for r in rows if r.get("eval_60d_return_pct") is not None]
    evaluated_rows = [r for r in rows if _has_eval(r)]
    # Win rate uses the 20-day net return when available, otherwise the 5-day net return.
    base = r20 if r20 else r5
    wins = sum(1 for v in base if v > 0)
    return {
        "total": len(rows),
        "evaluated": len(evaluated_rows),
        "win_rate_pct": round((wins / float(len(base))) * 100.0, 1) if base else 0.0,
        "avg_5d_return_pct": _avg(r5),
        "avg_20d_return_pct": _avg(r20),
        "avg_60d_return_pct": _avg(r60),
        "median_5d_return_pct": _median(r5),
        "median_20d_return_pct": _median(r20),
        "median_60d_return_pct": _median(r60),
        "target_hit_pct": _hit_pct(rows, "target_hit"),
        "stop_hit_pct": _hit_pct(rows, "stop_hit"),
    }


@router.get("/performance", response_model=LedgerPerformanceResponse)
async def get_ledger_performance(
    limit: int = Query(default=60, ge=5, le=200),
) -> LedgerPerformanceResponse:
    # Statistics cover every ledger record; `records` is only the visible recent slice.
    all_rows = list_all_ledger_entries()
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
            horizon=r.get("horizon"),
            engine_version=r.get("engine_version"),
            target_hit=r.get("target_hit"),
            stop_hit=r.get("stop_hit"),
            target_hit_date=r.get("target_hit_date"),
            stop_hit_date=r.get("stop_hit_date"),
            evaluated_at=r.get("evaluated_at"),
        )
        for r in rows
    ]

    # Overall numbers cover BUY_CANDIDATE only (waits are not recommendations to buy).
    buy_rows = [r for r in all_rows if str(r.get("action_code")) == BUY_ACTION]
    overall = _stats(buy_rows)

    groups: Dict[str, List[Dict[str, Any]]] = {}
    for row in all_rows:
        groups.setdefault(str(row.get("action_code") or "UNKNOWN"), []).append(row)
    by_action: List[LedgerActionBreakdown] = []
    for action_code in sorted(groups):
        st = _stats(groups[action_code])
        by_action.append(
            LedgerActionBreakdown(
                action_code=action_code,
                total=st["total"],
                evaluated=st["evaluated"],
                win_rate_pct=st["win_rate_pct"],
                avg_5d_return_pct=st["avg_5d_return_pct"],
                avg_20d_return_pct=st["avg_20d_return_pct"],
                avg_60d_return_pct=st["avg_60d_return_pct"],
                median_20d_return_pct=st["median_20d_return_pct"],
                target_hit_pct=st["target_hit_pct"],
                stop_hit_pct=st["stop_hit_pct"],
            )
        )

    r20_buy = [
        float(r["eval_20d_return_pct"])
        for r in buy_rows
        if r.get("eval_20d_return_pct") is not None
    ]
    bench20 = [
        float(r["benchmark_20d_pct"])
        for r in buy_rows
        if r.get("eval_20d_return_pct") is not None and r.get("benchmark_20d_pct") is not None
    ]
    avg_bench = _avg(bench20)
    avg_20 = overall["avg_20d_return_pct"]
    # Alpha is only meaningful when BOTH the 20-day return and the benchmark exist;
    # a real 0.0% return against the index is -benchmark, never a fake 0.0 alpha.
    alpha = round(avg_20 - avg_bench, 2) if r20_buy and bench20 else 0.0

    return LedgerPerformanceResponse(
        total_recommendations=overall["total"],
        evaluated_count=overall["evaluated"],
        win_rate_pct=overall["win_rate_pct"],
        avg_5d_return_pct=overall["avg_5d_return_pct"],
        avg_20d_return_pct=avg_20,
        avg_60d_return_pct=overall["avg_60d_return_pct"],
        median_5d_return_pct=overall["median_5d_return_pct"],
        median_20d_return_pct=overall["median_20d_return_pct"],
        median_60d_return_pct=overall["median_60d_return_pct"],
        tedpix_20d_benchmark_pct=avg_bench,
        alpha_vs_index_pct=alpha,
        all_records_count=len(all_rows),
        experimental_label=bool(get_settings().ledger_experimental_label),
        by_action=by_action,
        records=records,
    )
