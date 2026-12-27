"""Phase 1 acceptance tests: honest data infrastructure.

Covers: per-lot stop-loss evaluation & ratchet, DB migrations, market_history,
volume_ratio = today / 20-day average (never base_volume), price split
(close = pClosing, last = pDrCotVal) + data_date, entry stop-loss from pre-purchase
candles, auth (REST + SSE) + production token guard, rate limiting, ledger performance
(mean/median from real rows), candles endpoint, health uncovered lots, Tehran market
hours, adjustment helpers, and ledger evaluation from market_history closes.
"""
from __future__ import annotations

import asyncio
import importlib.util
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import db, utils  # noqa: E402

HAS_THIRD_PARTY = all(
    importlib.util.find_spec(pkg) is not None for pkg in ("pydantic", "httpx", "cachetools", "fastapi")
)


def _bar(date_int: int, close: float, volume: float = 1_000_000.0, wick: float = 20.0):
    from app.adapters.tsetmc import CandleBar

    return CandleBar(
        date_int=date_int,
        open=close - wick / 2,
        high=close + wick,
        low=close - wick,
        close=close,
        volume=volume,
        last_price=close,
    )


def _reset_settings_env() -> None:
    from app.config import get_settings

    get_settings.cache_clear()


class _TempDbMixin:
    def _init_temp_db(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "phase1_test.db")
        db.set_db_path_for_tests(self.db_path)

    def _cleanup_temp_db(self) -> None:
        self.tmp_dir.cleanup()


class TestStopLossPerLotEvaluation(unittest.TestCase):
    def test_alert_below_or_at_stored_stop_and_none_above(self) -> None:
        from app.engines.portfolio_risk import evaluate_lots_against_last_prices

        lots = [
            {"id": 1, "ins_code": "A", "ticker": "نماد۱", "stop_loss_rial": 5000, "high_water_mark_rial": None},
            {"id": 2, "ins_code": "B", "ticker": "نماد۲", "stop_loss_rial": 4000, "high_water_mark_rial": 4500},
            {"id": 3, "ins_code": "C", "ticker": "نماد۳", "stop_loss_rial": None, "high_water_mark_rial": None},
        ]
        prices = {"A": 4900, "B": 4100, "C": 3000}
        result = evaluate_lots_against_last_prices(lots, prices, lambda v: f"{v:,}")

        # lot 1: 4900 <= 5000 -> alert ; lot 2: 4100 > 4000 -> no alert ; lot 3: NULL stop -> uncovered
        self.assertEqual(len(result.alerts), 1)
        self.assertIn("نماد۱", result.alerts[0])
        self.assertNotIn("نماد۲", " ".join(result.alerts))
        self.assertEqual(result.uncovered_lot_ids, [3])
        self.assertEqual(result.checked_lots, 3)

    def test_high_water_mark_ratchets_up_only(self) -> None:
        from app.engines.portfolio_risk import evaluate_lots_against_last_prices

        lots = [
            {"id": 1, "ins_code": "A", "ticker": "x", "stop_loss_rial": 100, "high_water_mark_rial": 5000},
            {"id": 2, "ins_code": "B", "ticker": "y", "stop_loss_rial": 100, "high_water_mark_rial": 4000},
        ]
        result = evaluate_lots_against_last_prices(lots, {"A": 4200, "B": 4600}, str)
        # A fell: HWM stays 5000 (no downward movement) ; B rose: HWM moves to 4600
        self.assertNotIn(1, result.high_water_updates)
        self.assertEqual(result.high_water_updates[2], 4600)
        self.assertEqual(result.alerts, [])


