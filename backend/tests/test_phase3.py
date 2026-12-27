"""Phase 3 acceptance tests: walk-forward backtest, honest ledger, disk budget, deploy.

All numbers in the ledger tests are hand-computed from the stored fixture candles
(fee rates: buy 0.003712, sell+tax 0.008788 -> 1.25% round trip).
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import http.server
import importlib.util
import io
import json
import logging
import os
import stat
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
SCRIPTS_DIR = BACKEND_DIR / "scripts"
for extra in (BACKEND_DIR, SCRIPTS_DIR):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from app import db, utils  # noqa: E402

HAS_THIRD_PARTY = all(
    importlib.util.find_spec(pkg) is not None for pkg in ("pydantic", "httpx", "cachetools", "fastapi")
)

BUY_RATE = 0.003712
SELL_RATE = 0.008788
INDEX_INS_CODE = "32097828799138957"


def _reset_settings_env() -> None:
    from app.config import get_settings

    get_settings.cache_clear()


def _trading_dates_after(start_jalali: int, count: int):
    dates = []
    day = utils.jalali_int_to_date(start_jalali) + timedelta(days=1)
    while len(dates) < count:
        if day.weekday() != 4:
            dates.append(utils.date_to_jalali_int(day))
        day += timedelta(days=1)
    return dates


class _TempDbMixin:
    def _init_temp_db(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "phase3_test.db")
        db.set_db_path_for_tests(self.db_path)

    def _cleanup_temp_db(self) -> None:
        self.tmp_dir.cleanup()


class _DbTestBase(_TempDbMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._init_temp_db()
        self._old_env = {k: os.environ.get(k) for k in (
            "ENVIRONMENT", "API_ACCESS_TOKEN", "ENABLE_SCHEDULER", "DB_PATH",
            "API_RATE_LIMIT_PER_MINUTE", "LEDGER_EXPERIMENTAL_LABEL", "BACKUP_DIR", "LOG_DIR",
        )}
        os.environ["ENVIRONMENT"] = "development"
        os.environ["ENABLE_SCHEDULER"] = "false"
        os.environ["DB_PATH"] = self.db_path
        os.environ["BACKUP_DIR"] = os.path.join(self.tmp_dir.name, "backups")
        os.environ["LOG_DIR"] = os.path.join(self.tmp_dir.name, "logs")
        os.environ.pop("API_ACCESS_TOKEN", None)
        os.environ.pop("LEDGER_EXPERIMENTAL_LABEL", None)
        _reset_settings_env()

    def tearDown(self) -> None:
        for key, value in self._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        _reset_settings_env()
        self._cleanup_temp_db()


# ---------------------------------------------------------------------------
# Backtest core (hand-computed numbers)
# ---------------------------------------------------------------------------


class TestBacktestCore(unittest.TestCase):
    def setUp(self) -> None:
        import backtest

        self.bt = backtest
        self.settings = backtest.Settings()

    def _bars(self, rows):
        return [{"d": 14050101 + i, "open": o, "high": h, "low": l, "close": c, "volume": v} for i, (o, h, l, c, v) in enumerate(rows)]

    def test_stop_wins_when_target_and_stop_touched_in_same_candle(self) -> None:
        # Signal close=100; entry day open=100, high=112 (>=110 target), low=95 (<=96 stop).
        bars = self._bars([
            (99, 101, 98, 100, 1000),
            (100, 112, 95, 101, 1000),
            (101, 115, 100, 110, 1000),
        ])
        trade = self.bt.simulate_trade(bars, 0, target=110, stop=96, horizon_days=3, settings=self.settings, slippage_pct=0.5)
        # entry = 100*1.005 = 100.5 ; stop fill = 96*0.995 = 95.52 ; fees buy 0.003712 / sell 0.008788
        # net = (95.52*(1-0.008788)) / (100.5*(1+0.003712)) - 1 = -6.14%
        self.assertTrue(trade["executed"])
        self.assertEqual(trade["exit_reason"], "stop_hit")
        self.assertEqual(trade["net_return_pct"], -6.14)

    def test_target_hit_exit_at_target_without_favorable_slippage(self) -> None:
        bars = self._bars([
            (99, 101, 98, 100, 1000),
            (100, 112, 99, 111, 1000),
            (111, 120, 109, 118, 1000),
        ])
        trade = self.bt.simulate_trade(bars, 0, target=110, stop=96, horizon_days=3, settings=self.settings, slippage_pct=0.5)
        # entry = 100.5 ; exit = 110 (target, no positive slippage) -> +8.09%
        self.assertEqual(trade["exit_reason"], "target_hit")
        self.assertEqual(trade["net_return_pct"], 8.09)

    def test_horizon_close_exit_when_no_level_is_touched(self) -> None:
        bars = self._bars([
            (99, 101, 98, 100, 1000),
            (100, 104, 97, 103, 1000),
            (103, 106, 101, 105, 1000),
        ])
        trade = self.bt.simulate_trade(bars, 0, target=130, stop=90, horizon_days=2, settings=self.settings, slippage_pct=0.5)
        # horizon=2 trading days after signal -> exit at close of bar index 2 (105) minus slippage 0.5%
        # entry=100.5 ; exit=105*0.995=104.475 -> (104.475*0.991212)/(100.5*1.003712)-1 = +2.66%
        self.assertEqual(trade["exit_reason"], "horizon_close")
        self.assertEqual(trade["holding_days"], 2)
        expected = round(((105 * 0.995 * (1 - SELL_RATE)) / (100 * 1.005 * (1 + BUY_RATE)) - 1) * 100, 2)
        self.assertEqual(trade["net_return_pct"], expected)
        self.assertEqual(trade["net_return_pct"], 2.66)

    def test_buy_queue_lock_entry_is_recorded_not_executed(self) -> None:
        # Entry candle is flat and gaps +5% above signal close -> locked buy queue approximation.
        bars = self._bars([
            (99, 101, 98, 100, 1000),
            (105, 105, 105, 105, 500),
            (105, 110, 104, 108, 1000),
        ])
        trade = self.bt.simulate_trade(bars, 0, target=120, stop=90, horizon_days=2, settings=self.settings, slippage_pct=0.5)
        self.assertFalse(trade["executed"])
        self.assertEqual(trade["reason"], "buy_queue_locked_approx")

    def test_gap_down_stop_exit_uses_worse_open_price(self) -> None:
        bars = self._bars([
            (99, 101, 98, 100, 1000),
            (100, 101, 99, 100, 1000),
            (90, 91, 88, 89, 1000),
        ])
        trade = self.bt.simulate_trade(bars, 0, target=120, stop=96, horizon_days=3, settings=self.settings, slippage_pct=0.5)
        self.assertEqual(trade["exit_reason"], "stop_hit")
        # gap opens at 90 (below stop 96): fill = 90*0.995 = 89.55
        self.assertEqual(trade["exit_price"], 89.55)

    def test_trade_crossing_window_boundary_is_excluded(self) -> None:
        bars = self._bars([
            (99, 101, 98, 100, 1000),
            (100, 104, 97, 103, 1000),
            (103, 106, 101, 105, 1000),
        ])
        trade = self.bt.simulate_trade(
            bars, 0, target=130, stop=90, horizon_days=2, settings=self.settings, slippage_pct=0.5,
            max_exit_date=bars[1]["d"],
        )
        self.assertFalse(trade["executed"])
        self.assertEqual(trade["reason"], "crosses_window_boundary")

    def test_metrics_hand_computed(self) -> None:
        trades = [
            {"executed": True, "net_return_pct": 10.0, "exit_date": 3, "ins_code": "A"},
            {"executed": True, "net_return_pct": -5.0, "exit_date": 2, "ins_code": "A"},
            {"executed": True, "net_return_pct": 2.0, "exit_date": 4, "ins_code": "A"},
            {"executed": False, "reason": "buy_queue_locked_approx"},
        ]
        m = self.bt.compute_metrics(trades)
        self.assertEqual(m["trades_executed"], 3)
        self.assertEqual(m["trades_not_executed"], 1)
        self.assertEqual(m["hit_rate_pct"], 66.7)
        self.assertEqual(m["expectancy_pct"], round((10 - 5 + 2) / 3, 3))
        self.assertEqual(m["profit_factor"], 2.4)  # gross profit 12 / gross loss 5
        # compounded in exit order (-5, +10, +2): 1.0 -> 0.95 -> 1.045 -> 1.0659; peak 1.0 -> dd = 5.0%
        self.assertEqual(m["max_drawdown_pct"], 5.0)

    def test_percentile_linear_interpolation(self) -> None:
        values = [1.0, 2.0, 3.0, 4.0, 5.0]
        self.assertAlmostEqual(self.bt._percentile(values, 50.0), 3.0)
        self.assertAlmostEqual(self.bt._percentile(values, 90.0), 4.6)
        self.assertEqual(self.bt._percentile([], 90.0), 0.0)

    def test_experimental_label_thresholds(self) -> None:
        passing = self.bt.evaluate_experimental_label(
            {"trades_executed": 100, "expectancy_pct": 0.5, "profit_factor": 1.3}, 90.0
        )
        self.assertTrue(passing["criteria_met"])
        self.assertTrue(all(passing["checks"].values()))
        failing_trades = self.bt.evaluate_experimental_label(
            {"trades_executed": 99, "expectancy_pct": 5.0, "profit_factor": 3.0}, 99.0
        )
        self.assertFalse(failing_trades["criteria_met"])
        self.assertFalse(failing_trades["checks"]["min_test_trades"])
        failing_loss = self.bt.evaluate_experimental_label(
            {"trades_executed": 150, "expectancy_pct": -0.1, "profit_factor": 0.9}, 50.0
        )
        self.assertFalse(failing_loss["criteria_met"])
        self.assertFalse(failing_loss["checks"]["positive_expectancy"])
        self.assertFalse(failing_loss["checks"]["profit_factor_ge_1_3"])
        self.assertFalse(failing_loss["checks"]["beats_random_p90"])

    def test_walk_forward_windows_have_three_consecutive_test_windows(self) -> None:
        dates = []
        for year in range(1400, 1405):
            dates.extend([year * 10000 + 101 + i for i in range(10)])
        windows, warnings = self.bt.build_walk_forward_windows(dates, train_years=2, test_years=1)
        # train 1400-1401 / test 1402 ; train 1401-1402 / test 1403 ; train 1402-1403 / test 1404
        self.assertEqual([w["test_start_date"] // 10000 for w in windows], [1402, 1403, 1404])
        self.assertEqual(warnings, [])
        short_windows, short_warnings = self.bt.build_walk_forward_windows(dates[:15], train_years=2, test_years=1)
        self.assertLess(len(short_windows), 3)
        self.assertTrue(short_warnings)

    def test_load_history_reads_read_only_database(self) -> None:
        import make_fixture_db

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "fixture.db")
            make_fixture_db.build_fixture_db(path, symbols=2, years=2)
            os.chmod(path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)  # 0o444
            bars_by_symbol, index_bars = self.bt.load_history(path)
            self.assertEqual(len(bars_by_symbol), 2)
            self.assertTrue(index_bars)
            first_code = sorted(bars_by_symbol)[0]
            self.assertIn("close", bars_by_symbol[first_code][0])
            with self.assertRaises(FileNotFoundError):
                self.bt.load_history(os.path.join(tmp, "missing.db"))

    def test_backtest_end_to_end_writes_json_markdown_with_all_metrics(self) -> None:
        import make_fixture_db

        with tempfile.TemporaryDirectory() as tmp:
            db_file = os.path.join(tmp, "fixture.db")
            out_dir = os.path.join(tmp, "out")
            make_fixture_db.build_fixture_db(db_file, symbols=3, years=4)
            before = hashlib.sha256(Path(db_file).read_bytes()).hexdigest()
            report = self.bt.run_backtest(
                db_path=db_file,
                out_dir=out_dir,
                train_years=1,
                test_years=1,
                baseline_samples=100,
                train_stride=2,
                configs=[self.bt.CANDIDATE_CONFIGS[0]],
                progress=False,
            )
            # read-only guarantee: DB bytes are unchanged
            self.assertEqual(hashlib.sha256(Path(db_file).read_bytes()).hexdigest(), before)
            self.assertTrue(report["read_only"])
            self.assertIn("ساختگی", report["synthetic_disclaimer_fa"] or "")
            files = report["_output_files"]
            self.assertTrue(os.path.isfile(files["json"]))
            self.assertTrue(os.path.isfile(files["markdown"]))
            self.assertTrue(os.path.isfile(os.path.join(out_dir, "latest_backtest.json")))
            md = Path(files["markdown"]).read_text(encoding="utf-8")
            for needle in ("بک‌تست Walk-Forward", "تفکیک per horizon", "تفکیک per blocker", "baseline تصادفی", "گام ۳.۳", "آزمایشی"):
                self.assertIn(needle, md)

            data = json.loads(Path(files["json"]).read_text(encoding="utf-8"))
            tr = data["test_results"]
            for key in ("overall", "per_horizon", "per_window", "per_blocker", "index_comparison", "random_baseline"):
                self.assertIn(key, tr)
            for key in ("trades_executed", "hit_rate_pct", "avg_net_return_pct", "expectancy_pct", "profit_factor", "max_drawdown_pct"):
                self.assertIn(key, tr["overall"])
            self.assertEqual(set(tr["per_horizon"].keys()), {"SHORT", "MEDIUM"})
            # baseline must have at least 100 samples and a real pool of levels
            rb = tr["random_baseline"]
            self.assertGreaterEqual(rb["samples"], 100)
            self.assertIsNotNone(tr["per_blocker"])
            self.assertIn("index_total_return_pct", tr["index_comparison"])
            self.assertIn("engine_expectancy_percentile_vs_random", tr["index_comparison"])
            # every tested configuration is recorded for every window
            self.assertEqual(len(data["configs"]["grid"]), 1)
            self.assertEqual(len(data["configs"]["train_results"]), len(data["data_summary"]["window_ranges"]))
            self.assertEqual(len(data["configs"]["selected_per_window"]), len(data["data_summary"]["window_ranges"]))
            # step 3.3 label report
            label = data["experimental_label"]
            self.assertEqual(set(label["checks"].keys()), {
                "min_test_trades", "positive_expectancy", "profit_factor_ge_1_3", "beats_random_p90",
            })
            self.assertIn("criteria_met", label)
            self.assertIn("decision_fa", label)
            # synthetic pipeline should produce executed trades once 120 candles exist
            self.assertGreater(tr["overall"]["trades_executed"], 0)
            self.assertTrue(tr["trades"], "trades list must be included in JSON")
            # assumptions are recorded explicitly (locked buy queue, daily band, etc.)
            assumptions = "".join(data["input_assumptions_fa"])
            self.assertIn("صف خرید", assumptions)
            self.assertIn("±۵٪", assumptions)


# ---------------------------------------------------------------------------
# Honest ledger: migration, 5/20/60 close evaluation, hits, idempotency, API
# ---------------------------------------------------------------------------


class TestLedgerJobPhase3(_DbTestBase):
    def _seed_bars(self, ins_code: str, start_date: int, closes_highs_lows):
        dates = _trading_dates_after(start_date, len(closes_highs_lows))
        rows = []
        for i, (close, high, low) in enumerate(closes_highs_lows):
            rows.append({
                "date_int": dates[i],
                "open": close,
                "high": high,
                "low": low,
                "close": close,
                "volume": 1000.0,
            })
        db.upsert_market_history_rows(ins_code, rows)
        return dates

    def _standard_series(self):
        # 60 bars: bar4 high 11100 touches target 11000; bar5 close 11000; bar20 close 12000; bar60 close 9000.
        series = []
        for i in range(1, 61):
            if i == 4:
                series.append((10800.0, 11100.0, 10300.0))
            elif i == 5:
                series.append((11000.0, 11050.0, 10900.0))
            elif i == 20:
                series.append((12000.0, 12100.0, 11900.0))
            elif i == 60:
                series.append((9000.0, 9100.0, 8900.0))
            else:
                series.append((10500.0, 10600.0, 10400.0))
        return series

    def test_evaluation_uses_5th_20th_60th_closing_price_and_records_hits(self) -> None:
        from app.main import _job_evaluate_ledger

        created_d = utils.jalali_date_int_for(datetime(2026, 12, 16, 8, 0, tzinfo=timezone.utc), "Asia/Tehran")
        db.insert_ledger_entry({
            "id": "buy-1", "source_type": "ANALYSIS", "ins_code": "555", "ticker": "فولاد",
            "role": "BUYER", "action_code": "BUY_CANDIDATE", "confluence_score": 80,
            "price_at_rec_rial": 10000, "stop_loss_rial": 8000, "target_rial": 11000,
            "horizon": "SHORT", "engine_version": "2.3.0",
            "created_at": "2026-12-16T08:00:00Z",
        })
        dates = self._seed_bars("555", created_d, self._standard_series())
        # benchmark: index close on created_d 2000 -> 20th trading day after: 2200 (+10%)
        db.upsert_market_history_rows(INDEX_INS_CODE, [{"date_int": created_d, "open": 2000.0, "high": 2000.0, "low": 2000.0, "close": 2000.0, "volume": 1.0}])
        idx_rows = [
            {"date_int": dates[i], "open": 2100.0, "high": 2100.0, "low": 2100.0, "close": 2200.0 if i == 19 else 2100.0, "volume": 1.0}
            for i in range(20)
        ]
        db.upsert_market_history_rows(INDEX_INS_CODE, idx_rows)

        asyncio.run(_job_evaluate_ledger(None))  # type: ignore[arg-type]

        entry = [r for r in db.list_ledger_entries(limit=10) if r["id"] == "buy-1"][0]
        # hand-computed with buy 0.003712 / sell+tax 0.008788:
        # 5d: 11000 -> +8.63% ; 20d: 12000 -> +18.51% ; 60d: 9000 -> -11.12%
        self.assertEqual(entry["eval_5d_return_pct"], 8.63)
        self.assertEqual(entry["eval_20d_return_pct"], 18.51)
        self.assertEqual(entry["eval_60d_return_pct"], -11.12)
        self.assertEqual(entry["benchmark_20d_pct"], 10.0)
        self.assertEqual(entry["target_hit"], 1)
        self.assertEqual(entry["target_hit_date"], dates[3])  # 4th trading day after recommendation
        self.assertEqual(entry["stop_hit"], 0)
        self.assertIsNone(entry["stop_hit_date"])
        self.assertEqual(entry["horizon"], "SHORT")
        self.assertEqual(entry["engine_version"], "2.3.0")
        self.assertIsNotNone(entry["evaluated_at"])

        # idempotency: a second run must not change anything (including evaluated_at)
        evaluated_at_first = entry["evaluated_at"]
        asyncio.run(_job_evaluate_ledger(None))  # type: ignore[arg-type]
        again = [r for r in db.list_ledger_entries(limit=10) if r["id"] == "buy-1"][0]
        for key in ("eval_5d_return_pct", "eval_20d_return_pct", "eval_60d_return_pct", "benchmark_20d_pct",
                    "target_hit", "stop_hit", "target_hit_date", "stop_hit_date", "evaluated_at"):
            self.assertEqual(again[key], entry[key], msg=f"{key} changed on re-run")
        self.assertEqual(again["evaluated_at"], evaluated_at_first)

    def test_stop_hit_records_first_low_break_date(self) -> None:
        from app.main import _job_evaluate_ledger

        created_d = utils.jalali_date_int_for(datetime(2026, 12, 16, 8, 0, tzinfo=timezone.utc), "Asia/Tehran")
        db.insert_ledger_entry({
            "id": "buy-stop", "source_type": "ANALYSIS", "ins_code": "556", "ticker": "فملی",
            "role": "BUYER", "action_code": "BUY_CANDIDATE", "confluence_score": 75,
            "price_at_rec_rial": 10000, "stop_loss_rial": 9500, "target_rial": 12500,
            "created_at": "2026-12-16T08:00:00Z",
        })
        series = [(10000.0, 10100.0, 9900.0)] * 60
        series[9] = (9400.0, 9450.0, 9350.0)   # bar 10: low 9350 <= stop 9500
        series[14] = (9300.0, 9350.0, 9200.0)  # later lower low; first hit must stay bar 10
        dates = self._seed_bars("556", created_d, series)

        asyncio.run(_job_evaluate_ledger(None))  # type: ignore[arg-type]

        entry = [r for r in db.list_ledger_entries(limit=10) if r["id"] == "buy-stop"][0]
        self.assertEqual(entry["stop_hit"], 1)
        self.assertEqual(entry["stop_hit_date"], dates[9])
        self.assertEqual(entry["target_hit"], 0)
        self.assertIsNone(entry["target_hit_date"])

    def test_all_unfinished_entries_are_evaluated_without_120_limit(self) -> None:
        from app.main import _job_evaluate_ledger

        created_d = utils.jalali_date_int_for(datetime(2026, 12, 16, 8, 0, tzinfo=timezone.utc), "Asia/Tehran")
        for i in range(125):
            db.insert_ledger_entry({
                "id": f"wait-{i}", "source_type": "ANALYSIS", "ins_code": "557", "ticker": "شپنا",
                "role": "BUYER", "action_code": "WAIT", "confluence_score": 40,
                "price_at_rec_rial": 10000, "stop_loss_rial": None, "target_rial": None,
                "created_at": "2026-12-16T08:00:00Z",
            })
        self._seed_bars("557", created_d, [(10000.0, 10100.0, 9900.0)] * 60)

        asyncio.run(_job_evaluate_ledger(None))  # type: ignore[arg-type]

        all_rows = db.list_all_ledger_entries()
        self.assertEqual(len(all_rows), 125)
        evaluated = [r for r in all_rows if r["eval_5d_return_pct"] is not None and r["eval_60d_return_pct"] is not None]
        self.assertEqual(len(evaluated), 125, "every unfinished record must be evaluated (no LIMIT 120)")
        self.assertTrue(all(r["target_hit"] == 0 and r["stop_hit"] == 0 for r in all_rows))

    def test_migration_adds_columns_to_old_ledger_table_idempotently(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_db = os.path.join(tmp, "old.db")
            conn = sqlite3.connect(old_db)
            conn.execute(
                """
                CREATE TABLE recommendation_ledger (
                    id TEXT PRIMARY KEY, source_type TEXT NOT NULL, ins_code TEXT NOT NULL,
                    ticker TEXT NOT NULL, role TEXT NOT NULL, action_code TEXT NOT NULL,
                    confluence_score INTEGER NOT NULL, price_at_rec_rial INTEGER NOT NULL,
                    stop_loss_rial INTEGER, target_rial INTEGER, index_at_rec REAL,
                    eval_5d_return_pct REAL, eval_20d_return_pct REAL, eval_60d_return_pct REAL,
                    benchmark_20d_pct REAL, created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "INSERT INTO recommendation_ledger (id, source_type, ins_code, ticker, role, action_code, confluence_score, price_at_rec_rial, created_at) "
                "VALUES ('old-1', 'ANALYSIS', '1', 'قدیمی', 'BUYER', 'BUY_CANDIDATE', 70, 1000, '2026-12-01T00:00:00Z')"
            )
            conn.commit()
            conn.close()
            db.set_db_path_for_tests(old_db)
            db.init_db()
            db.init_db()  # must be safe to re-run
            with db.db_conn() as c:
                cols = {row["name"] for row in c.execute("PRAGMA table_info(recommendation_ledger)").fetchall()}
                count = c.execute("SELECT COUNT(*) FROM recommendation_ledger").fetchone()[0]
            for col in ("horizon", "engine_version", "target_hit", "stop_hit", "target_hit_date", "stop_hit_date", "evaluated_at"):
                self.assertIn(col, cols)
            self.assertEqual(count, 1)


