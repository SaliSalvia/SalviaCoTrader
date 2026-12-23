"""Fundamental & Codal Disclosure scoring engine."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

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
    disclosures: List[CodalDisclosure],
) -> FundamentalReport:
    score = 60
    is_negative = False
    has_positive = False
    notes: List[str] = []
    codal_url = disclosures[0].url if disclosures else "https://codal.ir"

    # Valuation score (P/E vs Sector)
    if market_type in ("ETF", "FUND"):
        score += 10
        notes.append("صندوق/ETF تحت نظارت شفافیت NAV")
    elif pe is not None:
        if pe <= 0:
            score -= 22
            is_negative = True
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

    # Codal Disclosure sentiment
    denials = [d for d in disclosures if d.category == "DENIAL"]
    negatives = [d for d in disclosures if d.sentiment == "NEGATIVE"]
    positives = [d for d in disclosures if d.sentiment == "POSITIVE"]

    if denials:
        score -= 12
        is_negative = True
        notes.append(f"اطلاعیه شفاف‌سازی/تکذیب اخیر در کدال: «{denials[0].title[:70]}»")
    elif positives:
        score += 16
        has_positive = True
        notes.append(f"کاتالیست رسمی کدال: «{positives[0].title[:75]}»")
    elif negatives:
        score -= 15
        is_negative = True
        notes.append(f"هشدار گزارش اخیر کدال: «{negatives[0].title[:70]}»")
    elif disclosures:
        notes.append(f"آخرین اطلاعیه کدال: «{disclosures[0].title[:65]}»")
    else:
        notes.append("اطلاعیه جدیدی در بازه اخیر روی کدال ثبت نشده است")

    score = max(15, min(96, score))
    return FundamentalReport(
        score=score,
        is_codal_negative=is_negative,
        has_positive_catalyst=has_positive,
        summary_fa="؛ ".join(notes) + ".",
        codal_url=codal_url,
    )