class TestDatabaseMigrationsAndHistory(_TempDbMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._init_temp_db()

    def tearDown(self) -> None:
        self._cleanup_temp_db()

    def test_idempotent_migration_adds_stop_loss_columns_to_old_schema(self) -> None:
        # Simulate an old database created before stop_loss_rial / high_water_mark_rial existed
        for suffix in ("", "-wal", "-shm"):
            path = self.db_path + suffix
            if os.path.exists(path):
                os.remove(path)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE portfolio_lots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ins_code TEXT NOT NULL, ticker TEXT NOT NULL, company_name TEXT NOT NULL,
                    quantity INTEGER NOT NULL, buy_price_rial INTEGER NOT NULL,
                    fee_paid_rial INTEGER NOT NULL DEFAULT 0, buy_date_utc TEXT NOT NULL,
                    notes TEXT, is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "INSERT INTO portfolio_lots (ins_code, ticker, company_name, quantity, buy_price_rial, buy_date_utc, created_at) "
                "VALUES ('111', 'فولاد', 'فولاد', 10, 1000, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
            )
        db.init_db()
        db.init_db()  # must be safe to re-run
        with db.db_conn() as conn:
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(portfolio_lots)").fetchall()}
            tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("stop_loss_rial", cols)
        self.assertIn("high_water_mark_rial", cols)
        self.assertIn("market_history", tables)
        self.assertEqual(len(db.list_active_lots()), 1)

    def test_stop_loss_ratchet_only_increases(self) -> None:
        lot = db.insert_portfolio_lot("111", "فولاد", "فولاد", 10, 1000, 0, stop_loss_rial=900)
        status, _ = db.update_lot_stop_loss_ratchet(lot["id"], 899)
        self.assertEqual(status, "not_increased")
        status, _ = db.update_lot_stop_loss_ratchet(lot["id"], 900)
        self.assertEqual(status, "not_increased")
        status, updated = db.update_lot_stop_loss_ratchet(lot["id"], 950)
        self.assertEqual(status, "ok")
        self.assertEqual(updated["stop_loss_rial"], 950)
        status, _ = db.update_lot_stop_loss_ratchet(99999, 1000)
        self.assertEqual(status, "not_found")

    def test_null_stop_loss_can_be_initialized_then_only_raised(self) -> None:
        lot = db.insert_portfolio_lot("222", "فملی", "فملی", 10, 1000, 0, stop_loss_rial=None)
        status, updated = db.update_lot_stop_loss_ratchet(lot["id"], 800)
        self.assertEqual(status, "ok")
        self.assertEqual(updated["stop_loss_rial"], 800)
        status, _ = db.update_lot_stop_loss_ratchet(lot["id"], 700)
        self.assertEqual(status, "not_increased")

    def test_high_water_mark_never_decreases(self) -> None:
        lot = db.insert_portfolio_lot("333", "شپنا", "شپنا", 10, 1000, 0)
        self.assertEqual(db.update_lot_high_water_mark(lot["id"], 1200), 1200)
        self.assertEqual(db.update_lot_high_water_mark(lot["id"], 1100), 1200)
        self.assertEqual(db.update_lot_high_water_mark(lot["id"], 1300), 1300)

    def test_market_history_upsert_and_adjustment(self) -> None:
        rows = [
            {"date_int": 14050901, "open": 100.0, "high": 110.0, "low": 90.0, "close": 100.0, "volume": 50.0},
            {"date_int": 14050902, "open": 100.0, "high": 110.0, "low": 90.0, "close": 105.0, "volume": 60.0},
            {"date_int": 14050903, "open": 105.0, "high": 115.0, "low": 95.0, "close": 110.0, "volume": 70.0},
        ]
        self.assertEqual(db.upsert_market_history_rows("555", rows), 3)
        # conflicting insert updates volume but keeps the row count stable
        db.upsert_market_history_rows("555", [{"date_int": 14050903, "open": 1, "high": 1, "low": 1, "close": 110.0, "volume": 71.0}])
        history = db.list_market_history("555")
        self.assertEqual([r["d_even"] for r in history], [14050901, 14050902, 14050903])
        self.assertEqual(history[-1]["volume"], 71.0)

        # Ex-date 14050903 with factor 0.9: only earlier rows are scaled and flagged
        changed = db.apply_history_adjustment("555", 14050903, 0.9)
        self.assertEqual(changed, 2)
        history = db.list_market_history("555")
        self.assertAlmostEqual(history[0]["close"], 90.0, places=3)
        self.assertAlmostEqual(history[1]["close"], 94.5, places=3)
        self.assertEqual(history[0]["adjusted"], 1)
        self.assertEqual(history[2]["adjusted"], 0)
        # Idempotent: already-adjusted rows are skipped
        self.assertEqual(db.apply_history_adjustment("555", 14050903, 0.9), 0)

    def test_average_prior_volume_requires_20_prior_days(self) -> None:
        # newest-first: today + 20 prior days of 1000 each
        rows = [(14050930, 9999.0)] + [(14050900 + i, 1000.0) for i in range(20)]
        avg = utils.average_prior_volume(rows, data_date=14050930, lookback=20)
        self.assertEqual(avg, 1000.0)
        # Without excluding today's value, fewer than 20 prior days remain -> None
        self.assertIsNone(utils.average_prior_volume(rows, data_date=14050901, lookback=20))
        self.assertIsNone(utils.average_prior_volume(rows[:20], data_date=14050930, lookback=20))