# ---------------------------------------------------------------------------
# API: per-action honest ledger, experimental label, health storage report
# ---------------------------------------------------------------------------


@unittest.skipUnless(HAS_THIRD_PARTY, "Requires fastapi/httpx/pydantic installed")
class TestPhase3Api(_DbTestBase):
    TOKEN = "phase3-test-token"

    def setUp(self) -> None:
        super().setUp()
        os.environ["API_ACCESS_TOKEN"] = self.TOKEN
        os.environ["API_RATE_LIMIT_PER_MINUTE"] = "50"
        _reset_settings_env()

    def _client(self):
        from fastapi.testclient import TestClient

        from app.main import create_app

        return TestClient(create_app())

    def _insert(self, entry_id: str, action: str, r20, horizon: str = "SHORT", target_hit=None, stop_hit=None, bench=None):
        db.insert_ledger_entry({
            "id": entry_id, "source_type": "ANALYSIS", "ins_code": "700", "ticker": "فولاد",
            "role": "BUYER", "action_code": action, "confluence_score": 70,
            "price_at_rec_rial": 1000, "stop_loss_rial": 900, "target_rial": 1200,
            "horizon": horizon, "engine_version": "2.3.0", "created_at": "2026-12-16T08:00:00Z",
        })
        with db.db_conn() as conn:
            conn.execute(
                "UPDATE recommendation_ledger SET eval_5d_return_pct = ?, eval_20d_return_pct = ?, benchmark_20d_pct = ?, target_hit = ?, stop_hit = ? WHERE id = ?",
                (r20, r20, bench, target_hit, stop_hit, entry_id),
            )

    def test_ledger_separates_buy_candidate_from_wait_and_reports_by_action(self) -> None:
        self._insert("b1", "BUY_CANDIDATE", 10.0, target_hit=1, stop_hit=0)
        self._insert("b2", "BUY_CANDIDATE", -2.0, horizon="MEDIUM", target_hit=0, stop_hit=1)
        self._insert("w1", "WAIT", 99.0)
        self._insert("w2", "WAIT", 99.0)
        self._insert("n1", "NO_DATA", 0.0)
        headers = {"Authorization": f"Bearer {self.TOKEN}"}

        with self._client() as client:
            self.assertEqual(client.get("/api/v1/ledger/performance").status_code, 401)
            body = client.get("/api/v1/ledger/performance", headers=headers).json()

        # Top-level stats cover BUY_CANDIDATE only: wins 1 of 2 -> 50.0%, avg +4.0%
        self.assertEqual(body["total_recommendations"], 2)
        self.assertEqual(body["evaluated_count"], 2)
        self.assertEqual(body["win_rate_pct"], 50.0)
        self.assertEqual(body["avg_20d_return_pct"], 4.0)
        self.assertEqual(body["all_records_count"], 5)
        self.assertTrue(body["experimental_label"])
        by_action = {item["action_code"]: item for item in body["by_action"]}
        self.assertEqual(set(by_action.keys()), {"BUY_CANDIDATE", "WAIT", "NO_DATA"})
        self.assertEqual(by_action["BUY_CANDIDATE"]["total"], 2)
        self.assertEqual(by_action["BUY_CANDIDATE"]["win_rate_pct"], 50.0)
        self.assertEqual(by_action["BUY_CANDIDATE"]["target_hit_pct"], 50.0)
        self.assertEqual(by_action["BUY_CANDIDATE"]["stop_hit_pct"], 50.0)
        # WAIT must not pollute the BUY win rate but is still reported honestly
        self.assertEqual(by_action["WAIT"]["total"], 2)
        self.assertEqual(by_action["WAIT"]["win_rate_pct"], 100.0)
        self.assertEqual(by_action["NO_DATA"]["total"], 1)
        rec = body["records"][0]
        for key in ("horizon", "engine_version", "target_hit", "stop_hit", "target_hit_date", "stop_hit_date", "evaluated_at"):
            self.assertIn(key, rec)

    def test_ledger_alpha_is_negative_benchmark_when_real_return_is_zero(self) -> None:
        # A genuine 0.0% 20-day return with a +5.0% index must report alpha = -5.0,
        # not 0.0 (the old truthiness bug treated 0.0 as "no data").
        self._insert("b1", "BUY_CANDIDATE", 0.0, bench=5.0)
        headers = {"Authorization": f"Bearer {self.TOKEN}"}
        with self._client() as client:
            body = client.get("/api/v1/ledger/performance", headers=headers).json()
        self.assertEqual(body["avg_20d_return_pct"], 0.0)
        self.assertEqual(body["tedpix_20d_benchmark_pct"], 5.0)
        self.assertEqual(body["alpha_vs_index_pct"], -5.0)

    def test_add_lot_rejects_unsafe_ins_code(self) -> None:
        headers = {"Authorization": f"Bearer {self.TOKEN}"}
        base = {
            "ticker": "فولاد", "company_name": "فولاد مبارکه",
            "quantity": 10, "buy_price_rial": 1000,
        }
        with self._client() as client:
            for bad in ("../../etc/passwd", "123?x=1", " ", "a/b"):
                res = client.post("/api/v1/portfolio/lots", json={**base, "ins_code": bad}, headers=headers)
                self.assertEqual(res.status_code, 422, msg=f"ins_code={bad!r} -> {res.status_code}")

    def test_experimental_label_flag_can_only_be_changed_by_env(self) -> None:
        os.environ["LEDGER_EXPERIMENTAL_LABEL"] = "false"
        _reset_settings_env()
        try:
            headers = {"Authorization": f"Bearer {self.TOKEN}"}
            with self._client() as client:
                body = client.get("/api/v1/ledger/performance", headers=headers).json()
            self.assertFalse(body["experimental_label"])
        finally:
            os.environ.pop("LEDGER_EXPERIMENTAL_LABEL", None)
            _reset_settings_env()

    def test_http_client_loggers_are_silenced_to_avoid_url_key_leaks(self) -> None:
        from app import main as app_main  # noqa: F401  (importing configures logging)

        self.assertGreaterEqual(logging.getLogger("httpx").level, logging.WARNING)
        self.assertGreaterEqual(logging.getLogger("httpcore").level, logging.WARNING)

    def test_health_reports_disk_and_storage_budget(self) -> None:
        db.insert_ledger_entry({
            "id": "h1", "source_type": "ANALYSIS", "ins_code": "701", "ticker": "فولاد",
            "role": "BUYER", "action_code": "BUY_CANDIDATE", "confluence_score": 70,
            "price_at_rec_rial": 1000, "created_at": "2026-12-16T08:00:00Z",
        })
        db.upsert_market_history_rows("701", [{"date_int": 14050925, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0}])
        headers = {"Authorization": f"Bearer {self.TOKEN}"}
        with self._client() as client:
            public_resp = client.get("/api/v1/system/health")  # anonymous liveness probe
            auth_resp = client.get("/api/v1/system/health", headers=headers)
            bad_resp = client.get("/api/v1/system/health", headers={"Authorization": "Bearer wrong-token"})
        self.assertEqual(public_resp.status_code, 200)
        public = public_resp.json()
        self.assertEqual(public["status"], "ok")
        self.assertFalse(public["detail_visible"])
        self.assertEqual(public["storage"], {})
        self.assertEqual(public["providers"], [])
        self.assertEqual(public["stop_loss"]["uncovered_lot_ids"], [])
        self.assertEqual(bad_resp.status_code, 401)

        self.assertEqual(auth_resp.status_code, 200)
        auth = auth_resp.json()
        self.assertTrue(auth["detail_visible"])
        self.assertEqual(auth["version"], "2.3.0")
        storage = auth["storage"]
        for key in ("disk_free_gb", "disk_total_gb", "disk_used_pct", "db_size_mb", "local_backup_count",
                    "backups_size_mb", "market_history_rows", "symbols_with_history", "ledger_rows", "news_clusters"):
            self.assertIn(key, storage)
        self.assertEqual(storage["market_history_rows"], 1)
        self.assertEqual(storage["symbols_with_history"], 1)
        self.assertEqual(storage["ledger_rows"], 1)
        self.assertGreaterEqual(storage["db_size_mb"], 0.0)
        self.assertEqual(len(auth["providers"]), 6)

    def test_health_reports_stable_process_started_at(self) -> None:
        from datetime import datetime, timezone

        with self._client() as client:
            first = client.get("/api/v1/system/health").json()
            second = client.get("/api/v1/system/health").json()
        started = first.get("process_started_at_utc")
        self.assertIsInstance(started, str)
        self.assertTrue(started, "health must expose process_started_at_utc")
        parsed = datetime.fromisoformat(started.replace("Z", "+00:00"))
        self.assertIsNotNone(parsed.tzinfo)
        # Process start time is in the past and close to now (same running process).
        age = (datetime.now(timezone.utc) - parsed).total_seconds()
        self.assertGreaterEqual(age, 0.0)
        self.assertLess(age, 3600.0)
        # Two health calls in the same process return the exact same start time (not 'now').
        self.assertEqual(started, second["process_started_at_utc"])
        self.assertNotEqual(first["checked_at_utc"], "")


