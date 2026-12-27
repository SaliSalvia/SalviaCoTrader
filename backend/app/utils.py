"""Persian normalization, UTC ISO-8601 time helpers, and deterministic TSE math."""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timedelta, timezone
from statistics import median as _statistics_median
from typing import Iterable, Optional, Sequence, Set
from zoneinfo import ZoneInfo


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


def tehran_tz(tz_name: str = "Asia/Tehran") -> ZoneInfo:
    """Return the exchange timezone via zoneinfo (no hardcoded +03:30 offset)."""
    return ZoneInfo(tz_name)


def tehran_now(tz_name: str = "Asia/Tehran") -> datetime:
    return datetime.now(tehran_tz(tz_name))


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    """Convert a Gregorian date to the Jalali (Solar Hijri) calendar."""
    g_days_in_month = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + (365 * gy)
        + ((gy2 + 3) // 4)
        - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400)
        + gd
        + g_days_in_month[gm - 1]
    )
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def jalali_date_int_for(dt: datetime, tz_name: str = "Asia/Tehran") -> int:
    """Return YYYYMMDD in the Jalali calendar (same format as TSETMC dEven)."""
    local = dt.astimezone(tehran_tz(tz_name)) if dt.tzinfo else dt.replace(tzinfo=tehran_tz(tz_name))
    jy, jm, jd = gregorian_to_jalali(local.year, local.month, local.day)
    return jy * 10000 + jm * 100 + jd


def jalali_to_gregorian(jy: int, jm: int, jd: int) -> tuple[int, int, int]:
    """Convert a Jalali (Solar Hijri) date to the Gregorian calendar."""
    jy += 1595
    days = -355668 + (365 * jy) + ((jy // 33) * 8) + (((jy % 33) + 3) // 4) + jd
    if jm < 7:
        days += (jm - 1) * 31
    else:
        days += ((jm - 7) * 30) + 186
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or (gy % 400 == 0)
    month_lengths = (31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    gm = 0
    while gm < 12 and gd > month_lengths[gm]:
        gd -= month_lengths[gm]
        gm += 1
    return gy, gm + 1, gd


def jalali_int_to_date(value: int) -> date:
    """Convert YYYYMMDD Jalali int to a Gregorian date."""
    jy, jm, jd = int(value) // 10000, (int(value) % 10000) // 100, int(value) % 100
    gy, gm, gd = jalali_to_gregorian(jy, jm, jd)
    return date(gy, gm, gd)


def date_to_jalali_int(value: date) -> int:
    jy, jm, jd = gregorian_to_jalali(value.year, value.month, value.day)
    return jy * 10000 + jm * 100 + jd


def jalali_int_plus_days(value: int, days: int) -> int:
    return date_to_jalali_int(jalali_int_to_date(value) + timedelta(days=days))


def previous_working_day_jalali(today_int: int, weekdays: Iterable[str]) -> int:
    """Return the most recent configured working day strictly before `today_int`."""
    allowed = parse_market_weekdays(weekdays)
    day = jalali_int_to_date(today_int)
    for _ in range(14):
        day -= timedelta(days=1)
        if not allowed or day.weekday() in allowed:
            return date_to_jalali_int(day)
    return jalali_int_plus_days(today_int, -1)


def parse_date_to_jalali_int(value: Optional[str]) -> Optional[int]:
    """Parse a Codal/ISO date string ('1405/09/25', '2026-12-16T...') to a Jalali int."""
    if not value:
        return None
    text = normalize_persian(str(value)).strip()
    iso_match = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if iso_match:
        gy, gm, gd = int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3))
        jy, jm, jd = gregorian_to_jalali(gy, gm, gd)
        return jy * 10000 + jm * 100 + jd
    compact = re.match(r"^(\d{4})/(\d{1,2})/(\d{1,2})", text)
    if compact:
        return int(compact.group(1)) * 10000 + int(compact.group(2)) * 100 + int(compact.group(3))
    digits_only = re.match(r"^(\d{8})(?:\D|$)", text)
    if digits_only:
        return int(digits_only.group(1))
    return None


_FA_WEEKDAY_TO_PYTHON = {
    "sat": 5,
    "sun": 6,
    "mon": 0,
    "tue": 1,
    "wed": 2,
    "thu": 3,
    "fri": 4,
}


def parse_hhmm(value: str) -> int:
    """Convert 'HH:MM' to minutes since midnight; raises ValueError on bad input."""
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid HH:MM time: {value!r}")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Invalid HH:MM time: {value!r}")
    return hour * 60 + minute


def parse_market_weekdays(names: Iterable[str]) -> Set[int]:
    result: Set[int] = set()
    for raw in names:
        key = raw.strip().lower()[:3]
        if key in _FA_WEEKDAY_TO_PYTHON:
            result.add(_FA_WEEKDAY_TO_PYTHON[key])
    return result


def is_market_hours(
    now_local: datetime,
    open_hhmm: str,
    close_hhmm: str,
    weekdays: Iterable[str],
) -> bool:
    """True only inside configured market hours on configured weekdays."""
    if now_local.weekday() not in parse_market_weekdays(weekdays):
        return False
    minutes = now_local.hour * 60 + now_local.minute
    return parse_hhmm(open_hhmm) <= minutes <= parse_hhmm(close_hhmm)


def median_or_none(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return round(float(_statistics_median(values)), 2)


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


_URL_QUERY_RE = re.compile(r"(https?://[^\s'\"<>?]+)\?[^\s'\"<>]*")
_QUERY_SECRET_RE = re.compile(r"([?&](?:key|api_key|apikey|token|access_token)=)[^&\s'\"]+", re.IGNORECASE)
_BALE_TOKEN_RE = re.compile(r"(bot)\d+:[A-Za-z0-9_-]+")
_BEARER_RE = re.compile(r"(Bearer)\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE)


def sanitize_error_text(value: object, max_len: int = 180) -> str:
    """Strip API keys, bot tokens and query strings from error text before storing/logging it."""
    text = str(value or "")
    text = _URL_QUERY_RE.sub(r"\1?[redacted]", text)
    text = _QUERY_SECRET_RE.sub(r"\1[redacted]", text)
    text = _BALE_TOKEN_RE.sub(r"\1[redacted]", text)
    text = _BEARER_RE.sub(r"\1 [redacted]", text)
    return text[:max_len]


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


def average_prior_volume(
    rows_newest_first: Sequence[tuple[int, float]],
    data_date: Optional[int],
    lookback: int = 20,
) -> Optional[float]:
    """Average volume of the `lookback` trading days strictly before `data_date`.

    `rows_newest_first` holds (d_even, volume) pairs ordered newest first. Returns None
    when fewer than `lookback` positive-volume days exist — never a fabricated 1.0.
    """
    prior = [
        float(volume)
        for d_even, volume in rows_newest_first
        if volume is not None
        and float(volume) > 0
        and (data_date is None or d_even < data_date)
    ][:lookback]
    if len(prior) < lookback:
        return None
    return sum(prior) / float(lookback)
