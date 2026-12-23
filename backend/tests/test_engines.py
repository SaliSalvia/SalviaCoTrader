"""Pure-Python unit tests for Persian normalization, TSE fee math, SQLite WAL DB,
technical analysis (RSI/divergence/ATR/S&R), Codal fundamental scoring,
and (when pydantic/httpx/cachetools are available) rumor verification & decision guardrails.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

# Ensure `backend` is importable from repo root
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import db, utils  # noqa: E402

HAS_THIRD_PARTY = all(
    importlib.util.find_spec(pkg) is not None
    for pkg in ("pydantic", "httpx", "cachetools")
)


@dataclass
class _MockBar:
    date_int: int
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class _MockDisclosure:
    title: str
    url: str
    category: str
    sentiment: str
    published_at: str = "1405/09/25"


class TestUtilsAndFinancialMath(unittest.TestCase):
    def test_persian_arabic_normalization(self) -> None:
        raw = "شركت فولاد مباركه\u200c ي اصفهان ۱۲۳٤"
        norm = utils.normalize_persian(raw)
        self.assertIn("شرکت", norm)
        self.assertIn("مبارکه", norm)
        self.assertIn("1234", norm)
        self.assertNotIn("\u200c", norm)

    def test_ticker_key_compact(self) -> None:
        self.assertEqual(utils.normalize_ticker_key("كشتي‌رانی"), utils.normalize_ticker_key("کشتیرانی"))

    def test_jaccard_similarity(self) -> None:
        a = utils.tokenize_fa("افزایش سرمایه ۵۰ درصدی فولاد مبارکه از سود انباشته")
        b = utils.tokenize_fa("شایعه افزایش سرمایه ۵۰ درصدی فولاد مبارکه")
        self.assertGreater(utils.jaccard_similarity(a, b), 0.45)

    def test_tse_round_trip_fee_math(self) -> None:
        buy_price = 10_000
        self.assertEqual(utils.break_even_price_rial(buy_price), 10_125)
        self.assertEqual(utils.estimated_buy_fee_rial(1_000, buy_price), 37_120)
        # Selling at exact buy price must produce a net loss equal to ~1.25% fees
        pnl = utils.net_pnl_rial(1_000, buy_price, buy_price)
        self.assertEqual(pnl, -125_000)
        self.assertAlmostEqual(utils.net_expected_profit_pct(10_000, 10_500), 3.75, places=2)


class TestSqliteWalDatabase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_bourse.db")
        db.set_db_path_for_tests(self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_portfolio_lot_crud_and_soft_delete(self) -> None:
        lot = db.insert_portfolio_lot(
            ins_code="46348559193224090",
            ticker="فولاد",
            company_name="فولاد مبارکه اصفهان",
            quantity=1000,
            buy_price_rial=4200,
            fee_paid_rial=15590,
            notes="پله اول",
        )
        self.assertEqual(lot["ticker"], "فولاد")
        active = db.list_active_lots()
        self.assertEqual(len(active), 1)
        self.assertTrue(db.soft_delete_lot(lot["id"]))
        self.assertEqual(db.list_active_lots(), [])

    def test_instrument_search_with_arabic_variants(self) -> None:
        db.upsert_instruments(
            [
                {
                    "ins_code": "111",
                    "ticker": "فملی",
                    "company_name": "ملی صنایع مس ایران",
                    "market_type": "BOURSE",
                    "sector_name": "فلزات اساسی",
                }
            ]
        )
        # Search using Arabic ي instead of Persian ی
        hits = db.search_instruments_db("فملي")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["ins_code"], "111")

    def test_analysis_cache_and_backup(self) -> None:
        db.set_cached_analysis("k1", {"ok": True}, "CAUTIOUS_SIDEWAYS", ttl_seconds=60)
        self.assertEqual(db.get_cached_analysis("k1"), {"ok": True})
        gz_path = db.create_compressed_backup()
        try:
            self.assertTrue(os.path.exists(gz_path))
            self.assertGreater(os.path.getsize(gz_path), 50)
        finally:
            if os.path.exists(gz_path):
                os.remove(gz_path)


class TestTechnicalAndFundamentalEngines(unittest.TestCase):
    @unittest.skipUnless(HAS_THIRD_PARTY, "Requires httpx/cachetools/pydantic installed")
    def test_technical_uptrend_and_atr_stop(self) -> None:
        from app.engines.technical import analyze_technicals

        bars = [
            _MockBar(
                date_int=20260101 + i,
                open=1000.0 + i * 15.0,
                high=1025.0 + i * 15.0,
                low=990.0 + i * 15.0,
                close=1015.0 + i * 15.0,
                volume=1_000_000.0 if i < 58 else 2_500_000.0,
            )
            for i in range(60)
        ]
        report = analyze_technicals(bars, fallback_price_rial=int(bars[-1].close), snapshot_volume_ratio=2.1)
        self.assertTrue(report.is_uptrend_short)
        self.assertTrue(report.is_uptrend_medium)
        self.assertFalse(report.is_downtrend)
        self.assertLess(report.atr_stop_loss_rial, int(bars[-1].close))
        self.assertGreaterEqual(report.score, 70)

    def test_fundamental_codal_denial_and_etf(self) -> None:
        # fundamental.py imports CodalDisclosure only via type annotation or direct class
        if not HAS_THIRD_PARTY:
            self.skipTest("Requires httpx/cachetools installed")
        from app.engines.fundamental import evaluate_fundamentals

        denial = _MockDisclosure(
            title="تکذیب شایعه افزایش سرمایه در فضای مجازی",
            url="https://codal.ir/1",
            category="DENIAL",
            sentiment="NEGATIVE",
        )
        rep = evaluate_fundamentals("BOURSE", pe=6.0, sector_pe=8.0, disclosures=[denial])
        self.assertTrue(rep.is_codal_negative)
        self.assertIn("تکذیب", rep.summary_fa)

        etf_rep = evaluate_fundamentals("ETF", pe=None, sector_pe=None, disclosures=[])
        self.assertGreaterEqual(etf_rep.score, 70)
        self.assertFalse(etf_rep.is_codal_negative)


@unittest.skipUnless(HAS_THIRD_PARTY, "Requires pydantic/httpx/cachetools installed")
class TestDecisionAndRumorEngines(unittest.TestCase):
    def test_confluence_formula_exact_weights(self) -> None:
        from app.engines.decision import calculate_confluence_score

        # Phase 2 fixed weights: 0.30/0.25/0.20/0.15/0.10 (no news score)
        score = calculate_confluence_score(80, 80, 80, 80, 80)
        self.assertEqual(score, 80)
        self.assertEqual(calculate_confluence_score(80, 70, 60, 90, 50), 72)

    def test_averaging_down_lock_and_commission_guardrail(self) -> None:
        from app.adapters.tsetmc import MarketSnapshot
        from app.engines.decision import evaluate_dual_role_analysis
        from app.engines.fundamental import FundamentalReport
        from app.engines.rumor_verifier import VerifiedNewsReport
        from app.engines.signal_engine import SignalEvaluation
        from app.engines.technical import TechnicalReport
        from app.schemas import Blocker, SignalContract

        snap = MarketSnapshot(
            ins_code="46348559193224090",
            ticker="فولاد",
            company_name="فولاد مبارکه",
            last_price_rial=4000,
            close_price_rial=4000,
            yesterday_price_rial=4050,
            buyer_power_ratio=0.7,
            real_money_flow_billion_toman=-12.0,
        )
        tech = TechnicalReport(
            score=35,
            rsi_14=32.0,
            rsi_bullish_divergence=False,
            rsi_bearish_divergence=False,
            ema_9=4100.0,
            ema_20=4200.0,
            ema_50=4400.0,
            macd_hist=-10.0,
            macd_hist_rising=False,
            ichimoku_kijun=4350.0,
            above_ichimoku_base=False,
            atr_14=120.0,
            atr_stop_loss_rial=3780,
            support_rial=3800,
            resistance_rial=4080,  # Only 2% upside (< 2.8% minimum)
            volume_ratio_20d=0.9,
            is_uptrend_short=False,
            is_uptrend_medium=False,
            is_downtrend=True,
            is_squeeze_breakout=False,
            summary_fa="روند نزولی.",
            data_quality_pct=90,
        )
        fund = FundamentalReport(
            score=42,
            is_codal_negative=True,
            has_positive_catalyst=False,
            summary_fa="گزارش منفی کدال.",
            codal_url="https://codal.ir",
        )
        news = VerifiedNewsReport(items=[], has_unverified_only=False)
        lots = [{"id": 1, "quantity": 1000, "buy_price_rial": 4800}]
        buyer_signal = SignalContract(
            symbol="فولاد",
            ins_code=snap.ins_code,
            action="WAIT",
            horizon="SHORT",
            blockers=[Blocker(code="codal_negative", message_fa="اطلاعیه منفی کدال")],
            reasons=[],
        )
        sig_eval = SignalEvaluation(
            signal=buyer_signal,
            confluence_score=40,
            tech_score=35,
            fund_score=42,
            rr_score=30,
            flow_score=30,
            macro_score=50,
            technical=tech,
            factors={},
            codal_verified=True,
            codal_negative_fresh=True,
            price=4000,
        )

        res = evaluate_dual_role_analysis(snap, tech, fund, news, 50, lots, sig_eval)
        # Phase 2: the blocked buy side is WAIT (never BUY_CANDIDATE); owned + downtrend +
        # negative Codal triggers the holder hard guardrail and EXIT_ALERT.
        self.assertEqual(res.buyer_card.action_code, "WAIT")
        self.assertNotEqual(res.signal.action, "BUY_CANDIDATE")
        self.assertTrue(res.holder_card.averaging_down_locked)
        self.assertEqual(res.holder_card.action_code, "EXIT_ALERT")
        self.assertEqual(res.signal.action, "EXIT_ALERT")

    def test_rumor_dedup_and_codal_contradiction(self) -> None:
        from app.adapters.codal import CodalDisclosure
        from app.adapters.news import RawNewsItem
        from app.engines.rumor_verifier import verify_and_cluster_news

        raw = [
            RawNewsItem(
                title="شایعه افزایش سرمایه ۱۰۰ درصدی فولاد مبارکه",
                summary="",
                url=f"https://example.com/{i}",
                source_name=f"channel_{i}",
                is_credible_media=False,
            )
            for i in range(5)
        ]
        denial = CodalDisclosure(
            title="تکذیب شایعه افزایش سرمایه ۱۰۰ درصدی فولاد مبارکه",
            url="https://codal.ir/denial",
            category="DENIAL",
            sentiment="NEGATIVE",
            publish_date_fa="1405/09/25",
        )
        report = verify_and_cluster_news(raw, [denial])
        # The official Codal denial itself is kept as evidence alongside the news clusters.
        official = [it for it in report.items if it.tier == "OFFICIAL_CODAL"]
        rumor_clusters = [it for it in report.items if it.tier != "OFFICIAL_CODAL"]
        self.assertEqual(len(official), 1)
        # 5 identical copies must cluster into 1 item marked CONTRADICTED
        self.assertEqual(len(rumor_clusters), 1)
        self.assertEqual(rumor_clusters[0].tier, "CONTRADICTED")
        self.assertEqual(rumor_clusters[0].corroboration_count, 5)


if __name__ == "__main__":
    unittest.main()
