"""Phase 2 acceptance tests: precise, honest signal engine.

Covers the 7 mandatory tests of step 4.8 plus contract/weight/LLM/regime checks:
  1. No lookahead: future candles never change the signal of day t.
  2. R/R after fees: exact manual numeric example (entry 1000, target 1080, stop 950).
  3. Codal veto: a fresh denial forbids BUY_CANDIDATE; unread Codal -> codal_unverified
     with zero positive score; old denials do not veto; Codal never changes Fund score.
  4. Defensive regime -> zero buy picks (index below EMA50 / breadth <= 35%).
  5. Swing pivots: hand-made fixture with double bottom and rising highs.
  6. Edge cases: empty list, all candidates rejected, zero candidates, stale data -> NO_DATA.
  7. Trailing stop ratchet never decreases when price falls.
Extras: fixed confluence weights (0.30/0.25/0.20/0.15/0.10), news not in score, BrsApi
queue-unknown veto, stop_too_far / no_real_target / low_liquidity / daily-range blockers,
LLM numeric guard + deterministic template, SignalContract nulls, full Hot Picks SSE scan.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
for extra in (str(BACKEND_DIR), str(TESTS_DIR)):
    if extra not in sys.path:
        sys.path.insert(0, extra)

import phase2_fixtures as fx  # noqa: E402
from app import db  # noqa: E402
from app.adapters.llm import (  # noqa: E402
    DualPathLLMAdapter,
    build_deterministic_explanation,
    validate_explanation_numbers,
)

HAS_DEPS = True
try:
    import pydantic  # noqa: F401
    import httpx  # noqa: F401
    import cachetools  # noqa: F401
    import fastapi  # noqa: F401
except ImportError:  # pragma: no cover
    HAS_DEPS = False


def _collect(async_iterable) -> list:
    async def _run():
        out = []
        async for item in async_iterable:
            out.append(item)
        return out

    return asyncio.run(_run())


def _temp_db(case: unittest.TestCase):
    tmp = tempfile.TemporaryDirectory()
    path = os.path.join(tmp.name, "phase2_test.db")
    db.set_db_path_for_tests(path)
    case.addCleanup(tmp.cleanup)
    return path


@unittest.skipUnless(HAS_DEPS, "Requires pydantic/httpx/cachetools/fastapi installed")
class TestRequiredOne_NoLookahead(unittest.TestCase):
    def test_no_lookahead_future_candles_do_not_change_day_t_signal(self) -> None:
        from app.adapters.tsetmc import CandleBar
        from app.engines.signal_engine import evaluate_signal

        from app.utils import jalali_int_plus_days

        bars = fx.make_bars()
        snapshot = fx.make_snapshot()
        base = evaluate_signal(snapshot, bars, **fx.common_eval_kwargs())
        self.assertEqual(base.signal.action, "BUY_CANDIDATE")

        # Append future candles (a crash and a spike) AFTER the as-of date.
        last_date = bars[-1].date_int
        future = [
            CandleBar(
                date_int=jalali_int_plus_days(last_date, 1),
                open=1000.0,
                high=1010.0,
                low=500.0,
                close=520.0,
                volume=50_000_000.0,
            ),
            CandleBar(
                date_int=jalali_int_plus_days(last_date, 2),
                open=2000.0,
                high=2500.0,
                low=1900.0,
                close=2400.0,
                volume=80_000_000.0,
            ),
        ]
        extended = evaluate_signal(snapshot, bars + future, **fx.common_eval_kwargs())

        self.assertEqual(base.signal.model_dump(), extended.signal.model_dump())
        self.assertEqual(base.confluence_score, extended.confluence_score)
        self.assertEqual(base.technical.atr_14, extended.technical.atr_14)
        self.assertEqual(base.signal.data_date, last_date)


@unittest.skipUnless(HAS_DEPS, "Requires pydantic/httpx/cachetools/fastapi installed")
class TestRequiredTwo_RiskRewardAfterFees(unittest.TestCase):
    def test_rr_after_fees_manual_numeric_example(self) -> None:
        from app.engines.signal_engine import (
            compute_risk_reward_score,
            compute_rr_after_fees,
            compute_rr_after_fees_raw,
        )

        # Manual example from the specification: entry 1000, target 1080, stop 950,
        # round-trip fee 1.25% charged on both legs (as a fraction of entry):
        #   net_reward = 1080 - 1000 - 12.5 = 67.5
        #   net_risk   = 1000 - 950 + 12.5 = 62.5
        #   rr_after_fees = 67.5 / 62.5 = 1.08  -> below 1.5, so it must be rejected.
        self.assertAlmostEqual(compute_rr_after_fees_raw(1000, 1080, 950, 0.0125), 1.08, places=6)
        self.assertEqual(compute_rr_after_fees(1000, 1080, 950, 0.0125), 1.08)

        # Passing example: entry 1000, target 1120, stop 960
        #   net_reward = 107.5 ; net_risk = 52.5 ; rr = 2.0476 -> 2.05 >= 1.5
        self.assertAlmostEqual(compute_rr_after_fees_raw(1000, 1120, 960, 0.0125), 107.5 / 52.5, places=6)
        self.assertEqual(compute_rr_after_fees(1000, 1120, 960, 0.0125), 2.05)
        self.assertEqual(compute_risk_reward_score(2.05), 75)

        # Non-positive net reward -> 0.0 (never a fake positive ratio)
        self.assertEqual(compute_rr_after_fees(1000, 1010, 950, 0.0125), 0.0)
        self.assertEqual(compute_rr_after_fees(1000, 1000, 950, 0.0125), 0.0)

    def test_rr_below_min_fixture_is_blocked_with_blocker(self) -> None:
        from app.engines.signal_engine import evaluate_signal

        snapshot = fx.make_snapshot()
        bars = fx.make_bars(tail_closes=fx.LOW_RR_TAIL_CLOSES)
        ev = evaluate_signal(snapshot, bars, **fx.common_eval_kwargs())
        self.assertEqual(ev.signal.target_rial, 1080)
        self.assertIsNotNone(ev.signal.rr_after_fees)
        self.assertLess(ev.signal.rr_after_fees, 1.5)
        self.assertEqual(ev.signal.action, "WAIT")
        self.assertIn("rr_below_min", [b.code for b in ev.signal.blockers])
        self.assertEqual(ev.signal.position_pct, 0.0)


@unittest.skipUnless(HAS_DEPS, "Requires pydantic/httpx/cachetools/fastapi installed")
class TestRequiredThree_CodalVeto(unittest.TestCase):
    def test_codal_denial_veto_blocks_buy_candidate(self) -> None:
        from app.engines.fundamental import evaluate_fundamentals
        from app.engines.signal_engine import evaluate_signal

        snapshot = fx.make_snapshot()
        bars = fx.make_bars()

        # Sanity: clean verified Codal -> BUY_CANDIDATE
        clean = evaluate_signal(snapshot, bars, **fx.common_eval_kwargs())
        self.assertEqual(clean.signal.action, "BUY_CANDIDATE")

        # Fresh denial (today) -> veto, never BUY_CANDIDATE
        denial = fx.denial_disclosure()
        vetoed = evaluate_signal(
            snapshot,
            bars,
            **fx.common_eval_kwargs(codal=fx.make_codal([denial], verified=True)),
        )
        self.assertNotEqual(vetoed.signal.action, "BUY_CANDIDATE")
        self.assertEqual(vetoed.signal.action, "WAIT")
        self.assertIn("codal_negative", [b.code for b in vetoed.signal.blockers])
        self.assertTrue(vetoed.codal_negative_fresh)
        self.assertEqual(vetoed.signal.position_pct, 0.0)

        # Fresh negative monthly report also vetoes
        neg = fx.negative_disclosure()
        vetoed_neg = evaluate_signal(
            snapshot, bars, **fx.common_eval_kwargs(codal=fx.make_codal([neg], verified=True))
        )
        self.assertEqual(vetoed_neg.signal.action, "WAIT")
        self.assertIn("codal_negative", [b.code for b in vetoed_neg.signal.blockers])

        # Old denial (40 days ago, outside 5 trading days) does NOT veto
        from app.utils import jalali_int_plus_days

        old_date = jalali_int_plus_days(fx.TODAY_JALALI, -40)
        old_fa = f"{old_date // 10000:04d}/{old_date % 10000 // 100:02d}/{old_date % 100:02d}"
        old_denial = fx.denial_disclosure(date_fa=old_fa)
        old_eval = evaluate_signal(
            snapshot, bars, **fx.common_eval_kwargs(codal=fx.make_codal([old_denial], verified=True))
        )
        self.assertEqual(old_eval.signal.action, "BUY_CANDIDATE")
        self.assertNotIn("codal_negative", [b.code for b in old_eval.signal.blockers])

        # Codal could not be read -> codal_unverified + NO positive score
        unread = evaluate_signal(snapshot, bars, **fx.common_eval_kwargs(codal=fx.make_codal([], verified=False)))
        self.assertEqual(unread.signal.action, "WAIT")
        self.assertIn("codal_unverified", [b.code for b in unread.signal.blockers])
        self.assertEqual(unread.confluence_score, 0)
        self.assertFalse(unread.codal_verified)

        # Codal is not double-counted: Fund score is identical with and without a denial
        fund_clean = evaluate_fundamentals("BOURSE", pe=6.0, sector_pe=8.0, disclosures=[])
        fund_denied = evaluate_fundamentals("BOURSE", pe=6.0, sector_pe=8.0, disclosures=[denial])
        self.assertEqual(fund_clean.score, fund_denied.score)
        self.assertEqual(fund_clean.score, 78)  # 60 + 18 for P/E ratio 0.75
        self.assertTrue(fund_denied.is_codal_negative)  # evidence flag stays


@unittest.skipUnless(HAS_DEPS, "Requires pydantic/httpx/cachetools/fastapi installed")
class TestRequiredFour_DefensiveRegimeZeroPicks(unittest.TestCase):
    def setUp(self) -> None:
        _temp_db(self)

    def test_defensive_regime_returns_zero_picks(self) -> None:
        from app.engines.hot_picks import (
            DEFENSIVE_MESSAGE_FA,
            INDEX_INS_CODE,
            HotPicksEngine,
            detect_market_regime,
        )
        from app.schemas import HotPicksFinalResultDto

        positives = [fx.make_snapshot(ins_code=f"10{i}", ticker=f"س{i}", daily_change_pct=2.0, value_rial=10_000_000_000) for i in range(6)]
        negatives = [fx.make_snapshot(ins_code=f"20{i}", ticker=f"ن{i}", daily_change_pct=-1.0, value_rial=10_000_000_000) for i in range(4)]

        # Index BELOW its EMA50 (falling 150 closes) + good breadth -> defensive
        db.upsert_market_history_rows(INDEX_INS_CODE, fx.index_rows_trending_down(150))
        index_bars = db.list_market_history(INDEX_INS_CODE, limit=400)
        regime = detect_market_regime(positives + negatives, index_bars)
        self.assertEqual(regime.state, "BEARISH_DEFENSIVE")
        self.assertFalse(regime.index_above_ema50)
        self.assertIn(DEFENSIVE_MESSAGE_FA, regime.summary_fa)

        # Index above EMA50 + breadth 30% (3 positive, 7 negative) -> defensive
        db.upsert_market_history_rows(INDEX_INS_CODE, fx.index_rows_trending_up(150))
        index_bars_up = db.list_market_history(INDEX_INS_CODE, limit=400)
        narrow = positives[:3] + negatives + [
            fx.make_snapshot(ins_code=f"30{i}", ticker=f"م{i}", daily_change_pct=-0.5, value_rial=10_000_000_000)
            for i in range(3)
        ]
        regime2 = detect_market_regime(narrow, index_bars_up)
        self.assertEqual(regime2.state, "BEARISH_DEFENSIVE")
        self.assertTrue(regime2.index_above_ema50)
        self.assertLessEqual(regime2.breadth_green_pct, 35.0)

        # Index above EMA50 + breadth > 35% -> BULLISH
        regime3 = detect_market_regime(positives + negatives, index_bars_up)
        self.assertEqual(regime3.state, "BULLISH")
        self.assertTrue(regime3.index_above_ema50)
        self.assertTrue(regime3.index_data_available)

        # Index unavailable -> breadth-only with explicit note
        regime4 = detect_market_regime(positives + negatives, [])
        self.assertEqual(regime4.state, "BULLISH")
        self.assertFalse(regime4.index_data_available)
        self.assertIn("در دسترس نیست", regime4.summary_fa)

        # Engine with a perfectly good symbol still emits ZERO cards in a defensive regime.
        db.upsert_market_history_rows(INDEX_INS_CODE, fx.index_rows_trending_down(150))
        good = fx.make_snapshot()
        fake_tsetmc = fx.FakeTsetmc(
            [good, fx.make_snapshot(ins_code="222", ticker="منفی", daily_change_pct=-1.0)], {good.ins_code: fx.make_bars()}
        )
        engine = HotPicksEngine(
            tsetmc=fake_tsetmc,
            codal=fx.FakeCodal(),
            commodities=fx.FakeCommodities(),
            news=fx.FakeNews(),
            llm=DualPathLLMAdapter(),
        )
        chunks = _collect(engine.stream_hot_picks(force=True))
        finals = [c for c in chunks if c.startswith("event: final_result")]
        self.assertEqual(len(finals), 1)
        payload = json.loads(finals[0].split("data: ", 1)[1].strip())
        result = HotPicksFinalResultDto.model_validate(payload)
        self.assertEqual(result.market_regime.state, "BEARISH_DEFENSIVE")
        self.assertEqual(result.horizons.short_term_days, [])
        self.assertEqual(result.horizons.medium_term_45d, [])
        self.assertEqual(result.blocked_candidates, [])
        self.assertIn(DEFENSIVE_MESSAGE_FA, result.market_regime.summary_fa)
        # No pool evaluation happened: zero price-history requests
        self.assertEqual(fake_tsetmc.history_requests, [])


@unittest.skipUnless(HAS_DEPS, "Requires pydantic/httpx/cachetools/fastapi installed")
class TestRequiredFive_SwingPivots(unittest.TestCase):
    def test_swing_pivots_handmade_fixture(self) -> None:
        from app.adapters.tsetmc import CandleBar
        from app.engines.technical import (
            find_swing_pivots,
            nearest_swing_high_above,
            nearest_swing_low_below,
        )

        # Rising highs with a double bottom in lows:
        # highs: [10, 11, 15, 12, 10, 13, 17, 14, 11] -> pivots (2, 15) and (6, 17)
        # lows : [12, 10,  8, 10, 11, 10,  8, 10, 12] -> pivots (2, 8) and (6, 8)
        highs = [10.0, 11.0, 15.0, 12.0, 10.0, 13.0, 17.0, 14.0, 11.0]
        lows = [12.0, 10.0, 8.0, 10.0, 11.0, 10.0, 8.0, 10.0, 12.0]
        bars = [
            CandleBar(
                date_int=14050101 + i,
                open=(h + l) / 2.0,
                high=h,
                low=l,
                close=(h + l) / 2.0,
                volume=1000.0,
            )
            for i, (h, l) in enumerate(zip(highs, lows))
        ]
        swing_highs, swing_lows = find_swing_pivots(bars, left=2, right=2)
        self.assertEqual(swing_highs, [(2, 15.0), (6, 17.0)])
        self.assertEqual(swing_lows, [(2, 8.0), (6, 8.0)])

        # Too-short series produces no pivots
        self.assertEqual(find_swing_pivots(bars[:4], left=2, right=2), ([], []))

        # Nearest helpers
        self.assertEqual(nearest_swing_high_above(swing_highs, 13.0), 15)
        self.assertEqual(nearest_swing_high_above(swing_highs, 16.0), 17)
        self.assertIsNone(nearest_swing_high_above(swing_highs, 18.0))
        self.assertEqual(nearest_swing_low_below(swing_lows, 9.0), 8)
        self.assertIsNone(nearest_swing_low_below(swing_lows, 7.0))

        # Real target/stop integration: buy fixture target comes from the real pivot 1130
        from app.engines.signal_engine import evaluate_signal

        ev = evaluate_signal(fx.make_snapshot(), fx.make_bars(), **fx.common_eval_kwargs())
        self.assertEqual(ev.signal.target_rial, 1130)  # == swing high pivot above price
        self.assertLess(ev.signal.stop_loss_rial, 1000)
        self.assertGreaterEqual(ev.signal.stop_loss_rial, 900)


@unittest.skipUnless(HAS_DEPS, "Requires pydantic/httpx/cachetools/fastapi installed")
class TestRequiredSix_EdgeCases(unittest.TestCase):
    def test_edge_cases_empty_all_rejected_zero_candidates_stale_data(self) -> None:
        from app.engines.hot_picks import HotPicksEngine, _select_horizon_candidates
        from app.engines.signal_engine import evaluate_signal

        snapshot = fx.make_snapshot()
        settings = fx.make_settings()

        # (a) Stale data_date -> NO_DATA (not WAIT)
        from app.utils import jalali_int_plus_days

        stale_date = jalali_int_plus_days(fx.TODAY_JALALI, -7)
        stale = evaluate_signal(snapshot, fx.make_bars(end_date=stale_date), **fx.common_eval_kwargs())
        self.assertEqual(stale.signal.action, "NO_DATA")
        self.assertIn("stale_data", [b.code for b in stale.signal.blockers])
        self.assertIsNone(stale.signal.target_rial)
        self.assertIsNone(stale.signal.stop_loss_rial)
        self.assertEqual(stale.signal.entry_zone_rial, [0, 0])

        # Insufficient history (<120 candles) -> NO_DATA
        short_hist = evaluate_signal(snapshot, fx.make_bars(count=100), **fx.common_eval_kwargs())
        self.assertEqual(short_hist.signal.action, "NO_DATA")
        self.assertIn("insufficient_history", [b.code for b in short_hist.signal.blockers])

        # Empty bars -> NO_DATA
        empty_hist = evaluate_signal(snapshot, [], **fx.common_eval_kwargs())
        self.assertEqual(empty_hist.signal.action, "NO_DATA")

        # (b) Zero candidates -> empty pools
        short_pool, medium_pool = asyncio.run(_select_horizon_candidates(fx.FakeTsetmc([]), [], settings))
        self.assertEqual(short_pool, [])
        self.assertEqual(medium_pool, [])

        # (c) Empty candidate list -> engine build_horizon returns no cards, no blockers
        engine = HotPicksEngine(
            tsetmc=fx.FakeTsetmc([]),
            codal=fx.FakeCodal(),
            commodities=fx.FakeCommodities(),
            news=fx.FakeNews(),
            llm=DualPathLLMAdapter(),
        )
        cards, blocked = engine._build_horizon("SHORT", [], lambda s, h: None, {}, {}, settings)
        self.assertEqual(cards, [])
        self.assertEqual(blocked, [])

        # (d) All candidates rejected -> no cards, blockers recorded, list not force-filled
        locked = fx.make_snapshot(is_buy_queue_locked=True)
        cards2, blocked2 = engine._build_horizon(
            "SHORT",
            [locked],
            lambda s, h: evaluate_signal(s, fx.make_bars(), **fx.common_eval_kwargs()),
            {},
            {},
            settings,
        )
        self.assertEqual(cards2, [])
        self.assertEqual(len(blocked2), 1)
        self.assertEqual(blocked2[0].action, "WAIT")
        self.assertIn("buy_queue_locked", [b.code for b in blocked2[0].blockers])


@unittest.skipUnless(HAS_DEPS, "Requires pydantic/httpx/cachetools/fastapi installed")
class TestRequiredSeven_TrailingStopRatchet(unittest.TestCase):
    def test_trailing_stop_ratchet_never_decreases(self) -> None:
        from app.engines.decision import evaluate_dual_role_analysis
        from app.engines.fundamental import FundamentalReport
        from app.engines.rumor_verifier import VerifiedNewsReport
        from app.engines.signal_engine import SignalEvaluation, compute_trailing_stop
        from app.schemas import Blocker, SignalContract
        from app.engines.technical import analyze_technicals

        # Pure function checks
        self.assertEqual(compute_trailing_stop(None, None, 1000, 50.0, 2.0), 900)
        self.assertEqual(compute_trailing_stop(900, 1200, 1200, 50.0, 2.0), 1100)
        # Price falls while high-water mark stays 1200 -> stop stays 1100 (never 900)
        self.assertEqual(compute_trailing_stop(1100, 1200, 1100, 50.0, 2.0), 1100)
        self.assertEqual(compute_trailing_stop(1100, 1200, 1000, 50.0, 2.0), 1100)
        # New high raises the ratchet
        self.assertEqual(compute_trailing_stop(1100, 1300, 1300, 50.0, 2.0), 1200)
        # Previous stop above candidate is kept
        self.assertEqual(compute_trailing_stop(1250, 1200, 1200, 50.0, 2.0), 1250)

        # Holder integration: same stored HWM, falling snapshot price -> same trailing stop
        tech = analyze_technicals(fx.make_bars())
        fund = FundamentalReport(
            score=72, is_codal_negative=False, has_positive_catalyst=False, summary_fa="بدون کدال", codal_url="https://codal.ir"
        )
        lots = [
            {"id": 1, "quantity": 1000, "buy_price_rial": 950, "stop_loss_rial": 900, "high_water_mark_rial": 1200}
        ]
        trailing_values = []
        for price in (1100, 1000, 950):
            snap = fx.make_snapshot(price=price)
            sig = SignalContract(
                symbol=snap.ticker,
                ins_code=snap.ins_code,
                action="WAIT",
                horizon="SHORT",
                reasons=[],
                blockers=[Blocker(code="codal_unverified", message_fa="x")],
            )
            ev = SignalEvaluation(
                signal=sig,
                confluence_score=50,
                tech_score=50,
                fund_score=72,
                rr_score=30,
                flow_score=55,
                macro_score=62,
                technical=tech,
                factors={},
                codal_verified=False,
                codal_negative_fresh=False,
                price=price,
            )
            res = evaluate_dual_role_analysis(
                snap, tech, fund, VerifiedNewsReport(items=[], has_unverified_only=False), 62, lots, ev
            )
            trailing_values.append(res.holder_card.trailing_stop_rial)
            self.assertIn(res.holder_card.action_code, ("HOLD", "EXIT_ALERT"))
            self.assertEqual(res.signal.action, res.holder_card.action_code)
        expected = compute_trailing_stop(900, 1200, 1100, float(tech.atr_14), 2.0)
        self.assertEqual(trailing_values, [expected, expected, expected])
        self.assertGreaterEqual(trailing_values[-1], 900)


@unittest.skipUnless(HAS_DEPS, "Requires pydantic/httpx/cachetools/fastapi installed")
class TestContractWeightsAndHonesty(unittest.TestCase):
    def test_signal_contract_fields_and_nulls(self) -> None:
        from app.engines.signal_engine import evaluate_signal
        from app.schemas import SignalContract

        ev = evaluate_signal(fx.make_snapshot(), fx.make_bars(), **fx.common_eval_kwargs())
        data = ev.signal.model_dump()
        for field_name in (
            "symbol", "ins_code", "action", "horizon", "data_date", "entry_zone_rial",
            "stop_loss_rial", "target_rial", "rr_after_fees", "position_pct", "reasons",
            "blockers", "status", "sample_size", "hit_rate", "expectancy", "engine_version",
        ):
            self.assertIn(field_name, data)
        self.assertIsNone(data["sample_size"])
        self.assertIsNone(data["hit_rate"])
        self.assertIsNone(data["expectancy"])
        self.assertEqual(data["status"], "EXPERIMENTAL")
        self.assertEqual(data["engine_version"], "2.2.0")
        self.assertLessEqual(len(data["reasons"]), 3)
        self.assertGreater(len(data["reasons"]), 0)
        self.assertEqual(len(data["entry_zone_rial"]), 2)
        self.assertGreater(data["position_pct"], 0)
        self.assertIsInstance(SignalContract.model_validate(data), SignalContract)
        # Every reason is Persian text derived from data (contains a digit or a known phrase)
        self.assertTrue(all(isinstance(r, str) and r for r in data["reasons"]))

    def test_fixed_confluence_weights_and_news_not_scored(self) -> None:
        from app.adapters.news import RawNewsItem
        from app.engines.signal_engine import calculate_confluence_score, evaluate_signal

        # 0.30*80 + 0.25*70 + 0.20*60 + 0.15*90 + 0.10*50 = 72.0
        self.assertEqual(calculate_confluence_score(80, 70, 60, 90, 50), 72)
        self.assertEqual(calculate_confluence_score(100, 100, 100, 100, 100), 100)
        self.assertEqual(calculate_confluence_score(0, 0, 0, 0, 0), 0)

        # News/rumor cannot change the score: verified vs unverified-only vs none
        snapshot = fx.make_snapshot()
        bars = fx.make_bars()
        clean = evaluate_signal(snapshot, bars, **fx.common_eval_kwargs())
        rumor_only = fx.make_news(
            [RawNewsItem(title="شایعه افزایش سرمایه", summary="", url="https://t.me/x", source_name="tg", is_credible_media=False)]
        )
        with_rumor = evaluate_signal(snapshot, bars, **fx.common_eval_kwargs(news=rumor_only))
        self.assertEqual(clean.confluence_score, with_rumor.confluence_score)
        self.assertEqual(clean.tech_score, with_rumor.tech_score)
        self.assertEqual(clean.fund_score, with_rumor.fund_score)
        # The rumor is a veto only
        self.assertEqual(with_rumor.signal.action, "WAIT")
        self.assertIn("unverified_rumor_only", [b.code for b in with_rumor.signal.blockers])

    def test_brsapi_queue_unknown_blocks_buy(self) -> None:
        from app.engines.signal_engine import evaluate_signal

        snap = fx.make_snapshot(
            queue_status_known=False,
            source_used="brsapi",
            is_buy_queue_locked=False,
            is_sell_queue_locked=False,
        )
        ev = evaluate_signal(snap, fx.make_bars(), **fx.common_eval_kwargs())
        self.assertEqual(ev.signal.action, "WAIT")
        self.assertIn("queue_status_unknown", [b.code for b in ev.signal.blockers])
        self.assertEqual(ev.signal.data_source, "brsapi")

    def test_other_deterministic_blockers(self) -> None:
        from app.engines.signal_engine import evaluate_signal

        bars = fx.make_bars()
        # stop_too_far: nearest swing low is 800 -> stop far below the 8% max distance
        far = evaluate_signal(
            fx.make_snapshot(), fx.make_bars(tail_closes=fx.FAR_STOP_TAIL_CLOSES), **fx.common_eval_kwargs()
        )
        self.assertEqual(far.signal.action, "WAIT")
        self.assertIn("stop_too_far", [b.code for b in far.signal.blockers])

        # no_real_target: pure rising trend has no swing high pivot
        no_pivot = evaluate_signal(
            fx.make_snapshot(), fx.make_bars(tail_closes=[]), **fx.common_eval_kwargs()
        )
        self.assertIn("no_real_target", [b.code for b in no_pivot.signal.blockers])
        self.assertIsNone(no_pivot.signal.target_rial)

        # low_liquidity: median 20-day value = 1000 * 1M = 1e9 < 5e9
        illiquid = evaluate_signal(
            fx.make_snapshot(volume=1_000_000, value_rial=1_000_000_000),
            fx.make_bars(volume=1_000_000.0),
            **fx.common_eval_kwargs(),
        )
        self.assertIn("low_liquidity", [b.code for b in illiquid.signal.blockers])

        # halted / sell-queue / price outside daily range / pMin-pMax unknown
        halted = evaluate_signal(
            fx.make_snapshot(is_halted=True), bars, **fx.common_eval_kwargs()
        )
        self.assertIn("symbol_halted", [b.code for b in halted.signal.blockers])
        sell_locked = evaluate_signal(
            fx.make_snapshot(is_sell_queue_locked=True), bars, **fx.common_eval_kwargs()
        )
        self.assertIn("sell_queue_locked", [b.code for b in sell_locked.signal.blockers])
        outside = evaluate_signal(
            fx.make_snapshot(price=1200, pmin=950, pmax=1050), bars, **fx.common_eval_kwargs()
        )
        self.assertIn("price_outside_daily_range", [b.code for b in outside.signal.blockers])
        unknown_range = evaluate_signal(
            fx.make_snapshot(pmin=0, pmax=0), bars, **fx.common_eval_kwargs()
        )
        self.assertIn("daily_range_unknown", [b.code for b in unknown_range.signal.blockers])
        defensive = evaluate_signal(
            fx.make_snapshot(), bars, **fx.common_eval_kwargs(regime_defensive=True)
        )
        self.assertIn("defensive_regime", [b.code for b in defensive.signal.blockers])

    def test_leader_buy_candidate_cannot_be_fabricated_by_score_floor(self) -> None:
        # No candidate passes -> zero cards even when the watch has liquid symbols.
        from app.engines.hot_picks import HotPicksEngine
        from app.engines.signal_engine import evaluate_signal

        engine = HotPicksEngine(
            tsetmc=fx.FakeTsetmc([]),
            codal=fx.FakeCodal(),
            commodities=fx.FakeCommodities(),
            news=fx.FakeNews(),
            llm=DualPathLLMAdapter(),
        )
        stale_snap = fx.make_snapshot()
        from app.utils import jalali_int_plus_days

        stale_bars = fx.make_bars(end_date=jalali_int_plus_days(fx.TODAY_JALALI, -7))
        cards, blocked = engine._build_horizon(
            "SHORT",
            [stale_snap],
            lambda s, h: evaluate_signal(s, stale_bars, **fx.common_eval_kwargs()),
            {},
            {},
            fx.make_settings(),
        )
        self.assertEqual(cards, [])
        self.assertEqual(blocked[0].action, "NO_DATA")


@unittest.skipUnless(HAS_DEPS, "Requires pydantic/httpx/cachetools/fastapi installed")
class TestHotPicksEngineIntegration(unittest.TestCase):
    def setUp(self) -> None:
        _temp_db(self)

    def test_bullish_scan_emits_only_filtered_buy_cards_and_audits_blockers(self) -> None:
        from app.engines.hot_picks import INDEX_INS_CODE, HotPicksEngine
        from app.schemas import HotPicksFinalResultDto

        db.upsert_market_history_rows(INDEX_INS_CODE, fx.index_rows_trending_up(150))
        good = fx.make_snapshot()
        locked = fx.make_snapshot(ins_code="222", ticker="قفل", daily_change_pct=1.0, value_rial=11_000_000_000, is_buy_queue_locked=True)
        halted = fx.make_snapshot(ins_code="333", ticker="قفل‌فروش", daily_change_pct=-0.5, value_rial=9_000_000_000, is_sell_queue_locked=True)
        bars_by_code = {
            good.ins_code: fx.make_bars(),
            locked.ins_code: fx.make_bars(),
            halted.ins_code: fx.make_bars(),
        }
        fake_tsetmc = fx.FakeTsetmc([good, locked, halted], bars_by_code)
        fake_codal = fx.FakeCodal()
        engine = HotPicksEngine(
            tsetmc=fake_tsetmc,
            codal=fake_codal,
            commodities=fx.FakeCommodities(),
            news=fx.FakeNews(),
            llm=DualPathLLMAdapter(),
        )
        chunks = _collect(engine.stream_hot_picks(force=True))
        finals = [c for c in chunks if c.startswith("event: final_result")]
        self.assertEqual(len(finals), 1)
        result = HotPicksFinalResultDto.model_validate(json.loads(finals[0].split("data: ", 1)[1].strip()))

        self.assertEqual(result.market_regime.state, "BULLISH")
        # Only the fully filtered candidate becomes a buy card in each horizon
        for cards in (result.horizons.short_term_days, result.horizons.medium_term_45d):
            self.assertEqual([c.ticker for c in cards], ["فولاد"])
            card = cards[0]
            self.assertEqual(card.signal.action, "BUY_CANDIDATE")
            self.assertEqual(card.signal.engine_version, "2.2.0")
            self.assertIsNone(card.signal.sample_size)
            self.assertEqual(card.target_rial, 1130)  # real swing pivot
            self.assertGreaterEqual(card.risk_reward_ratio, 1.5)
            self.assertEqual(card.signal.blockers, [])
        # Blocked candidates keep their blockers as audit data (never shown as cards)
        blocked_codes = {b.code for s in result.blocked_candidates for b in s.blockers}
        self.assertIn("buy_queue_locked", blocked_codes)
        self.assertIn("sell_queue_locked", blocked_codes)
        self.assertTrue(all(s.action != "BUY_CANDIDATE" for s in result.blocked_candidates))
        # Codal coverage: every unique pool candidate was checked exactly once
        self.assertEqual(sorted(fake_codal.calls), sorted(["فولاد", "قفل", "قفل‌فروش"]))
        # SSE thought stream uses the deterministic template (no LLM keys in tests)
        thoughts = "".join(
            json.loads(c.split("data: ", 1)[1]).get("delta", "")
            for c in chunks
            if c.startswith("event: ai_thought")
        )
        self.assertIn("جمع‌بندی قطعی", thoughts)
        self.assertIn("فولاد", thoughts)

    def test_engine_with_empty_watch_returns_empty_result(self) -> None:
        from app.engines.hot_picks import INDEX_INS_CODE, HotPicksEngine
        from app.schemas import HotPicksFinalResultDto

        db.upsert_market_history_rows(INDEX_INS_CODE, fx.index_rows_trending_up(150))
        engine = HotPicksEngine(
            tsetmc=fx.FakeTsetmc([]),
            codal=fx.FakeCodal(),
            commodities=fx.FakeCommodities(),
            news=fx.FakeNews(),
            llm=DualPathLLMAdapter(),
        )
        chunks = _collect(engine.stream_hot_picks(force=True))
        finals = [c for c in chunks if c.startswith("event: final_result")]
        result = HotPicksFinalResultDto.model_validate(json.loads(finals[0].split("data: ", 1)[1].strip()))
        self.assertEqual(result.horizons.short_term_days, [])
        self.assertEqual(result.horizons.medium_term_45d, [])
        self.assertEqual(result.market_regime.state, "BEARISH_DEFENSIVE")  # zero breadth


@unittest.skipUnless(HAS_DEPS, "Requires pydantic/httpx/cachetools/fastapi installed")
class TestLlmExplainerOnly(unittest.TestCase):
    def setUp(self) -> None:
        _temp_db(self)

    def _payload(self) -> dict:
        return {
            "engine_version": "2.2.0",
            "regime": {
                "state": "BULLISH",
                "title_fa": "رژیم بازار: صعودی/مجاز",
                "summary_fa": "شاخص کل بالای EMA50 خود است و 50.0٪ نمادهای فعال مثبت هستند.",
                "breadth_green_pct": 50.0,
                "index_above_ema50": True,
                "index_data_available": True,
            },
            "picks": [
                {
                    "ticker": "فولاد",
                    "horizon": "SHORT",
                    "score": 72,
                    "entry_low_rial": 990,
                    "entry_high_rial": 1006,
                    "stop_loss_rial": 950,
                    "target_rial": 1130,
                    "rr_after_fees": 2.42,
                    "reasons": ["روند صعودی"],
                }
            ],
            "picks_count": 1,
            "blocked_count": 2,
            "blocked_reasons": ["rr_below_min"],
        }

    def test_numeric_validation_and_deterministic_template(self) -> None:
        payload = self._payload()
        # Every number present in the payload -> accepted
        self.assertTrue(validate_explanation_numbers("فولاد با امتیاز 72 و حد ضرر 950 ریال.", payload))
        # Persian digits are normalized before comparison
        self.assertTrue(validate_explanation_numbers("امتیاز ۷۲ و هدف ۱۱۳۰", payload))
        # One invented number -> the whole text is rejected
        self.assertFalse(validate_explanation_numbers("فولاد با امتیاز 73 و حد ضرر 950 ریال.", payload))
        self.assertFalse(validate_explanation_numbers("سود قطعی 99 درصد", payload))
        self.assertFalse(validate_explanation_numbers("", payload))

        template = build_deterministic_explanation(payload)
        self.assertIn("جمع‌بندی قطعی", template)
        self.assertIn("فولاد", template)
        self.assertIn("72", template)
        self.assertIn("950", template)
        self.assertIn("آزمایشی", template)

        empty_template = build_deterministic_explanation(
            {**payload, "picks": [], "picks_count": 0, "blocked_count": 0}
        )
        self.assertIn("تعداد کاندیدای خرید: 0", empty_template)

    def test_stream_uses_template_when_llm_invents_numbers_or_fails(self) -> None:
        payload = self._payload()
        adapter = DualPathLLMAdapter()

        async def invented(prompt: str) -> str:
            return "فولاد با امتیاز 99 و هدف 2000 ریال خرید خوبی است."

        adapter._generate = invented  # type: ignore[method-assign]
        text_bad = "".join(_collect(adapter.explain_stream(payload)))
        self.assertEqual("".join(text_bad.split()), "".join(build_deterministic_explanation(payload).split()))

        async def valid(prompt: str) -> str:
            return "فولاد با امتیاز 72 و حد ضرر 950 ریال؛ این خروجی آزمایشی است."

        adapter._generate = valid  # type: ignore[method-assign]
        text_ok = "".join(_collect(adapter.explain_stream(payload)))
        self.assertIn("امتیاز 72", text_ok)
        self.assertNotIn("جمع‌بندی قطعی", text_ok)

        async def failing(prompt: str) -> str:
            return ""

        adapter._generate = failing  # type: ignore[method-assign]
        text_empty = "".join(_collect(adapter.explain_stream(payload)))
        self.assertEqual("".join(text_empty.split()), "".join(build_deterministic_explanation(payload).split()))


@unittest.skipUnless(HAS_DEPS, "Requires pydantic/httpx/cachetools/fastapi installed")
class TestNoLegacyScoringLeft(unittest.TestCase):
    def test_swing_engine_has_no_artificial_multipliers_or_intraday(self) -> None:
        from app.engines import hot_picks as hp
        from app.engines import signal_engine as se

        source = Path(hp.__file__).read_text(encoding="utf-8") + Path(se.__file__).read_text(encoding="utf-8")
        self.assertNotIn("1.042", source)
        self.assertNotIn("1.095", source)
        self.assertNotIn("price * 1.20", source)
        self.assertNotIn("INTRADAY", source)
        self.assertNotIn("news_score", source)


if __name__ == "__main__":
    unittest.main()
