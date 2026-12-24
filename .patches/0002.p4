+            "expectancy_p10": _pool_mean("expectancy_p10"),
+            "expectancy_p50": _pool_mean("expectancy_p50"),
+            "expectancy_p90": _pool_mean("expectancy_p90"),
+            "pooling_note": "percentiles = mean of per-window values",
+        }
+    else:
+        pooled_baseline = {"n_samples": 0}
+
+    payload["aggregate_test_metrics"] = aggregate_metrics
+    payload["per_horizon"] = per_horizon
+    payload["aggregate_blockers"] = aggregate_blockers
+    payload["baseline"] = pooled_baseline
+    payload["experimental_criteria"] = evaluate_experimental_criteria(aggregate_metrics, pooled_baseline)
+
+    # ---- write outputs ----
+    out_dir = Path(args.out)
+    out_dir.mkdir(parents=True, exist_ok=True)
+    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
+    json_path = out_dir / f"backtest_{stamp}.json"
+    md_path = out_dir / f"backtest_{stamp}.md"
+    with open(json_path, "w", encoding="utf-8") as fh:
+        json.dump(payload, fh, ensure_ascii=False, indent=2)
+    with open(md_path, "w", encoding="utf-8") as fh:
+        fh.write(md_report(payload))
+
+    m = aggregate_metrics
+    print(f"backtest complete: {len(windows)} test windows, {m['executed']} executed trades")
+    print(f"hit rate {m['hit_rate_pct']}% | expectancy {m['expectancy_pct']}% | PF {m['profit_factor']}")
+    print(f"JSON: {json_path}")
+    print(f"Markdown: {md_path}")
+    return 0
+
+
+if __name__ == "__main__":
+    raise SystemExit(main())
diff --git a/backend/scripts/make_fixture_db.py b/backend/scripts/make_fixture_db.py
new file mode 100644
index 0000000..ae68d19
--- /dev/null
+++ b/backend/scripts/make_fixture_db.py
@@ -0,0 +1,140 @@
+#!/usr/bin/env python3
+"""Build a small SYNTHETIC bourse.db fixture for backtest pipeline testing.
+
+The data is clearly synthetic (deterministic pseudo-random walks with trends);
+it exists only to exercise the walk-forward pipeline end-to-end — never to be
+presented as market results. Dates are Jalali-style d_even ints 14000101..14060101
+(~6 years: enough for 3 walk-forward windows of 3y train / 1y test).
+"""
+from __future__ import annotations
+
+import os
+import random
+import sqlite3
+import sys
+from pathlib import Path
+
+sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
+
+DB_PATH = sys.argv[1] if len(sys.argv) > 1 else "/tmp/fixture_bourse.db"
+INDEX_CODE = "32097828799138957"
+
+SCHEMA = """
+CREATE TABLE IF NOT EXISTS market_history (
+    ins_code TEXT NOT NULL,
+    d_even INTEGER NOT NULL,
+    open REAL, high REAL, low REAL, close REAL, volume REAL,
+    adjusted INTEGER NOT NULL DEFAULT 0,
+    PRIMARY KEY (ins_code, d_even)
+);
+CREATE TABLE IF NOT EXISTS instruments_cache (
+    ins_code TEXT PRIMARY KEY,
+    isin TEXT,
+    ticker TEXT NOT NULL,
+    ticker_norm TEXT NOT NULL,
+    company_name TEXT NOT NULL,
+    market_type TEXT NOT NULL,
+    sector_name TEXT,
+    sector_pe REAL,
+    base_volume INTEGER,
+    updated_at TEXT NOT NULL
+);
+"""
+
+SYMBOLS = [
+    ("1001", "SYNPULL", "رالی و پول‌بک (ستاپ واقعی)", "pullback"),
+    ("1002", "SYNSWING", "نوسان با پیوت", "swing"),
+    ("1003", "SYNDOWN", "روند نزولی", "down"),
+    ("1004", "SYNFLAT", "خفت قیمت", "flat"),
+    ("1005", "SYNVOL", "پرنوسان", "volatile"),
+    ("1006", "SYNLIQ", "نقدشوندگی پایین", "illiquid"),
+]
+
+
+def jalali_dates(start: int, end: int):
+    """Yield valid YYYYMMDD ints from start to end (skip month-day overflow)."""
+    y, m, d = start // 10000, (start // 100) % 100, start % 100
+    cur = start
+    while cur <= end:
+        yield cur
+        d += 1
+        if d > 30:
+            d = 1
+            m += 1
+        if m > 12:
+            m = 1
+            y += 1
+        cur = y * 10000 + m * 100 + d
+
+
+def make_series(kind: str, n: int, rng: random.Random):
+    """Deterministic daily close series by archetype."""
+    closes = []
+    price = 10_000.0
+    for i in range(n):
+        if kind == "pullback":
+            # 10-day rally (+0.6%), 3-day pullback (-0.8%), 4-day flat base:
+            # while price bases just above the fresh pivot low (stop stays close)
+            # the prior peak is ~2.5% above and EMA20 still supports — the
+            # geometry the real engine filters actually accept.
+            phase = i % 17
+            drift = 0.006 if phase < 10 else (-0.008 if phase < 13 else 0.0002)
+            price *= 1.0 + drift + (rng.random() - 0.5) * 0.0003
+        elif kind == "swing":
+            phase = (i // 40) % 2
+            price *= 1.0 + (0.0028 if phase else -0.0024) + rng.random() * 0.002
+        elif kind == "down":
+            price *= 1.0 - 0.0012 + rng.random() * 0.0026 - 0.0013
+        elif kind == "flat":
+            price *= 1.0 + (rng.random() - 0.5) * 0.003
+        elif kind == "volatile":
+            price *= 1.0 + (rng.random() - 0.5) * 0.06
+        elif kind == "illiquid":
+            price *= 1.0 + (rng.random() - 0.5) * 0.004
+        price = max(price, 500.0)
+        closes.append(round(price, 2))
+    return closes
+
+
+def main() -> int:
+    if os.path.exists(DB_PATH):
+        os.remove(DB_PATH)
+    conn = sqlite3.connect(DB_PATH)
+    conn.executescript(SCHEMA)
+    rng = random.Random(42)
+    dates = list(jalali_dates(14000101, 14060101))
+
+    # index: gentle uptrend, mostly above its EMA50
+    idx_price = 100_000.0
+    idx_rows = []
+    for d in dates:
+        idx_price *= 1.0 + 0.0006 + (rng.random() - 0.5) * 0.004
+        idx_price = max(idx_price, 50_000.0)
+        c = round(idx_price, 2)
+        idx_rows.append((INDEX_CODE, d, c, c * 1.001, c * 0.999, c, 1.0))
+    conn.executemany("INSERT INTO market_history VALUES (?,?,?,?,?,?,?,0)", idx_rows)
+
+    for code, ticker, name, kind in SYMBOLS:
+        closes = make_series(kind, len(dates), rng)
+        rows = []
+        for i, d in enumerate(dates):
+            c = closes[i]
+            wick = 0.0015 if kind == "pullback" else 0.012
+            hi = round(c * (1.0 + rng.random() * wick), 2)
+            lo = round(c * (1.0 - rng.random() * wick), 2)
+            op = round(c * (1.0 + (rng.random() - 0.5) * 0.008), 2)
+            vol = rng.uniform(3e5, 2e6) if kind == "illiquid" else rng.uniform(3e6, 5e6)
+            rows.append((code, d, op, max(hi, op, c), min(lo, op, c), c, vol))
+        conn.executemany("INSERT INTO market_history VALUES (?,?,?,?,?,?,?,0)", rows)
+        conn.execute(
+            "INSERT INTO instruments_cache VALUES (?,?,?,?,?,?,?,?,?,?)",
+            (code, "", ticker, ticker.lower(), name, "BOURSE", "سنتز", None, None, "2026-01-01T00:00:00Z"),
+        )
+    conn.commit()
+    conn.close()
+    print(f"fixture written: {DB_PATH} ({len(dates)} days x {len(SYMBOLS)} symbols + index)")
+    return 0
+
+
+if __name__ == "__main__":
+    raise SystemExit(main())
diff --git a/backend/tests/test_phase3.py b/backend/tests/test_phase3.py
index 5003fe7..52b04c9 100644
--- a/backend/tests/test_phase3.py
+++ b/backend/tests/test_phase3.py
@@ -408,5 +408,228 @@ class TestLedgerPerformancePerAction(_TempDbMixin, unittest.TestCase):
+            self.assertEqual(buy["stop_hit_count"], 2)
+
+
+# =====================================================================
+# 3.1 — Backtest engine: realistic fills, conservative rules, baseline
+# =====================================================================
+def _load_backtest_module():
+    import importlib.util
+
+    spec = importlib.util.spec_from_file_location(
+        "backtest_script", str(BACKEND_DIR / "scripts" / "backtest.py")
+    )
+    module = importlib.util.module_from_spec(spec)
+    sys.modules["backtest_script"] = module
+    spec.loader.exec_module(module)
+    return module
+
+
+def _bar_series(closes, wick=0.004, start_d=14000101, volume=3_000_000.0):
+    bt = _load_backtest_module()
+    bars = []
+    for i, c in enumerate(closes):
+        bars.append(
+            bt.CandleBar(
+                date_int=start_d + i,
+                open=round(c, 2),
+                high=round(c * (1 + wick), 2),
+                low=round(c * (1 - wick), 2),
+                close=round(c, 2),
+                volume=volume,
+            )
+        )
+    return bt, bars
+
+
+class TestSimulateTrade(unittest.TestCase):
+    """Hand-computed fill arithmetic on tiny series."""
+
+    def test_target_hit_hand_computed_net_return(self) -> None:
+        bt, bars = _bar_series([1000.0, 1005.0])  # signal day 0, entry day 1
+        # widen day 1 so its high crosses the target
+        b1 = bars[1]
+        bars[1] = bt.CandleBar(b1.date_int, 1005.0, 1040.0, 990.0, 1030.0, b1.volume)
+        trade = bt.simulate_trade(bt.build_symbol_cache(bars), 0, "SHORT", stop=950.0, target=1030.0, slippage=0.005)
+        self.assertEqual(trade.outcome, "target")
+        self.assertEqual(trade.entry_d, b1.date_int)
+        # hand-computed: entry = 1005*(1.005); exit sells at 1030*(1-0.005)
+        entry = 1005.0 * 1.005
+        cost = entry * 1.003712
+        proceeds = 1030.0 * 0.995 * 0.991212
+        expected = round((proceeds - cost) / cost * 100.0, 3)
+        self.assertEqual(trade.net_return_pct, expected)
+
+    def test_same_candle_stop_and_target_conservative_stop_wins(self) -> None:
+        bt, bars = _bar_series([1000.0, 1000.0])
+        b1 = bars[1]
+        # one candle touching both 950 (low) and 1030 (high)
+        bars[1] = bt.CandleBar(b1.date_int, 1000.0, 1035.0, 940.0, 1000.0, b1.volume)
+        trade = bt.simulate_trade(bt.build_symbol_cache(bars), 0, "SHORT", stop=950.0, target=1030.0, slippage=0.005)
+        self.assertEqual(trade.outcome, "stop")
+
+    def test_limit_up_entry_day_booked_not_executed(self) -> None:
+        bt, bars = _bar_series([1000.0, 1000.0])
+        b1 = bars[1]
+        # open == high == ceiling: queued buy order never fills
+        bars[1] = bt.CandleBar(b1.date_int, 1060.0, 1060.0, 1050.0, 1055.0, b1.volume)
+        trade = bt.simulate_trade(bt.build_symbol_cache(bars), 0, "SHORT", stop=950.0, target=1030.0, slippage=0.005)
+        self.assertEqual(trade.outcome, "not_executed")
+        self.assertEqual(trade.blocker, "not_executed_limit_up")
+        self.assertIsNone(trade.net_return_pct)
+
+    def test_horizon_exit_uses_close_of_last_horizon_day(self) -> None:
+        bt, bars = _bar_series([1000.0 + i for i in range(12)])
+        # never touches 950 (stop) nor 1030 (target) — 10-day SHORT horizon
+        trade = bt.simulate_trade(bt.build_symbol_cache(bars), 0, "SHORT", stop=950.0, target=1030.0, slippage=0.005)
+        self.assertEqual(trade.outcome, "horizon")
+        # entry day index 1 + 10 - 1 = index 10 -> close 1010
+        self.assertEqual(trade.exit_d, bars[10].date_int)
+        self.assertEqual(trade.exit_price, 1010.0)
+
+
+class TestCacheMatchesEngine(unittest.TestCase):
+    """The precomputed cache must equal the production window computations."""
+
+    def test_prefix_cache_equals_analyze_technicals_windows(self) -> None:
+        bt, bars = _bar_series([1000.0 * (1.0 + ((i * 37) % 11 - 5) / 1000.0) for i in range(200)])
+        cache = bt.build_symbol_cache(bars)
+        tech = bt.technical
+        for t in (130, 150, 199):
+            window = bars[: t + 1]
+            report = tech.analyze_technicals(window)
+            # the engine report rounds indicators for display (round(..., 1));
+            # the cache holds the unrounded series — compare at engine precision
+            self.assertEqual(round(cache.ema20[t], 1), report.ema_20)
+            self.assertEqual(round(cache.ema50[t], 1), report.ema_50)
+            self.assertEqual(round(cache.atr14[t], 1), report.atr_14)
+            view = bt.PivotView(cache)
+            view.sync(t)
+            window_highs, window_lows = tech.find_swing_pivots(window, left=2, right=2)
+            # the engine's nearest_swing_* round to int — same values, int path
+            self.assertEqual(
+                int(round(view.nearest_high_above(bars[t].close))) if view.nearest_high_above(bars[t].close) else None,
+                tech.nearest_swing_high_above(window_highs, bars[t].close),
+            )
+            self.assertEqual(
+                int(round(view.nearest_low_below(bars[t].close))) if view.nearest_low_below(bars[t].close) else None,
+                tech.nearest_swing_low_below(window_lows, bars[t].close),
+            )
+            # full mirror: replay's stop/target equal the engine formula on this day
+            stop, target, blockers = bt.replay_symbol_day(
+                cache,
+                bt.PivotView(cache),
+                t,
+                "SHORT",
+                {"max_stop_dist_pct": 99.0, "min_rr_after_fees": 0.0},
+            )
+            if target is not None and stop is not None:
+                expected_stop = int(round(tech.nearest_swing_low_below(window_lows, bars[t].close) - 0.5 * tech.compute_atr(window, 14)))
+                self.assertEqual(stop, expected_stop)
+                self.assertEqual(target, tech.nearest_swing_high_above(window_highs, bars[t].close))
+
+
+class TestBaselineAndCriteria(unittest.TestCase):
+    def test_baseline_percentiles(self) -> None:
+        bt = _load_backtest_module()
+        samples = [{"expectancy_pct": v} for v in range(-50, 50)]  # 100 sorted values -50..49
+        stats = bt.baseline_stats(samples)
+        self.assertEqual(stats["n_samples"], 100)
+        self.assertEqual(stats["expectancy_mean"], -0.5)  # (-50 + 49) / 2
+        self.assertEqual(stats["expectancy_p10"], -40.1)  # k=9.9: -41 + 0.9*(1)
+        self.assertEqual(stats["expectancy_p50"], -0.5)  # k=49.5: -1 + 0.5*(1)
+        self.assertEqual(stats["expectancy_p90"], 39.1)  # k=89.1: 39 + 0.1*(1)
+
+    def test_criteria_all_fail_on_empty_metrics(self) -> None:
+        bt = _load_backtest_module()
+        metrics = bt.trade_metrics([])
+        result = bt.evaluate_experimental_criteria(metrics, {"n_samples": 0})
+        self.assertFalse(result["all_pass_on_test"])
+        self.assertFalse(result["criteria"]["min_100_trades"]["pass"])
+        self.assertFalse(result["criteria"]["expectancy_positive_net"]["pass"])
+
+    def test_criteria_all_pass(self) -> None:
+        bt = _load_backtest_module()
+        metrics = {
+            "executed": 150,
+            "expectancy_pct": 0.8,
+            "profit_factor": 1.7,
+        }
+        result = bt.evaluate_experimental_criteria(metrics, {"n_samples": 120, "expectancy_p90": 0.3})
+        self.assertTrue(result["all_pass_on_test"])
+
+
+class TestBacktestEndToEnd(unittest.TestCase):
+    """Full main() run on a small synthetic database (clearly labeled fixture)."""
+
+    def test_main_produces_json_and_markdown_reports(self) -> None:
+        import sqlite3
+
+        bt = _load_backtest_module()
+        with tempfile.TemporaryDirectory() as tmp:
+            db_path = os.path.join(tmp, "synthetic.db")
+            conn = sqlite3.connect(db_path)
+            conn.executescript(
+                """