@unittest.skipUnless(HAS_THIRD_PARTY, "Requires httpx/cachetools/pydantic installed")
class TestVolumeRatioAndPriceSplit(_TempDbMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._init_temp_db()

    def tearDown(self) -> None:
        self._cleanup_temp_db()

    def test_market_snapshot_volume_ratio_uses_20_day_average_not_base_volume(self) -> None:
        from app.adapters.tsetmc import MarketSnapshot

        snap = MarketSnapshot(
            ins_code="1",
            ticker="x",
            company_name="x",
            volume=2_000_000,
            base_volume=999_999_999,
            avg_volume_20d=1_000_000.0,
        )
        self.assertEqual(snap.volume_ratio, 2.0)

        no_avg = MarketSnapshot(
            ins_code="2", ticker="y", company_name="y", volume=2_000_000, base_volume=1_000_000
        )
        self.assertIsNone(no_avg.volume_ratio)  # never divides by base_volume, never fakes 1.0

    def test_fetch_market_watch_attaches_ratio_from_market_history_fixture(self) -> None:
        from app.adapters.tsetmc import TsetmcAdapter

        # Fixture: 20 prior trading days, 1000 shares each; today's row has 2500 shares -> ratio 2.5
        prior_rows = [
            {"date_int": 14050801 + i, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000.0}
            for i in range(20)
        ]
        db.upsert_market_history_rows("46348559193224090", prior_rows)

        watch_payload = {
            "marketwatch": [
                {
                    "insCode": "46348559193224090",
                    "lva": "فولاد",
                    "lvc": "فولاد مبارکه",
                    "pdv": 1050,
                    "pcl": 1040,
                    "py": 1000,
                    "pMax": 1100,
                    "pMin": 900,
                    "qTotTran5J": 2500,
                    "qTotCap": 2_600_000_000,
                    "zTotTran": 10,
                    "bVol": 9_999_999,
                    "dEven": 14050901,
                    "blDs": [{"n": 1, "pMeDem": 1049, "qTitMeDem": 100, "pMeOf": 1050, "qTitMeOf": 50}],
                }
            ]
        }
        adapter = TsetmcAdapter()
        adapter._get_json = AsyncMock(return_value=watch_payload)  # type: ignore[method-assign]
        snaps = asyncio.run(adapter.fetch_market_watch(force=True))
        self.assertEqual(len(snaps), 1)
        snap = snaps[0]
        self.assertEqual(snap.last_price_rial, 1050)
        self.assertEqual(snap.close_price_rial, 1040)
        self.assertEqual(snap.data_date, 14050901)
        self.assertEqual(snap.avg_volume_20d, 1000.0)
        self.assertEqual(snap.volume_ratio, 2.5)  # 2500 / 1000 — not base_volume 9,999,999

    def test_daily_history_splits_close_and_last_price(self) -> None:
        from app.adapters.tsetmc import TsetmcAdapter

        payload = {
            "closingPriceDaily": [
                {
                    "dEven": 14050902,
                    "priceFirst": 990,
                    "priceMax": 1020,
                    "priceMin": 980,
                    "pClosing": 1005,
                    "pDrCotVal": 1010,
                    "qTotTran5J": 5000,
                },
                {
                    "dEven": 14050901,
                    "priceFirst": 980,
                    "priceMax": 1010,
                    "priceMin": 970,
                    "pClosing": 1000,
                    "pDrCotVal": 1002,
                    "qTotTran5J": 4000,
                },
            ]
        }
        adapter = TsetmcAdapter()
        adapter._get_json = AsyncMock(return_value=payload)  # type: ignore[method-assign]
        bars = asyncio.run(adapter.fetch_daily_history("123", days=2, force=True))
        self.assertEqual([b.date_int for b in bars], [14050901, 14050902])
        self.assertEqual(bars[-1].close, 1005.0)  # pClosing
        self.assertEqual(bars[-1].last_price, 1010.0)  # pDrCotVal

    def test_technical_analysis_uses_closing_series_not_live_price(self) -> None:
        from app.engines.technical import analyze_technicals

        bars = [_bar(14050900 + i, 1000.0 + i * 10.0) for i in range(30)]
        without_fallback = analyze_technicals(bars)
        with_wild_fallback = analyze_technicals(bars, fallback_price_rial=9_999_999)
        self.assertEqual(without_fallback.ema_20, with_wild_fallback.ema_20)
        self.assertEqual(without_fallback.rsi_14, with_wild_fallback.rsi_14)
        self.assertEqual(without_fallback.atr_stop_loss_rial, with_wild_fallback.atr_stop_loss_rial)

    def test_technical_volume_ratio_matches_20_day_average_fixture(self) -> None:
        from app.engines.technical import analyze_technicals

        # 25 bars: previous 20 days (bars[-21:-1]) trade 1000 each, last day trades 3000 -> 3.0
        bars = [_bar(14050900 + i, 1000.0 + i, volume=3000.0 if i == 24 else 1000.0) for i in range(25)]
        report = analyze_technicals(bars)
        self.assertEqual(report.volume_ratio_20d, 3.0)


@unittest.skipUnless(HAS_THIRD_PARTY, "Requires httpx/cachetools/pydantic installed")
class TestEntryStopLossAndHonesty(unittest.TestCase):
    def test_stop_loss_uses_only_candles_before_purchase_date(self) -> None:
        from app.engines.technical import analyze_technicals, compute_stop_loss_from_bars_before

        prior = [_bar(14050901 + i, 1000.0 + i * 5.0, wick=15.0) for i in range(12)]
        crash_today = _bar(14050920, 800.0, wick=200.0)  # today's candle must be excluded
        bars = prior + [crash_today]
        stop = compute_stop_loss_from_bars_before(bars, purchase_date_int=14050920)
        expected = analyze_technicals(prior).atr_stop_loss_rial
        with_today = analyze_technicals(bars).atr_stop_loss_rial
        self.assertEqual(stop, expected)
        self.assertNotEqual(stop, with_today)

    def test_stop_loss_unavailable_when_history_too_short(self) -> None:
        from app.engines.technical import compute_stop_loss_from_bars_before

        self.assertIsNone(compute_stop_loss_from_bars_before([], purchase_date_int=14050920))
        bars = [_bar(14050901 + i, 1000.0) for i in range(4)]
        self.assertIsNone(compute_stop_loss_from_bars_before(bars, purchase_date_int=14050920))

    def test_fundamental_reports_missing_sector_pe_as_null_not_7_2(self) -> None:
        from app.engines.fundamental import evaluate_fundamentals

        rep = evaluate_fundamentals("BOURSE", pe=12.0, sector_pe=None, disclosures=[])
        self.assertIn("در دسترس نیست", rep.summary_fa)
        self.assertNotIn("7.2", rep.summary_fa)

    def test_decision_handles_missing_flow_without_fake_defaults(self) -> None:
        from app.adapters.tsetmc import MarketSnapshot
        from app.engines.decision import compute_orderbook_flow_score, evaluate_dual_role_analysis
        from app.engines.fundamental import FundamentalReport
        from app.engines.rumor_verifier import VerifiedNewsReport
        from app.engines.signal_engine import SignalEvaluation
        from app.engines.technical import analyze_technicals
        from app.schemas import Blocker, SignalContract

        snap = MarketSnapshot(
            ins_code="1",
            ticker="t",
            company_name="t",
            last_price_rial=4000,
            close_price_rial=4000,
            yesterday_price_rial=4000,
            buyer_power_ratio=None,
            real_money_flow_billion_toman=None,
        )
        self.assertEqual(compute_orderbook_flow_score(snap), 55)
        bars = [_bar(14050901 + i, 3000.0 + i * 30.0) for i in range(40)]
        tech = analyze_technicals(bars)
        fund = FundamentalReport(score=60, is_codal_negative=False, has_positive_catalyst=False, summary_fa="بدون کدال", codal_url="https://codal.ir")
        news = VerifiedNewsReport(items=[], has_unverified_only=False)
        sig = SignalContract(
            symbol="t",
            ins_code="1",
            action="NO_DATA",
            horizon="SHORT",
            blockers=[Blocker(code="insufficient_history", message_fa="کندل کافی نیست")],
            reasons=[],
        )
        sig_eval = SignalEvaluation(
            signal=sig,
            confluence_score=0,
            tech_score=0,
            fund_score=60,
            rr_score=0,
            flow_score=0,
            macro_score=0,
            technical=tech,
            factors={},
            codal_verified=True,
            codal_negative_fresh=False,
            price=4000,
        )
        res = evaluate_dual_role_analysis(snap, tech, fund, news, 62, [], sig_eval)
        self.assertIn("قدرت خریدار حقیقی: داده در دسترس نیست", res.buyer_card.evidence.orderbook_flow_summary)
        self.assertIn("تراز پول حقیقی: داده در دسترس نیست", res.buyer_card.evidence.orderbook_flow_summary)
        self.assertEqual(res.last_price_rial, 4000)
        self.assertEqual(res.close_price_rial, 4000)
        self.assertEqual(res.signal.action, "NO_DATA")

    def test_adjustment_helpers(self) -> None:
        from app.engines.adjustment import compute_adjustment_factor, scale_candle

        self.assertAlmostEqual(compute_adjustment_factor(1000.0, 900.0), 0.9)
        self.assertIsNone(compute_adjustment_factor(1000.0, 1002.0))
        self.assertIsNone(compute_adjustment_factor(None, 900.0))
        self.assertIsNone(compute_adjustment_factor(0.0, 900.0))
        scaled = scale_candle({"open": 100, "high": 110, "low": 90, "close": 105, "volume": 500}, 0.9)
        self.assertEqual(scaled["close"], 94.5)
        self.assertEqual(scaled["adjusted"], 1)
        self.assertEqual(scaled["volume"], 500)

    def test_tehran_market_hours_use_zoneinfo(self) -> None:
        tz = ZoneInfo("Asia/Tehran")
        wednesday = datetime(2026, 12, 23, 9, 30, tzinfo=tz)
        friday = datetime(2026, 12, 25, 9, 30, tzinfo=tz)
        after_close = datetime(2026, 12, 23, 12, 31, tzinfo=tz)
        weekdays = ["sat", "sun", "mon", "tue", "wed"]
        self.assertEqual(wednesday.utcoffset().total_seconds(), 3.5 * 3600)
        self.assertTrue(utils.is_market_hours(wednesday, "09:00", "12:30", weekdays))
        self.assertFalse(utils.is_market_hours(friday, "09:00", "12:30", weekdays))
        self.assertFalse(utils.is_market_hours(after_close, "09:00", "12:30", weekdays))
        self.assertEqual(utils.jalali_date_int_for(wednesday), 14051002)


@unittest.skipUnless(HAS_THIRD_PARTY, "Requires fastapi/httpx/pydantic installed")
class TestApiPhase1(_TempDbMixin, unittest.TestCase):
    TOKEN = "phase1-test-token"

    def setUp(self) -> None:
        self._init_temp_db()
        self._old_env = {k: os.environ.get(k) for k in ("ENVIRONMENT", "API_ACCESS_TOKEN", "ENABLE_SCHEDULER", "API_RATE_LIMIT_PER_MINUTE", "DB_PATH")}
        os.environ["ENVIRONMENT"] = "development"
        os.environ["API_ACCESS_TOKEN"] = self.TOKEN
        os.environ["ENABLE_SCHEDULER"] = "false"
        os.environ["DB_PATH"] = self.db_path
        os.environ["API_RATE_LIMIT_PER_MINUTE"] = "4"
        _reset_settings_env()

    def tearDown(self) -> None:
        for key, value in self._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        _reset_settings_env()
        self._cleanup_temp_db()

    def _client(self):
        from fastapi.testclient import TestClient

        from app.main import create_app

        app = create_app()

        class _FakeEngine:
            async def stream_hot_picks(self, force: bool = False):
                yield 'event: final_result\ndata: {"ok": true}\n\n'

        class _FakeTsetmc:
            def __init__(self, bars):
                self._bars = bars

            async def fetch_daily_history(self, ins_code, days=120, force=False):
                return list(self._bars)

        return TestClient(app), app, _FakeEngine, _FakeTsetmc

    def test_auth_required_for_rest_and_sse_and_ok_with_token(self) -> None:
        client, app, fake_engine, _ = self._client()
        headers = {"Authorization": f"Bearer {self.TOKEN}"}
        with client:
            app.state.hot_picks_engine = fake_engine()
            # REST without token -> 401
            self.assertEqual(client.get("/api/v1/portfolio").status_code, 401)
            self.assertEqual(client.get("/api/v1/ledger/performance").status_code, 401)
            # SSE without token -> 401
            self.assertEqual(client.get("/api/v1/hot-picks/stream").status_code, 401)
            # With token -> 200
            self.assertEqual(client.get("/api/v1/portfolio", headers=headers).status_code, 200)
            sse = client.get("/api/v1/hot-picks/stream", headers=headers)
            self.assertEqual(sse.status_code, 200)
            self.assertIn("final_result", sse.text)
            # Health stays public
            self.assertEqual(client.get("/api/v1/system/health").status_code, 200)

    def test_rate_limit_returns_429_after_limit(self) -> None:
        client, app, fake_engine, _ = self._client()
        headers = {"Authorization": f"Bearer {self.TOKEN}"}
        with client:
            app.state.hot_picks_engine = fake_engine()
            codes = [client.get("/api/v1/hot-picks/stream", headers=headers).status_code for _ in range(5)]
            self.assertEqual(codes[:4], [200, 200, 200, 200])
            self.assertEqual(codes[4], 429)

    def test_production_without_token_refuses_to_start(self) -> None:
        from fastapi.testclient import TestClient

        from app.main import create_app

        os.environ["ENVIRONMENT"] = "production"
        os.environ["API_ACCESS_TOKEN"] = ""
        _reset_settings_env()
        app = create_app()
        with self.assertRaises(RuntimeError) as ctx:
            with TestClient(app):
                pass
        self.assertIn("API_ACCESS_TOKEN is required in production", str(ctx.exception))

    def test_add_lot_computes_and_stores_stop_loss_or_reports_unavailable(self) -> None:
        client, app, _, fake_tsetmc = self._client()
        headers = {"Authorization": f"Bearer {self.TOKEN}"}
        bars = [_bar(14050901 + i, 1000.0 + i * 10.0, wick=15.0) for i in range(15)]
        payload = {
            "ins_code": "46348559193224090",
            "ticker": "فولاد",
            "company_name": "فولاد مبارکه",
            "quantity": 1000,
            "buy_price_rial": 1200,
        }
        with client:
            app.state.tsetmc = fake_tsetmc(bars)
            res = client.post("/api/v1/portfolio/lots", json=payload, headers=headers)
            self.assertEqual(res.status_code, 201, res.text)
            body = res.json()
            self.assertEqual(body["stop_loss_status"], "set")
            self.assertIsInstance(body["stop_loss_rial"], int)
            self.assertGreater(body["stop_loss_rial"], 0)
            self.assertLess(body["stop_loss_rial"], 1200)
            self.assertIsNone(body["high_water_mark_rial"])
            lot_id = body["id"]

            # PATCH: lowering the stop is rejected with 422 and the Persian message
            lower = client.patch(
                f"/api/v1/portfolio/lots/{lot_id}/stop-loss",
                json={"stop_loss_rial": body["stop_loss_rial"] - 10},
                headers=headers,
            )
            self.assertEqual(lower.status_code, 422)
            self.assertEqual(lower.json()["detail"], "حد ضرر فقط قابل افزایش است")

            higher_value = body["stop_loss_rial"] + 50
            higher = client.patch(
                f"/api/v1/portfolio/lots/{lot_id}/stop-loss",
                json={"stop_loss_rial": higher_value},
                headers=headers,
            )
            self.assertEqual(higher.status_code, 200)
            self.assertEqual(higher.json()["stop_loss_rial"], higher_value)

            # Second lot whose history is unavailable -> NULL stop + explicit status
            app.state.tsetmc = fake_tsetmc([])
            res2 = client.post(
                "/api/v1/portfolio/lots",
                json={**payload, "ins_code": "35425587644337450", "ticker": "فملی"},
                headers=headers,
            )
            self.assertEqual(res2.status_code, 201, res2.text)
            body2 = res2.json()
            self.assertIsNone(body2["stop_loss_rial"])
            self.assertEqual(body2["stop_loss_status"], "unavailable")

            # Health reports the uncovered lot (detailed telemetry requires the token)
            health = client.get("/api/v1/system/health", headers=headers).json()
            self.assertEqual(health["stop_loss"]["active_lots"], 2)
            self.assertEqual(health["stop_loss"]["covered_lots"], 1)
            self.assertEqual(health["stop_loss"]["uncovered_lot_ids"], [body2["id"]])

            # Delete removes the lot; patching it afterwards -> 404
            self.assertEqual(client.delete(f"/api/v1/portfolio/lots/{lot_id}", headers=headers).status_code, 200)
            gone = client.patch(
                f"/api/v1/portfolio/lots/{lot_id}/stop-loss",
                json={"stop_loss_rial": 999999},
                headers=headers,
            )
            self.assertEqual(gone.status_code, 404)

    def test_post_close_job_inserts_todays_row_into_market_history(self) -> None:
        from app.adapters.tsetmc import CandleBar, MarketSnapshot
        from app.main import _job_post_close_scan

        client, app, _, _ = self._client()

        class _FakeWatchTsetmc:
            async def fetch_market_watch(self, force: bool = False):
                return [
                    MarketSnapshot(
                        ins_code="46348559193224090",
                        ticker="فولاد",
                        company_name="فولاد مبارکه",
                        volume=2500,
                        base_volume=1,
                        data_date=14051002,
                        last_price_rial=1050,
                        close_price_rial=1040,
                    ),
                    # Not traded today (volume == 0) -> must not receive a history row
                    MarketSnapshot(
                        ins_code="999",
                        ticker="بدون‌معامله",
                        company_name="شرکت آزمایشی",
                        volume=0,
                        base_volume=1,
                        data_date=14051002,
                    ),
                ]

            async def fetch_daily_history(self, ins_code, days=3, force=False):
                return [
                    CandleBar(date_int=14051001, open=1000.0, high=1010.0, low=990.0, close=1000.0, volume=1000.0, last_price=1000.0),
                    CandleBar(date_int=14051002, open=1030.0, high=1060.0, low=1020.0, close=1040.0, volume=2500.0, last_price=1050.0),
                ]

        with client:
            app.state.tsetmc = _FakeWatchTsetmc()
            asyncio.run(_job_post_close_scan(app))

        # Real SQL query against the SQLite file written by the job
        conn = sqlite3.connect(self.db_path)
        try:
            rows = conn.execute(
                "SELECT ins_code, d_even, close, volume, adjusted FROM market_history WHERE ins_code = '46348559193224090' ORDER BY ins_code, d_even"
            ).fetchall()
        finally:
            conn.close()
        self.assertEqual(rows, [("46348559193224090", 14051002, 1040.0, 2500.0, 0)])
        self.assertEqual(db.list_market_history("999"), [])
        # Phase 2: the same job also keeps the TEDPIX index history fresh for the regime
        index_rows = db.list_market_history("32097828799138957")
        self.assertGreaterEqual(len(index_rows), 1)

    def test_candles_endpoint_reads_server_history(self) -> None:
        client, _, _, _ = self._client()
        headers = {"Authorization": f"Bearer {self.TOKEN}"}
        rows = [
            {"date_int": 14050901 + i, "open": 100.0 + i, "high": 101.0 + i, "low": 99.0 + i, "close": 100.5 + i, "volume": 1000.0 + i}
            for i in range(25)
        ]
        db.upsert_market_history_rows("46348559193224090", rows)
        with client:
            res = client.get("/api/v1/instruments/46348559193224090/candles?days=25", headers=headers)
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertEqual(body["count"], 25)
            self.assertEqual(body["data_date"], 14050925)
            self.assertEqual(body["source"], "market_history")
            self.assertEqual(body["candles"][0]["close"], 100.5)
            self.assertFalse(body["adjusted"])

    def test_ledger_performance_returns_real_mean_median_or_empty(self) -> None:
        client, _, _, _ = self._client()
        headers = {"Authorization": f"Bearer {self.TOKEN}"}
        with client:
            empty = client.get("/api/v1/ledger/performance", headers=headers).json()
            self.assertEqual(empty["total_recommendations"], 0)
            self.assertEqual(empty["records"], [])
            self.assertEqual(empty["avg_20d_return_pct"], 0.0)

            for idx, (r5, r20) in enumerate([(3.0, 10.0), (1.0, -2.0), (5.0, 4.0)]):
                db.insert_ledger_entry(
                    {
                        "id": f"entry-{idx}",
                        "source_type": "ANALYSIS",
                        "ins_code": "1",
                        "ticker": "فولاد",
                        "role": "BUYER",
                        "action_code": "BUY_CANDIDATE",
                        "confluence_score": 80,
                        "price_at_rec_rial": 1000,
                        "stop_loss_rial": 900,
                        "target_rial": 1200,
                        "created_at": f"2026-12-0{idx + 1}T10:00:00Z",
                    }
                )
                with db.db_conn() as conn:
                    conn.execute(
                        "UPDATE recommendation_ledger SET eval_5d_return_pct = ?, eval_20d_return_pct = ? WHERE id = ?",
                        (r5, r20, f"entry-{idx}"),
                    )
            perf = client.get("/api/v1/ledger/performance", headers=headers).json()
            self.assertEqual(perf["total_recommendations"], 3)
            self.assertEqual(perf["evaluated_count"], 3)
            self.assertEqual(perf["avg_5d_return_pct"], 3.0)
            self.assertEqual(perf["median_5d_return_pct"], 3.0)
            self.assertEqual(perf["avg_20d_return_pct"], 4.0)
            self.assertEqual(perf["median_20d_return_pct"], 4.0)
            self.assertEqual(perf["win_rate_pct"], 66.7)
            self.assertEqual(len(perf["records"]), 3)

    def test_ledger_job_uses_closing_price_of_the_5th_trading_day_after_recommendation(self) -> None:
        from app.main import _job_evaluate_ledger

        created_d = utils.jalali_date_int_for(datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Asia/Tehran")))
        db.insert_ledger_entry(
            {
                "id": "eval-entry",
                "source_type": "ANALYSIS",
                "ins_code": "777",
                "ticker": "فولاد",
                "role": "BUYER",
                "action_code": "BUY_CANDIDATE",
                "confluence_score": 80,
                "price_at_rec_rial": 10000,
                "stop_loss_rial": 9000,
                "target_rial": 12000,
                "created_at": "2026-12-01T06:30:00Z",
            }
        )
        # 5 trading days after the recommendation: closes 10100, 10200, ..., 10500 (5th = 10500)
        rows = [
            {"date_int": created_d + 1 + i, "open": 10000.0, "high": 10000.0, "low": 10000.0, "close": 10100.0 + i * 100.0, "volume": 1000.0}
            for i in range(5)
        ]
        db.upsert_market_history_rows("777", rows)
        # Index: base close on the recommendation day 20000, 20 trading days later 21000 -> +5%
        db.upsert_market_history_rows(
            "32097828799138957",
            [{"date_int": created_d, "open": 20000.0, "high": 20000.0, "low": 20000.0, "close": 20000.0, "volume": 1.0}],
        )
        db.upsert_market_history_rows(
            "32097828799138957",
            [
                {"date_int": created_d + 1 + i, "open": 20500.0, "high": 20500.0, "low": 20500.0, "close": 21000.0 if i == 19 else 20500.0, "volume": 1.0}
                for i in range(20)
            ],
        )

        asyncio.run(_job_evaluate_ledger(None))  # type: ignore[arg-type]

        entry = db.list_ledger_entries(limit=5)[0]
        expected_5d = round(utils.net_pnl_pct(10000, 10500, 0.003712, 0.008788), 2)
        self.assertEqual(entry["eval_5d_return_pct"], expected_5d)
        self.assertIsNone(entry["eval_20d_return_pct"])  # not enough history yet — stays unfinished
        self.assertEqual(entry["benchmark_20d_pct"], 5.0)

        # Running the job again must not corrupt existing values (idempotent)
        asyncio.run(_job_evaluate_ledger(None))  # type: ignore[arg-type]
        entry_again = db.list_ledger_entries(limit=5)[0]
        self.assertEqual(entry_again["eval_5d_return_pct"], expected_5d)
        self.assertEqual(entry_again["benchmark_20d_pct"], 5.0)


class TestSanitizeErrorText(unittest.TestCase):
    def test_sanitizer_removes_query_keys_bot_tokens_and_bearer_values(self) -> None:
        raw = (
            "Client error '403 Forbidden' for url 'https://BrsApi.ir/Api/Tsetmc/AllSymbols.php?key=SUPER_SECRET' "
            "via bot123456789:AAH-secret_bot_token and Authorization: Bearer abc.def-123"
        )
        cleaned = utils.sanitize_error_text(raw)
        self.assertNotIn("SUPER_SECRET", cleaned)
        self.assertNotIn("123456789:AAH-secret_bot_token", cleaned)
        self.assertNotIn("abc.def-123", cleaned)
        self.assertIn("[redacted]", cleaned)
        self.assertNotIn("SUPER_SECRET", utils.sanitize_error_text("https://x.ir/api?token=tok123&a=1"))
        self.assertLessEqual(len(utils.sanitize_error_text("x" * 500)), 180)


@unittest.skipUnless(HAS_THIRD_PARTY, "Requires httpx/cachetools/pydantic installed")
class TestTsetmcSnapshotRegression(unittest.TestCase):
    def test_direct_snapshot_daily_change_uses_previous_price_as_denominator(self) -> None:
        from app.adapters.tsetmc import TsetmcAdapter

        adapter = TsetmcAdapter()
        adapter._market_cache["watch"] = []  # watch cache hit (empty) -> force direct fallback

        async def fake_get_json(url: str, provider_id: str):
            if "GetInstrumentInfo" in url:
                return {"instrumentInfo": {"lVal18AFC": "فولاد", "lVal30": "فولاد مبارکه", "baseVol": 100}}
            if "GetClosingPriceInfo" in url:
                return {
                    "closingPriceInfo": {
                        "pClosing": 1050,
                        "pDrCotVal": 1100,
                        "priceYesterday": 1000,
                        "qTotTran5J": 500,
                        "zTotTran": 10,
                        "dEven": 14051002,
                    }
                }
            return None  # clientType enrichment unavailable

        adapter._get_json = fake_get_json  # type: ignore[method-assign]
        snap = asyncio.run(adapter.fetch_symbol_snapshot("46348559193224090"))
        self.assertIsNotNone(snap)
        assert snap is not None
        # (1100 - 1000) / 1000 * 100 = +10.0% (the old buggy formula divided by 1.0 and returned 10000%).
        self.assertEqual(snap.daily_change_pct, 10.0)
        self.assertEqual(snap.yesterday_price_rial, 1000)


if __name__ == "__main__":
    unittest.main()