# ---------------------------------------------------------------------------
# Disk budget: backup pruning, nightly maintenance, rotating logs
# ---------------------------------------------------------------------------


class TestDiskBudgetPhase3(_DbTestBase):
    def test_prune_local_backups_keeps_newest_three(self) -> None:
        backup_dir = os.path.join(self.tmp_dir.name, "manual_backups")
        os.makedirs(backup_dir, exist_ok=True)
        files = []
        for i in range(5):
            path = os.path.join(backup_dir, f"bourse_backup_2026120{i}_000000.db.gz")
            Path(path).write_bytes(b"gz")
            os.utime(path, (1_700_000_000 + i * 100, 1_700_000_000 + i * 100))
            files.append(path)
        deleted = db.prune_local_backups(max_keep=3, directory=backup_dir)
        self.assertEqual(deleted, 2)
        remaining = sorted(os.path.basename(p) for p in Path(backup_dir).glob("bourse_backup_*.db.gz"))
        self.assertEqual(remaining, [os.path.basename(f) for f in files[2:]])

    def test_storage_report_counts_local_backups_and_size(self) -> None:
        report0 = db.get_storage_report()
        self.assertEqual(report0["local_backup_count"], 0)
        # create two real compressed backups in the resolved backup folder
        path1 = db.create_compressed_backup()
        self.assertTrue(os.path.isfile(path1))
        os.utime(path1, (1_700_000_000, 1_700_000_000))
        import time as _time

        _time.sleep(1.05)  # unique timestamp in backup filename
        path2 = db.create_compressed_backup()
        self.assertNotEqual(path1, path2)
        report = db.get_storage_report()
        self.assertEqual(report["local_backup_count"], 2)
        self.assertGreater(report["backups_size_kb"], 0.0)
        self.assertGreater(report["db_size_kb"], 0.0)

    def test_nightly_maintenance_deletes_gz_after_success_and_keeps_after_failure(self) -> None:
        from app import main as app_main

        class _FakeBale:
            def __init__(self, result):
                self.result = result
                self.is_configured = lambda: True

            async def send_backup_file(self, gz_path, caption):
                return self.result

        fake_app = SimpleNamespace(state=SimpleNamespace(bale=_FakeBale(True)))
        created = []

        def fake_backup():
            path = os.path.join(self.tmp_dir.name, f"bourse_backup_{len(created)}.db.gz")
            Path(path).write_bytes(b"gz")
            created.append(path)
            return path

        with patch.object(app_main, "create_compressed_backup", side_effect=fake_backup):
            asyncio.run(app_main._job_nightly_maintenance(fake_app))
            self.assertFalse(os.path.exists(created[0]), "gz must be deleted after a successful Bale send")

            created.clear()
            fake_app.state.bale.result = False
            asyncio.run(app_main._job_nightly_maintenance(fake_app))
            self.assertTrue(os.path.exists(created[0]), "gz must stay locally when the Bale send fails")

    def test_rotating_file_handler_creates_log_and_rotates_on_size(self) -> None:
        import logging as _logging

        from app import main as app_main
        from app.config import Settings

        log_dir = os.path.join(self.tmp_dir.name, "rotation_logs")
        self.assertFalse(os.path.isdir(log_dir))
        # maxBytes is clamped to at least 100_000 bytes by configure_file_logging;
        # using 0.1 MB keeps the test small (~105 KB per rotation) and fast.
        settings = Settings(log_dir=log_dir, log_max_mb=0.1, log_backup_count=2)
        test_logger = _logging.getLogger("phase3.rotation.test")
        test_logger.setLevel(_logging.INFO)
        test_logger.propagate = False  # avoid writing into the root handlers during the test
        handler = app_main.configure_file_logging(settings, test_logger)
        self.assertIsInstance(handler, _logging.handlers.RotatingFileHandler)
        try:
            self.assertTrue(os.path.isdir(log_dir))
            log_path = Path(log_dir) / "bourse.log"
            self.assertEqual(os.path.dirname(handler.baseFilename), log_dir)
            self.assertEqual(os.path.basename(handler.baseFilename), "bourse.log")
            self.assertGreaterEqual(handler.maxBytes, 100_000)
            self.assertEqual(handler.backupCount, 2)
            # Write ~800 KB in 4 KB records -> log rotates several times; backupCount=2 keeps .1 and .2
            for i in range(200):
                test_logger.info("record-%03d %s", i, "x" * 4000)
            handler.flush()
            self.assertTrue(log_path.is_file())
            self.assertGreater(log_path.stat().st_size, 0)
            rotated_1 = Path(str(log_path) + ".1")
            rotated_2 = Path(str(log_path) + ".2")
            self.assertTrue(rotated_1.is_file(), "first rotation file (.1) must exist")
            self.assertTrue(rotated_2.is_file(), "second rotation file (.2) must exist")
            self.assertFalse(Path(str(log_path) + ".3").exists(), "backupCount=2 must drop older rotations")
            self.assertLessEqual(log_path.stat().st_size, handler.maxBytes)
            self.assertLessEqual(rotated_1.stat().st_size, handler.maxBytes)
            self.assertLessEqual(rotated_2.stat().st_size, handler.maxBytes)
            # Rotated content belongs to this logger and is not truncated/empty
            newest_backup = rotated_1.read_text(encoding="utf-8")
            oldest_backup = rotated_2.read_text(encoding="utf-8")
            self.assertIn("phase3.rotation.test", newest_backup)
            self.assertIn("phase3.rotation.test", oldest_backup)
            self.assertGreater(len(oldest_backup), 50_000)
        finally:
            test_logger.removeHandler(handler)
            handler.close()

    def test_file_logging_falls_back_to_none_when_log_dir_is_not_writable(self) -> None:
        from app import main as app_main
        from app.config import Settings

        # A regular file at LOG_DIR makes mkdir/write fail with OSError -> handler is None, no crash.
        blocked_path = os.path.join(self.tmp_dir.name, "not_a_dir")
        Path(blocked_path).write_text("blocker", encoding="utf-8")
        settings = Settings(log_dir=blocked_path, log_max_mb=1, log_backup_count=3)
        handler = app_main.configure_file_logging(settings)
        self.assertIsNone(handler)
        # Empty LOG_DIR disables file logging deliberately.
        self.assertIsNone(app_main.configure_file_logging(Settings(log_dir="")))


