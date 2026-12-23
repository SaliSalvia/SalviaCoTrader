"""Per-lot stop-loss evaluation.

The stop-loss is computed once when a lot is bought (from candles before the purchase)
and stored on the lot. This module never re-runs technical analysis: it only compares
the stored stop with the latest traded price and ratchets the high-water mark up.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Mapping, Optional


@dataclass
class StopLossEvaluation:
    alerts: List[str] = field(default_factory=list)
    high_water_updates: Dict[int, int] = field(default_factory=dict)
    uncovered_lot_ids: List[int] = field(default_factory=list)
    checked_lots: int = 0


def evaluate_lots_against_last_prices(
    lots: Iterable[Mapping[str, object]],
    last_price_by_code: Mapping[str, int],
    format_price: Callable[[int], str],
) -> StopLossEvaluation:
    """Compare each active lot's stored stop-loss with the latest traded price.

    - `last_price <= stop_loss_rial`  -> alert
    - `high_water_mark_rial` ratchets up to max(previous, last_price)
    - lots with a NULL stop-loss are listed as uncovered (reported in health), never alerted
    """
    result = StopLossEvaluation()
    for lot in lots:
        lot_id = int(lot["id"])  # type: ignore[arg-type]
        code = str(lot["ins_code"])
        raw_price = last_price_by_code.get(code)
        if raw_price is None or int(raw_price) <= 0:
            continue
        price = int(raw_price)
        result.checked_lots += 1

        prev_hwm_raw = lot.get("high_water_mark_rial")
        prev_hwm = int(prev_hwm_raw) if prev_hwm_raw is not None else None  # type: ignore[arg-type]
        new_hwm = price if prev_hwm is None else max(prev_hwm, price)
        if prev_hwm is None or new_hwm > prev_hwm:
            result.high_water_updates[lot_id] = new_hwm

        stop_raw: Optional[object] = lot.get("stop_loss_rial")
        if stop_raw is None:
            result.uncovered_lot_ids.append(lot_id)
            continue
        stop = int(stop_raw)  # type: ignore[arg-type]
        if price <= stop:
            result.alerts.append(
                f"⚠️ {lot.get('ticker')}: قیمت آخرین معامله {format_price(price)} ریال "
                f"به حد ضرر ذخیره‌شده ({format_price(stop)} ریال) رسیده یا پایین‌تر است."
            )
    return result
