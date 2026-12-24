+
+        self._run_job()
+        entry = [e for e in db.list_ledger_entries(limit=5) if e["id"] == "hit-1"][0]
+        self.assertEqual(entry["target_hit"], 1)
+        self.assertEqual(entry["target_hit_date"], created_d + 2)
+        self.assertEqual(entry["stop_hit"], 1)
+        self.assertEqual(entry["stop_hit_date"], created_d + 3)
+        # returns not yet available (only 3 trading days stored) -> stays unfinished
+        self.assertIsNone(entry["eval_5d_return_pct"])
+        self.assertIsNone(entry["evaluated_at"])
+
+        # Idempotency: rerun must not move the hit dates or flip values
+        db.upsert_market_history_rows(
+            "888",
+            [
+                {"date_int": created_d + 4, "open": 9000.0, "high": 9100.0, "low": 8900.0, "close": 9050.0, "volume": 100.0},
+                {"date_int": created_d + 5, "open": 9050.0, "high": 9200.0, "low": 9000.0, "close": 9100.0, "volume": 100.0},
+            ],
+        )
+        self._run_job()
+        entry2 = [e for e in db.list_ledger_entries(limit=5) if e["id"] == "hit-1"][0]
+        self.assertEqual(entry2["target_hit_date"], created_d + 2)
+        self.assertEqual(entry2["stop_hit_date"], created_d + 3)
+        expected_5d = round(utils.net_pnl_pct(10000, 9100, 0.003712, 0.008788), 2)
+        self.assertEqual(entry2["eval_5d_return_pct"], expected_5d)
+
+    def test_no_hit_resolves_to_zero_only_after_full_60_day_window(self) -> None:
+        created_d = utils.jalali_date_int_for(datetime(2026, 10, 1, 10, 0, tzinfo=ZoneInfo("Asia/Tehran")))
+        db.insert_ledger_entry(
+            {
+                "id": "hit-2",
+                "source_type": "ANALYSIS",
+                "ins_code": "889",
+                "ticker": "فملی",
+                "role": "BUYER",
+                "action_code": "BUY_CANDIDATE",
+                "confluence_score": 60,
+                "price_at_rec_rial": 1000,
+                "stop_loss_rial": 900,
+                "target_rial": 1500,
+                "created_at": "2026-10-01T06:30:00Z",
+            }
+        )
+        # 59 calm days: nothing crosses 900 (low) or 1500 (high)
+        rows = [
+            {"date_int": created_d + 1 + i, "open": 1000.0, "high": 1400.0, "low": 950.0, "close": 1100.0, "volume": 10.0}
+            for i in range(59)
+        ]
+        db.upsert_market_history_rows("889", rows)
+        self._run_job()
+        entry = [e for e in db.list_ledger_entries(limit=5) if e["id"] == "hit-2"][0]
+        # window not complete -> hits stay unresolved (NULL)
+        self.assertIsNone(entry["target_hit"])
+        self.assertIsNone(entry["stop_hit"])
+
+        # complete the window to 60 days -> definitive miss = 0
+        db.upsert_market_history_rows(
+            "889",
+            [{"date_int": created_d + 60, "open": 1100.0, "high": 1350.0, "low": 960.0, "close": 1150.0, "volume": 10.0}],
+        )
+        self._run_job()
+        entry2 = [e for e in db.list_ledger_entries(limit=5) if e["id"] == "hit-2"][0]
+        self.assertEqual(entry2["target_hit"], 0)
+        self.assertEqual(entry2["stop_hit"], 0)
+        self.assertIsNone(entry2["target_hit_date"])
+        # fully evaluated now (5/20/60 + benchmark come from index rows below)
+        # benchmark still missing -> evaluated_at not stamped
+        self.assertIsNone(entry2["evaluated_at"])
+
+    def test_evaluated_at_stamped_once_when_all_four_returns_known(self) -> None:
+        created_d = utils.jalali_date_int_for(datetime(2026, 8, 1, 10, 0, tzinfo=ZoneInfo("Asia/Tehran")))
+        db.insert_ledger_entry(
+            {
+                "id": "hit-3",
+                "source_type": "ANALYSIS",
+                "ins_code": "890",
+                "ticker": "خودرو",
+                "role": "BUYER",
+                "action_code": "BUY_CANDIDATE",
+                "confluence_score": 60,
+                "price_at_rec_rial": 2000,
+                "created_at": "2026-08-01T06:30:00Z",
+            }
+        )
+        # 60 days of price rows (no stop/target -> no hit checks)
+        db.upsert_market_history_rows(
+            "890",
+            [
+                {"date_int": created_d + 1 + i, "open": 2000.0, "high": 2100.0, "low": 1950.0, "close": 2000.0 + i, "volume": 10.0}
+                for i in range(60)
+            ],
+        )
+        # index base + 20 index days
+        db.upsert_market_history_rows(
+            INDEX_INS_CODE,
+            [{"date_int": created_d, "open": 20000.0, "high": 20000.0, "low": 20000.0, "close": 20000.0, "volume": 1.0}]
+            + [
+                {"date_int": created_d + 1 + i, "open": 20000.0, "high": 20000.0, "low": 20000.0, "close": 21000.0 if i == 19 else 20500.0, "volume": 1.0}
+                for i in range(20)
+            ],
+        )
+        self._run_job()
+        entry = [e for e in db.list_ledger_entries(limit=5) if e["id"] == "hit-3"][0]
+        self.assertEqual(entry["benchmark_20d_pct"], 5.0)
+        self.assertEqual(entry["eval_60d_return_pct"], round(utils.net_pnl_pct(2000, 2059, 0.003712, 0.008788), 2))
+        self.assertIsNotNone(entry["evaluated_at"])
+
+        first_stamp = entry["evaluated_at"]
+        self._run_job()  # rerun: evaluated_at must not change (stamped exactly once)
+        entry2 = [e for e in db.list_ledger_entries(limit=5) if e["id"] == "hit-3"][0]
+        self.assertEqual(entry2["evaluated_at"], first_stamp)
+
+
+class TestLedgerPerformancePerAction(_TempDbMixin, unittest.TestCase):
+    """3.2: /ledger/performance splits statistics per action_code."""
+
+    TOKEN = "test-token-abc"
+
+    def setUp(self) -> None:
+        _reset_settings_env()
+        os.environ["API_ACCESS_TOKEN"] = self.TOKEN
+        self._init_temp_db()
+
+    def tearDown(self) -> None:
+        os.environ.pop("API_ACCESS_TOKEN", None)
+        _reset_settings_env()
+        self._cleanup_temp_db()
+
+    def _client(self):
+        from fastapi.testclient import TestClient
+
+        from app.main import create_app
+
+        app = create_app()
+        return TestClient(app), app
+
+    def test_wait_records_never_counted_into_buy_win_rate(self) -> None:
+        client, _ = self._client()
+        headers = {"Authorization": f"Bearer {self.TOKEN}"}
+        with client:
+            # 2 BUY_CANDIDATE rows (+10.0, -2.0) and 2 WAIT rows (+99.0, +99.0)
+            for idx, (action, r20) in enumerate(
+                [("BUY_CANDIDATE", 10.0), ("BUY_CANDIDATE", -2.0), ("WAIT", 99.0), ("WAIT", 99.0)]
+            ):
+                db.insert_ledger_entry(
+                    {
+                        "id": f"pa-{idx}",
+                        "source_type": "ANALYSIS",
+                        "ins_code": "9",
+                        "ticker": "فولاد",
+                        "role": "BUYER",
+                        "action_code": action,
+                        "confluence_score": 50,
+                        "price_at_rec_rial": 1000,
+                        "created_at": f"2026-12-1{idx}T10:00:00Z",
+                    }
+                )
+                with db.db_conn() as conn:
+                    conn.execute(
+                        "UPDATE recommendation_ledger SET eval_20d_return_pct = ?, eval_5d_return_pct = ? WHERE id = ?",
+                        (r20, r20, f"pa-{idx}"),
+                    )
+
+            perf = client.get("/api/v1/ledger/performance", headers=headers).json()
+
+            # top-level = BUY_CANDIDATE only
+            self.assertEqual(perf["win_rate_pct"], 50.0)
+            self.assertEqual(perf["avg_20d_return_pct"], 4.0)
+            self.assertEqual(perf["evaluated_count"], 4)  # all rows, honest count
+
+            per_action = {p["action_code"]: p for p in perf["per_action"]}
+            self.assertEqual(len(per_action), 2)
+            self.assertEqual(per_action["BUY_CANDIDATE"]["total_count"], 2)
+            self.assertEqual(per_action["BUY_CANDIDATE"]["win_rate_pct"], 50.0)
+            self.assertEqual(per_action["WAIT"]["total_count"], 2)
+            self.assertEqual(per_action["WAIT"]["win_rate_pct"], 100.0)  # reported, never hidden
+
+            # experimental label is on by default and reports live evidence
+            self.assertTrue(perf["experimental"]["label_active"])
+            self.assertEqual(perf["experimental"]["live_buy_candidates_evaluated"], 2)
+
+    def test_hit_counts_reported_per_action(self) -> None:
+        client, _ = self._client()
+        headers = {"Authorization": f"Bearer {self.TOKEN}"}
+        with client:
+            for idx, (th, sh) in enumerate([(1, 0), (0, 1), (1, 1)]):
+                db.insert_ledger_entry(
+                    {
+                        "id": f"hits-{idx}",
+                        "source_type": "ANALYSIS",
+                        "ins_code": "10",
+                        "ticker": "فملی",
+                        "role": "BUYER",
+                        "action_code": "BUY_CANDIDATE",
+                        "confluence_score": 50,
+                        "price_at_rec_rial": 1000,
+                        "stop_loss_rial": 900,
+                        "target_rial": 1200,
+                        "created_at": f"2026-11-0{idx + 1}T10:00:00Z",
+                    }
+                )
+                with db.db_conn() as conn:
+                    conn.execute(
+                        "UPDATE recommendation_ledger SET target_hit = ?, stop_hit = ? WHERE id = ?",
+                        (th, sh, f"hits-{idx}"),
+                    )
+            perf = client.get("/api/v1/ledger/performance", headers=headers).json()
+            buy = {p["action_code"]: p for p in perf["per_action"]}["BUY_CANDIDATE"]
+            self.assertEqual(buy["target_hit_count"], 2)
+            self.assertEqual(buy["stop_hit_count"], 2)
+
+
+if __name__ == "__main__":
+    unittest.main()
--
2.47.3