# ---------------------------------------------------------------------------
# Deploy artifacts: zip contents + checksum, fixture builder, smoke test CLI
# ---------------------------------------------------------------------------


class TestDeployArtifactsPhase3(unittest.TestCase):
    def test_make_deploy_zip_contains_required_files_and_no_secrets(self) -> None:
        if not shutil_which("zip") or not shutil_which("bash"):
            self.skipTest("zip/bash not available")
        zip_path = REPO_ROOT / "salvia-deploy.zip"
        sha_path = REPO_ROOT / "salvia-deploy.zip.sha256"
        try:
            proc = subprocess.run(
                ["bash", "make_deploy_zip.sh"], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=120
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr[-800:])
            self.assertTrue(zip_path.is_file())
            self.assertTrue(sha_path.is_file())
            with zipfile.ZipFile(zip_path) as zf:
                names = zf.namelist()
            for required in ("Dockerfile", ".dockerignore", "backend/app/main.py", "backend/requirements.txt",
                             "backend/entrypoint.sh", "backend/scripts/backfill_history.py"):
                self.assertIn(required, names)
            joined = "\n".join(names)
            self.assertNotIn("backend/tests/", joined)
            self.assertNotIn("__pycache__", joined)
            self.assertNotIn("backtest_results/", joined)
            self.assertFalse(any(n.endswith((".db", ".db-wal", ".db-shm", ".env", ".jks")) for n in names))
            recorded = sha_path.read_text(encoding="utf-8").split()[0]
            actual = hashlib.sha256(zip_path.read_bytes()).hexdigest()
            self.assertEqual(recorded, actual)
        finally:
            for p in (zip_path, sha_path):
                if p.exists():
                    p.unlink()

    def test_make_fixture_db_is_deterministic_and_labeled_synthetic(self) -> None:
        import make_fixture_db

        with tempfile.TemporaryDirectory() as tmp:
            p1 = os.path.join(tmp, "a.db")
            p2 = os.path.join(tmp, "b.db")
            info1 = make_fixture_db.build_fixture_db(p1, symbols=3, years=2)
            make_fixture_db.build_fixture_db(p2, symbols=3, years=2)
            self.assertIn("ساختگی", info1["disclaimer"])
            self.assertEqual(info1["rows"], info1["dates"] * 4)
            conn = sqlite3.connect(p1)
            try:
                counts = conn.execute("SELECT COUNT(*) FROM market_history").fetchone()[0]
                index_count = conn.execute("SELECT COUNT(*) FROM market_history WHERE ins_code = ?", (INDEX_INS_CODE,)).fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(counts, info1["rows"])
            self.assertEqual(index_count, info1["dates"])
            conn2 = sqlite3.connect(p2)
            try:
                same = conn2.execute("SELECT close FROM market_history ORDER BY ins_code, d_even LIMIT 5").fetchall()
            finally:
                conn2.close()
            conn1 = sqlite3.connect(p1)
            try:
                first = conn1.execute("SELECT close FROM market_history ORDER BY ins_code, d_even LIMIT 5").fetchall()
            finally:
                conn1.close()
            self.assertEqual(first, same)

    def test_deploy_smoke_test_cli_help(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "deploy_smoke_test.py"), "--help"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        for token in ("--base-url", "--token", "--mode", "persist-mark", "persist-check", "--expected-version"):
            self.assertIn(token, proc.stdout)

    def test_deploy_smoke_test_run_all_uses_post_analysis_and_token_scoped_health(self) -> None:
        import deploy_smoke_test

        seen = []
        started = "2026-12-27T00:00:00Z"
        storage = {
            "db_size_mb": 0.1, "backups_size_mb": 0.0, "local_backup_count": 0,
            "market_history_rows": 1, "symbols_with_history": 1, "ledger_rows": 0,
        }

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep test output quiet
                pass

            def _send(self, code, payload):
                body = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _is_good(self):
                return self.headers.get("Authorization") == "Bearer good-token"

            def do_GET(self):
                seen.append(("GET", self.path))
                auth = self.headers.get("Authorization")
                if self.path.startswith("/api/v1/system/health"):
                    if auth is None:
                        return self._send(200, {
                            "status": "ok", "version": "2.3.0", "detail_visible": False,
                            "process_started_at_utc": started, "checked_at_utc": started,
                            "storage": {}, "providers": [], "stop_loss": {"message_fa": "x"},
                        })
                    if self._is_good():
                        return self._send(200, {
                            "status": "ok", "version": "2.3.0", "detail_visible": True,
                            "process_started_at_utc": started, "checked_at_utc": started,
                            "storage": storage, "stop_loss": {},
                            "providers": [
                                {"provider_id": "tsetmc", "status": "CONNECTED", "last_error": None},
                                {"provider_id": "codal", "status": "CONNECTED", "last_error": None},
                            ],
                        })
                    return self._send(401, {"detail": "Unauthorized"})
                if self.path.startswith("/api/v1/ledger/performance"):
                    if not self._is_good():
                        return self._send(401, {"detail": "Unauthorized"})
                    return self._send(200, {"by_action": [], "all_records_count": 0, "experimental_label": True})
                if self.path.startswith("/api/v1/hot-picks"):
                    return self._send(401, {"detail": "Unauthorized"})
                return self._send(404, {"detail": "Not found"})

            def do_POST(self):
                seen.append(("POST", self.path))
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                if self.path == "/api/v1/analysis/46348559193224090?force=true" and self._is_good():
                    return self._send(200, {"signal": {"action": "WAIT"}})
                return self._send(404, {"detail": "Not found"})

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                rc = deploy_smoke_test.main([
                    "--base-url", f"http://127.0.0.1:{server.server_address[1]}",
                    "--token", "good-token",
                    "--symbol", "46348559193224090",
                    "--expected-version", "2.3.0",
                    "--timeout", "5",
                ])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        printed = out.getvalue()
        self.assertEqual(rc, 0, msg=printed)
        self.assertIn(("POST", "/api/v1/analysis/46348559193224090?force=true"), seen)
        self.assertIn("PASS | public health hides detailed telemetry", printed)
        self.assertIn("PASS | health with wrong token -> 401", printed)
        self.assertIn("PASS | backend version matches release", printed)

    def test_deploy_smoke_test_refuses_plain_http_non_localhost(self) -> None:
        import deploy_smoke_test

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = deploy_smoke_test.main(["--base-url", "http://api.example.ir", "--token", "secret-token"])
        self.assertEqual(rc, 2)
        self.assertIn("must be https://", out.getvalue())


def shutil_which(name: str):
    import shutil

    return shutil.which(name)


if __name__ == "__main__":
    unittest.main()
