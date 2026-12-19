"""Persian normalization, UTC ISO-8601 time helpers, and deterministic TSE math."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Iterable, Set


_ARABIC_TO_PERSIAN = str.maketrans(
    {
        "\u064a": "\u06cc",  # ي -> ی
        "\u0649": "\u06cc",  # ى -> ی
        "\u0643": "\u06a9",  # ك -> ک
        "\u0629": "\u0647",  # ة -> ه
        "\u06c0": "\u0647",  # ۀ -> ه
        "\u0623": "\u0627",  # أ -> ا
        "\u0625": "\u0627",  # إ -> ا
        "\u0622": "\u0627",  # آ -> ا
        "\u200c": "",        # ZWNJ
        "\u064b": "",        # Fathatan
        "\u064c": "",        # Dammatan
        "\u064d": "",        # Kasratan
        "\u064e": "",        # Fatha
        "\u064f": "",        # Damma
        "\u0650": "",        # Kasra
        "\u0651": "",        # Shadda
        "\u0652": "",        # Sukun
    }
)

_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_STOP_WORDS_FA = {
    "در", "به", "از", "که", "را", "این", "آن", "و", "با", "برای", "شد", "شود",
    "است", "بود", "دارد", "می", "های", "بر", "تا", "یا", "هم", "یک", "روی",
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def normalize_persian(text: str) -> str:
    """Normalize Arabic/Persian character variants, diacritics, and digits."""
    if not text:
        return ""
    cleaned = text.translate(_ARABIC_TO_PERSIAN).translate(_DIGIT_MAP)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
    return cleaned


def normalize_ticker_key(text: str) -> str:
    """Compact key for exact/substring Persian ticker matching."""
    return normalize_persian(text).replace(" ", "")


def tokenize_fa(text: str) -> Set[str]:
    norm = normalize_persian(text)
    tokens = re.findall(r"[0-9a-z\u0600-\u06ff]{2,}", norm)
    return {t for t in tokens if t not in _STOP_WORDS_FA}


def jaccard_similarity(a: Iterable[str], b: Iterable[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(len(sa | sb))


def stable_hash(value: str, length: int = 16) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:length]


def safe_div(numerator: float, denominator: float, default: float = 0.0) -> float:
    if denominator == 0 or denominator is None:
        return default
    return numerator / denominator


def format_rial_fa(rial: int) -> str:
    return f"{int(rial):,}".replace(",", "٬")


def break_even_price_rial(buy_price_rial: int, round_trip_rate: float = 0.0125) -> int:
    return int(round(buy_price_rial * (1.0 + round_trip_rate)))


def estimated_buy_fee_rial(quantity: int, buy_price_rial: int, buy_rate: float = 0.003712) -> int:
    return int(round(quantity * buy_price_rial * buy_rate))


def net_pnl_rial(
    quantity: int,
    avg_buy_price_rial: int,
    current_price_rial: int,
    buy_rate: float = 0.003712,
    sell_rate: float = 0.008788,
) -> int:
    gross_cost = quantity * avg_buy_price_rial
    buy_fee = int(round(gross_cost * buy_rate))
    gross_proceeds = quantity * current_price_rial
    sell_fee = int(round(gross_proceeds * sell_rate))
    return (gross_proceeds - sell_fee) - (gross_cost + buy_fee)


def net_pnl_pct(
    avg_buy_price_rial: int,
    current_price_rial: int,
    buy_rate: float = 0.003712,
    sell_rate: float = 0.008788,
) -> float:
    if avg_buy_price_rial <= 0:
        return 0.0
    eff_buy = avg_buy_price_rial * (1.0 + buy_rate)
    eff_sell = current_price_rial * (1.0 - sell_rate)
    return ((eff_sell - eff_buy) / eff_buy) * 100.0


def net_expected_profit_pct(
    entry_rial: int,
    target_rial: int,
    round_trip_rate: float = 0.0125,
) -> float:
    if entry_rial <= 0:
        return 0.0
    gross_pct = ((target_rial - entry_rial) / float(entry_rial)) * 100.0
    return round(gross_pct - (round_trip_rate * 100.0), 2)
