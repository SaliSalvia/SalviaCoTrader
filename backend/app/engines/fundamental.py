"""Fundamental valuation scoring engine (Phase 2: valuation-only, Codal excluded).

Phase 2 rule (step 4.5):
  - Codal disclosures DO NOT change `score` anymore (they used to be counted here and
    again in the news score = double counting). Codal is used only by the deterministic
    veto filter (fresh negative notice / denial) and as evidence/warning text.
  - `is_codal_negative` / `has_positive_catalyst` remain as evidence flags for the UI and
    for holder guardrails; they never add or subtract valuation points.

Valuation score (0..100), start 60:
  - ETF/FUND: +10 (transparent NAV)
  - P/E <= 0 (loss-making): -22
  - P/E vs sector (needs >= 3 real peers, computed by the caller):
      ratio <= 0.85 -> +18 ; ratio <= 1.05 -> +10 ; ratio >= 1.35 -> -10
  - No sector P/E, P/E <= 7.5 -> +12 ; otherwise 0 with an explicit note
  - Missing P/E -> 0 with an explicit note (never a fabricated number)
Numeric example: BOURSE, P/E=6.0, sector P/E=8.0 (ratio 0.75) -> 60 + 18 = 78,
independent of any Codal denial.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence

from ..adapters.codal import CodalDisclosure


@dataclass
class FundamentalReport:
    score: int
    is_codal_negative: bool
    has_positive_catalyst: bool
    summary_fa: str
    codal_url: str


def evaluate_fundamentals(
    market_type: str,
    pe: Optional[float],
    sector_pe: Optional[float],
    disclosures: Sequence[CodalDisclosure] = (),
) -> FundamentalReport:
    score = 60
    is_negative = False
    has_positive = False
    notes: List[str] = []
    codal_url = disclosures[0].url if disclosures else "https://codal.ir"

    # ---- Valuation score (the only component that affects `score`) ----
    if market_type in ("ETF", "FUND"):
        score += 10
        notes.append("صندوق/ETF تحت نظارت شفافیت NAV")
    elif pe is not None:
        if pe <= 0:
            score -= 22
            notes.append(f"وضعیت زیان‌ده (P/E منفی {pe:.1f})")
        elif sector_pe and sector_pe > 0:
            ratio = pe / sector_pe
            if ratio <= 0.85:
                score += 18
                notes.append(f"P/E ارزنده ({pe:.1f} در برابر میانگین صنعت {sector_pe:.1f})")
            elif ratio <= 1.05:
                score += 10
                notes.append(f"P/E هم‌تراز صنعت ({pe:.1f} vs {sector_pe:.1f})")
            elif ratio >= 1.35:
                score -= 10
                notes.append(f"P/E بالاتر از میانگین صنعت ({pe:.1f} vs {sector_pe:.1f})")
        elif pe <= 7.5:
            score += 12
            notes.append(f"P/E متعادل ({pe:.1f})؛ میانگین صنعت برای مقایسه در دسترس نیست (کمتر از ۳ هم‌گروه)")
        else:
            notes.append(f"P/E برابر {pe:.1f}؛ میانگین صنعت برای مقایسه در دسترس نیست (کمتر از ۳ هم‌گروه)")
    else:
        notes.append("نسبت P/E لحظه‌ای در دسترس نبود")

    score = max(15, min(96, score))

    # ---- Codal: evidence / warning flags only (NO score effect) ----
    denials = [d for d in disclosures if d.category == "DENIAL"]
    negatives = [d for d in disclosures if d.sentiment == "NEGATIVE"]
    positives = [d for d in disclosures if d.sentiment == "POSITIVE"]

    if denials:
        is_negative = True
        notes.append(f"اطلاعیه شفاف‌سازی/تکذیب اخیر در کدال (فقط شاهد، بدون اثر امتیازی): «{denials[0].title[:70]}»")
    elif positives:
        has_positive = True
        notes.append(f"کاتالیست رسمی کدال (فقط شاهد، بدون اثر امتیازی): «{positives[0].title[:75]}»")
    elif negatives:
        is_negative = True
        notes.append(f"هشدار گزارش اخیر کدال (فقط شاهد، بدون اثر امتیازی): «{negatives[0].title[:70]}»")
    elif disclosures:
        notes.append(f"آخرین اطلاعیه کدال: «{disclosures[0].title[:65]}»")
    else:
        notes.append("اطلاعیه جدیدی در بازه اخیر روی کدال ثبت نشده است")

    return FundamentalReport(
        score=score,
        is_codal_negative=is_negative,
        has_positive_catalyst=has_positive,
        summary_fa="؛ ".join(notes) + ".",
        codal_url=codal_url,
    )
