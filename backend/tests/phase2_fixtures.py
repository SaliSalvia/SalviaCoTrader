"""Shared deterministic fixtures for the Phase 2 signal-engine tests.

All values are hand-made test fixtures (no real market data is claimed). Dates are real
Jalali trading dates (Friday skipped) ending on TODAY_JALALI = 14051002.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Dict, List, Optional, Sequence

from app.adapters.codal import CodalDisclosure, CodalFetchResult
from app.adapters.news import RawNewsItem
from app.adapters.tsetmc import CandleBar, MarketSnapshot
from app.config import Settings
from app.engines.rumor_verifier import VerifiedNewsReport, verify_and_cluster_news
from app.utils import date_to_jalali_int, jalali_date_int_for, jalali_int_to_date, tehran_now

# Fixture dates follow the real current Tehran date so freshness tests never rot.
TODAY_JALALI = jalali_date_int_for(tehran_now())
GOOD_INS_CODE = "46348559193224090"

# 15-bar tail that produces exactly:
#   swing high at high=1130 (target), swing lows at low=976 and low=950 (stop basis)
BUY_TAIL_CLOSES = [
    990.0, 985.0, 980.0, 990.0, 1005.0, 1030.0, 1126.0, 1010.0,
    990.0, 954.0, 962.0, 975.0, 985.0, 992.0, 1000.0,
]
# Tail that produces a swing high at 1080 (target) and swing low at 955 (R/R < 1.5 case)
LOW_RR_TAIL_CLOSES = [
    990.0, 985.0, 980.0, 990.0, 1000.0, 1020.0, 1076.0, 1005.0,
    990.0, 959.0, 966.0, 976.0, 986.0, 992.0, 1000.0,
]
# Tail with a far-away swing low at 800 (stop_too_far case) and a target at 1130
FAR_STOP_TAIL_CLOSES = [
    1010.0, 1008.0, 1006.0, 1008.0, 1012.0, 1030.0, 1126.0, 1010.0,
    990.0, 804.0, 900.0, 960.0, 985.0, 992.0, 1000.0,
]


def trading_dates_ending(today_int: int = TODAY_JALALI, count: int = 140) -> List[int]:
    dates: List[int] = []
    day = jalali_int_to_date(today_int)
    while len(dates) < count:
        if day.weekday() != 4:  # Friday
            dates.append(date_to_jalali_int(day))
        day -= timedelta(days=1)
    return list(reversed(dates))


def make_bars(
    count: int = 130,
    volume: float = 12_000_000.0,
    tail_closes: Optional[Sequence[float]] = None,
    tail_highs: Optional[Sequence[float]] = None,
    tail_lows: Optional[Sequence[float]] = None,
    end_date: int = TODAY_JALALI,
) -> List[CandleBar]:
    dates = trading_dates_ending(end_date, count)
    tail = list(tail_closes) if tail_closes is not None else list(BUY_TAIL_CLOSES)
    trend_count = count - len(tail)
    bars: List[CandleBar] = []
    for i in range(count):
        if i < trend_count:
            close = 700.0 + i * 2.2
            high = close + 6.0
            low = close - 6.0
        else:
            j = i - trend_count
            close = float(tail[j])
            high = float(tail_highs[j]) if tail_highs is not None else close + 4.0
            low = float(tail_lows[j]) if tail_lows is not None else close - 4.0
        bars.append(
            CandleBar(
                date_int=dates[i],
                open=close,
                high=high,
                low=low,
                close=close,
                volume=volume,
                last_price=close,
            )
        )
    return bars


def make_snapshot(
    ins_code: str = GOOD_INS_CODE,
    ticker: str = "فولاد",
    price: int = 1000,
    data_date: Optional[int] = TODAY_JALALI,
    volume: int = 12_000_000,
    value_rial: int = 12_000_000_000,
    pmin: int = 950,
    pmax: int = 1050,
    **overrides,
) -> MarketSnapshot:
    fields = dict(
        ins_code=ins_code,
        ticker=ticker,
        company_name=f"{ticker} نمونه",
        market_type="BOURSE",
        sector_name="فلزات اساسی",
        last_price_rial=price,
        close_price_rial=price,
        yesterday_price_rial=price,
        daily_change_pct=2.0,
        volume=volume,
        value_rial=value_rial,
        pe=6.0,
        price_min_limit=pmin,
        price_max_limit=pmax,
        is_halted=False,
        is_buy_queue_locked=False,
        is_sell_queue_locked=False,
        queue_status_known=True,
        buyer_power_ratio=2.0,
        real_money_flow_billion_toman=20.0,
        source_used="tsetmc",
        data_date=data_date,
    )
    fields.update(overrides)
    return MarketSnapshot(**fields)


def make_codal(
    disclosures: Optional[Sequence[CodalDisclosure]] = None,
    verified: bool = True,
) -> CodalFetchResult:
    return CodalFetchResult(disclosures=list(disclosures or []), verified=verified)


def make_news(items: Optional[Sequence[RawNewsItem]] = None, disclosures=()) -> VerifiedNewsReport:
    return verify_and_cluster_news(list(items or []), list(disclosures))


def make_settings(**overrides) -> Settings:
    defaults: Dict[str, object] = dict(
        min_value_rial=5_000_000_000,
        max_stop_dist_pct=8.0,
        min_history_candles=120,
        min_rr_after_fees=1.5,
        trailing_atr_multiple=2.0,
    )
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def common_eval_kwargs(**overrides) -> dict:
    kwargs = dict(
        horizon="SHORT",
        codal=make_codal(),
        news=make_news(),
        macro_score=62,
        regime_defensive=False,
        index_return_20d_pct=1.0,
        flow_history=[],
        recent_trading_dates=trading_dates_ending(TODAY_JALALI, 7),
        today_jalali=TODAY_JALALI,
        market_weekdays=("sat", "sun", "mon", "tue", "wed"),
        settings=make_settings(),
    )
    kwargs.update(overrides)
    return kwargs


def today_fa() -> str:
    return f"{TODAY_JALALI // 10000:04d}/{TODAY_JALALI % 10000 // 100:02d}/{TODAY_JALALI % 100:02d}"


def denial_disclosure(date_fa: Optional[str] = None) -> CodalDisclosure:
    return CodalDisclosure(
        title="تکذیب شایعه افزایش سرمایه",
        publish_date_fa=date_fa or today_fa(),
        url="https://codal.ir/denial",
        category="DENIAL",
        sentiment="NEGATIVE",
    )


def negative_disclosure(date_fa: Optional[str] = None) -> CodalDisclosure:
    return CodalDisclosure(
        title="گزارش فعالیت ماهانه با کاهش فروش و زیان",
        publish_date_fa=date_fa or today_fa(),
        url="https://codal.ir/neg",
        category="MONTHLY_SALES",
        sentiment="NEGATIVE",
    )


class FakeMacro:
    source = "test"

    def sector_score(self, sector_name: str) -> int:
        return 62


class FakeTsetmc:
    def __init__(self, snapshots, bars_by_code=None, history_by_code=None):
        self.snapshots = list(snapshots)
        self.bars_by_code = dict(bars_by_code or {})
        self.history_by_code = dict(history_by_code or {})
        self.enrich_calls = 0
        self.history_requests: List[str] = []

    async def fetch_market_watch(self, force: bool = False):
        return list(self.snapshots)

    async def enrich_client_type(self, snapshot):
        self.enrich_calls += 1
        return snapshot

    async def fetch_daily_history(self, ins_code, days=160, force=False):
        self.history_requests.append(ins_code)
        return list(self.bars_by_code.get(ins_code, []))


class FakeCodal:
    def __init__(self, result: Optional[CodalFetchResult] = None, by_ticker=None):
        self.result = result or make_codal()
        self.by_ticker = dict(by_ticker or {})
        self.calls: List[str] = []

    async def fetch_recent_disclosures_checked(self, ticker: str, limit: int = 8) -> CodalFetchResult:
        self.calls.append(ticker)
        if ticker in self.by_ticker:
            return self.by_ticker[ticker]
        return self.result

    async def fetch_recent_disclosures(self, ticker: str, limit: int = 6):
        res = await self.fetch_recent_disclosures_checked(ticker, limit=limit)
        return res.disclosures


class FakeNews:
    def __init__(self, items_by_ticker=None):
        self.items_by_ticker = dict(items_by_ticker or {})

    async def fetch_symbol_news(self, ticker: str, company_name: str):
        return list(self.items_by_ticker.get(ticker, []))


class FakeCommodities:
    async def get_macro_snapshot(self):
        return FakeMacro()


def index_rows_trending_up(count: int = 150) -> List[dict]:
    """Rising TEDPIX closes -> last close above EMA50."""
    rows = []
    for i in range(count):
        close = 1000.0 + i * 5.0
        rows.append(
            {
                "date_int": 14050600 + i,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": 1.0,
                "adjusted": 0,
            }
        )
    return rows


def index_rows_trending_down(count: int = 150) -> List[dict]:
    """Falling TEDPIX closes -> last close below EMA50."""
    rows = []
    for i in range(count):
        close = 2000.0 - i * 5.0
        rows.append(
            {
                "date_int": 14050600 + i,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": 1.0,
                "adjusted": 0,
            }
        )
    return rows
