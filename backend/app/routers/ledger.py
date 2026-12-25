"""Transparent 5/20/60-day Recommendation Ledger performance endpoint.

All numbers come from `recommendation_ledger` evaluations. When there are no evaluated
records the endpoint returns zeros and an empty list — never a fabricated result.

Phase 3 honesty rules:
- Top-level statistics cover BUY_CANDIDATE rows ONLY (WAIT/NO_DATA records are
  information, not trades; counting them in the win rate was the Phase 1 bug #20).
- `per_action` reports each action_code separately so nothing is hidden.
- The «آزمایشی» (experimental) label is controlled by the owner via
  LEDGER_EXPERIMENTAL_LABEL (default on); this endpoint never flips it by itself.
"""
from __future__ import annotations

from typing import Dict, List

from fastapi import APIRouter, Query

from ..config import get_settings
from ..db import list_all_ledger_entries, list_ledger_entries
from ..schemas import (
    LedgerActionPerformanceDto,
    LedgerExperimentalStatusDto,
    LedgerPerformanceResponse,
    LedgerRecordDto,
)
from ..utils import median_or_none

router = APIRouter(prefix="/ledger", tags=["ledger"])

ACTION_ORDER = {"BUY_CANDIDATE": 0, "WAIT": 1, "NO_DATA": 2}


def _avg(values: List[float]) -> float:
    return round(sum(values) / float(len(values)), 2) if values else 0.0


def _median(values: List[float]) -> float:
    value = median_or_none(values)
    return value if value is not None else 0.0


def _is_evaluated(row: Dict) -> bool:
    return (
        row.get("eval_5d_return_pct") is not None
        or row.get("eval_20d_return_pct") is not None
        or row.get("eval_60d_return_pct") is not None
    )


def _action_stats(rows: List[Dict]) -> LedgerActionPerformanceDto:
    action = str(rows[0]["action_code"]) if rows else "UNKNOWN"
    evaluated = [r for r in rows if _is_evaluated(r)]
    # Win rate uses the 20d horizon when available, else 5d — same rule the UI shows.
    basis = [float(r["eval_20d_return_pct"]) for r in evaluated if r.get("eval_20d_return_pct") is not None]
    if not basis:
        basis = [float(r["eval_5d_return_pct"]) for r in evaluated if r.get("eval_5d_return_pct") is not None]
    wins = sum(1 for v in basis if v > 0)
    r20 = [float(r["eval_20d_return_pct"]) for r in evaluated if r.get("eval_20d_return_pct") is not None]
    return LedgerActionPerformanceDto(
        action_code=action,
        total_count=len(rows),
        evaluated_count=len(evaluated),
        win_rate_pct=round((wins / float(len(basis))) * 100.0, 1) if basis else 0.0,
        avg_5d_return_pct=_avg([float(r["eval_5d_return_pct"]) for r in evaluated if r.get("eval_5d_return_pct") is not None]),
        avg_20d_return_pct=_avg(r20),
        avg_60d_return_pct=_avg([float(r["eval_60d_return_pct"]) for r in evaluated if r.get("eval_60d_return_pct") is not None]),
        median_20d_return_pct=median_or_none(r20),
        target_hit_count=sum(1 for r in rows if r.get("target_hit") == 1),
        stop_hit_count=sum(1 for r in rows if r.get("stop_hit") == 1),
    )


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
            horizon=r.get("horizon"),
            engine_version=r.get("engine_version"),
            confluence_score=int(r["confluence_score"]),
            price_at_rec_rial=int(r["price_at_rec_rial"]),
            stop_loss_rial=r.get("stop_loss_rial"),
            target_rial=r.get("target_rial"),
            eval_5d_return_pct=r.get("eval_5d_return_pct"),
            eval_20d_return_pct=r.get("eval_20d_return_pct"),
            eval_60d_return_pct=r.get("eval_60d_return_pct"),
            benchmark_20d_pct=r.get("benchmark_20d_pct"),
            target_hit=r.get("target_hit"),
            target_hit_date=r.get("target_hit_date"),
            stop_hit=r.get("stop_hit"),
            stop_hit_date=r.get("stop_hit_date"),
            evaluated_at=r.get("evaluated_at"),
            created_at=str(r["created_at"]),
        )
        for r in rows
    ]

    # ---- per-action breakdown (every action_code present, ordered) ----
    grouped: Dict[str, List[Dict]] = {}
    for r in all_rows:
        grouped.setdefault(str(r["action_code"]), []).append(r)
    per_action = [
        _action_stats(grouped[code])
        for code in sorted(grouped, key=lambda c: (ACTION_ORDER.get(c, 99), c))
    ]

    # ---- top-level stats: BUY_CANDIDATE only (trades, not advice to wait) ----
    buy_rows = grouped.get("BUY_CANDIDATE", [])
    buy_evaluated = [r for r in buy_rows if _is_evaluated(r)]
    r5 = [float(r["eval_5d_return_pct"]) for r in buy_evaluated if r.get("eval_5d_return_pct") is not None]
    r20 = [float(r["eval_20d_return_pct"]) for r in buy_evaluated if r.get("eval_20d_return_pct") is not None]
    r60 = [float(r["eval_60d_return_pct"]) for r in buy_evaluated if r.get("eval_60d_return_pct") is not None]
    bench20 = [float(r["benchmark_20d_pct"]) for r in buy_evaluated if r.get("benchmark_20d_pct") is not None]

    evaluated_source = r20 if r20 else r5
    wins = sum(1 for v in evaluated_source if v > 0)
    win_rate = round((wins / float(len(evaluated_source))) * 100.0, 1) if evaluated_source else 0.0
    avg_20 = _avg(r20)
    avg_bench = _avg(bench20)

    settings = get_settings()
    experimental = LedgerExperimentalStatusDto(
        label_active=bool(settings.ledger_experimental_label),
        live_buy_candidates_evaluated=len(buy_evaluated),
    )

    return LedgerPerformanceResponse(
        total_recommendations=len(all_rows),
        evaluated_count=len([r for r in all_rows if _is_evaluated(r)]),
        win_rate_pct=win_rate,
        avg_5d_return_pct=_avg(r5),
        avg_20d_return_pct=avg_20,
        avg_60d_return_pct=_avg(r60),
        median_5d_return_pct=_median(r5),
        median_20d_return_pct=_median(r20),
        median_60d_return_pct=_median(r60),
        tedpix_20d_benchmark_pct=avg_bench,
        alpha_vs_index_pct=round(avg_20 - avg_bench, 2) if r20 and bench20 else 0.0,
        per_action=per_action,
        experimental=experimental,
        records=records,
    )
