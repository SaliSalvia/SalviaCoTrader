"""Corporate-action (capital increase / dividend) price adjustment helpers.

TSETMC daily lists are not always retroactively adjusted. When today's `priceYesterday`
differs from yesterday's raw `pClosing`, pre-ex-date history must be scaled by
`factor = priceYesterday / previous_close` so the series stays continuous; rows that were
scaled are flagged with `adjusted = 1` in market_history.
"""
from __future__ import annotations

from typing import Any, Dict, Mapping, Optional


def compute_adjustment_factor(
    prev_close: Optional[float],
    price_yesterday: Optional[float],
    tolerance: float = 0.005,
) -> Optional[float]:
    """Return the scaling factor when TSETMC reports an unadjusted ex-date gap.

    Returns None when data is missing or the two prices agree within `tolerance` (0.5%).
    """
    if prev_close is None or price_yesterday is None:
        return None
    if prev_close <= 0 or price_yesterday <= 0:
        return None
    ratio = float(price_yesterday) / float(prev_close)
    if abs(ratio - 1.0) <= tolerance:
        return None
    return ratio


def scale_candle(row: Mapping[str, Any], factor: float) -> Dict[str, Any]:
    """Scale OHLC prices of a single candle by `factor` (volume stays unchanged)."""
    out = dict(row)
    for key in ("open", "high", "low", "close"):
        value = out.get(key)
        if value is not None:
            out[key] = round(float(value) * float(factor), 4)
    out["adjusted"] = 1
    return out
