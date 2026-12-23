package com.example

import com.example.data.local.PortfolioLotEntity
import com.example.data.model.HotPicksSseEvent
import com.example.data.model.SafetyBadge
import com.example.data.remote.FastApiClientFactory
import com.example.data.simulator.TseMarketSimulator
import com.example.util.BourseMath
import com.example.util.CurrencyFormatter
import com.example.util.CurrencyUnit
import com.example.util.JalaliCalendar
import com.example.util.PersianNormalizer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class BourseCoreUnitTest {

    @Test
    fun `break even price accounts for 1_25 percent round trip commission`() {
        assertEquals(10_125L, BourseMath.breakEvenPriceRial(10_000L))
    }

    @Test
    fun `net expected profit deducts 1_25 percent round trip fee`() {
        val net = BourseMath.netExpectedProfitPct(entryRial = 10_000L, targetRial = 11_000L)
        assertEquals(8.75, net, 0.01)
    }

    @Test
    fun `averaging down lock activates when in loss with downtrend or negative codal`() {
        assertTrue(BourseMath.isAveragingDownLocked(-5.0, isDowntrend = true, isCodalNegative = false))
        assertTrue(BourseMath.isAveragingDownLocked(-2.5, isDowntrend = false, isCodalNegative = true))
        assertFalse(BourseMath.isAveragingDownLocked(4.0, isDowntrend = true, isCodalNegative = true))
        assertFalse(BourseMath.isAveragingDownLocked(-4.0, isDowntrend = false, isCodalNegative = false))
    }

    @Test
    fun `persian normalizer unifies arabic yeh and kaf for fast search`() {
        assertEquals(
            PersianNormalizer.normalizeQuery("فملی"),
            PersianNormalizer.normalizeQuery("فملي")
        )
        assertEquals(
            PersianNormalizer.normalizeQuery("بانک"),
            PersianNormalizer.normalizeQuery("بانك")
        )
        assertTrue(TseMarketSimulator.search("فملي").any { it.ticker == "فملی" })
    }

    @Test
    fun `jalali calendar converts 2026-12-16 to 1405-09-25`() {
        val (jy, jm, jd) = JalaliCalendar.gregorianToJalali(2026, 12, 16)
        assertEquals(1405, jy)
        assertEquals(9, jm)
        assertEquals(25, jd)
    }

    @Test
    fun `currency formatter converts canonical rial to toman cleanly`() {
        assertEquals("۱٬۰۰۰ تومان", CurrencyFormatter.formatPrice(10_000L, CurrencyUnit.TOMAN))
        assertEquals("۱۰٬۰۰۰ ریال", CurrencyFormatter.formatPrice(10_000L, CurrencyUnit.RIAL))
    }

    @Test
    fun `phase 2 confluence weights are fixed and news is not part of the score`() {
        // 0.30*80 + 0.25*70 + 0.20*60 + 0.15*90 + 0.10*50 = 72.0
        assertEquals(72, BourseMath.calculateConfluenceScore(80, 70, 60, 90, 50))
        assertEquals(100, BourseMath.calculateConfluenceScore(100, 100, 100, 100, 100))
        assertEquals(0, BourseMath.calculateConfluenceScore(0, 0, 0, 0, 0))
    }

    @Test
    fun `hot picks returns 4 cards per horizon and enforces caution badge below 75`() {
        val result = TseMarketSimulator.buildHotPicksResult()
        assertEquals(4, result.shortTermDays.size)
        assertEquals(4, result.mediumTerm45d.size)

        val allCards = result.shortTermDays + result.mediumTerm45d
        allCards.forEach { card ->
            if (card.confluenceScore < BourseMath.SAFE_CONFLUENCE_THRESHOLD) {
                assertEquals(SafetyBadge.CAUTION_BEST_AVAILABLE, card.safetyBadge)
            } else {
                assertEquals(SafetyBadge.STRONG_CONVERGENCE, card.safetyBadge)
            }
            assertTrue(card.netExpectedProfitPct >= 2.5)
        }
    }

    @Test
    fun `khesapa holding in loss triggers averaging down lock`() {
        val khesapa = TseMarketSimulator.instruments.first { it.ticker == "خساپا" }
        val lot = PortfolioLotEntity(
            insCode = khesapa.insCode,
            ticker = khesapa.ticker,
            companyName = khesapa.companyName,
            quantity = 10_000,
            buyPriceRial = 2_500,
            feePaidRial = 92_800,
            buyDateEpoch = System.currentTimeMillis()
        )
        val analysis = TseMarketSimulator.analyzeSymbol(khesapa, listOf(lot))
        assertTrue(analysis.holderCard.averagingDownLocked)
        assertNotNull(analysis.holderCard.averagingDownWarningFa)
    }

    @Test
    fun `fast api url normalizer handles valid and invalid urls safely`() {
        val factory = FastApiClientFactory()
        assertEquals("https://api.example.ir/", factory.normalizeBaseUrl("https://api.example.ir"))
        assertEquals("https://api.example.ir/", factory.normalizeBaseUrl("api.example.ir/"))
        assertNull(factory.normalizeBaseUrl(""))
        assertNull(factory.normalizeBaseUrl("http://"))
    }

    @Test
    fun `fast api sse parser handles stage and ai_thought events`() {
        val factory = FastApiClientFactory()
        val stageEvent = factory.parseSseLine(
            "stage",
            """{"percent":45,"step_id":"CODAL_SCAN","message_fa":"در حال بررسی کدال","eta_seconds":10}"""
        )
        assertTrue(stageEvent is HotPicksSseEvent.StageUpdate)
        assertEquals(45, (stageEvent as HotPicksSseEvent.StageUpdate).percent)

        val thoughtEvent = factory.parseSseLine(
            "ai_thought",
            """{"delta":"بررسی سهم فملی"}"""
        )
        assertTrue(thoughtEvent is HotPicksSseEvent.AiThoughtDelta)
        assertEquals("بررسی سهم فملی", (thoughtEvent as HotPicksSseEvent.AiThoughtDelta).delta)

        val finalEvent = factory.parseSseLine(
            "final_result",
            """{"market_regime":{"state":"BULLISH","title_fa":"رژیم بازار: صعودی/مجاز","summary_fa":"رژیم آزاد است","breadth_green_pct":52.0,"index_above_ema50":true,"index_data_available":true},"horizons":{"short_term_days":[{"rank":1,"ins_code":"1","ticker":"فولاد","company_name":"فولاد مبارکه","current_price_rial":5480,"confluence_score":86,"safety_badge":"STRONG_CONVERGENCE","entry_zone_rial":[5400,5520],"target_rial":5800,"net_expected_profit_pct":4.6,"stop_loss_rial":5100,"risk_reward_ratio":2.4,"action_label_fa":"کاندیدای خرید","short_reason_fa":"حجم بالا","signal":{"symbol":"فولاد","ins_code":"1","action":"BUY_CANDIDATE","horizon":"SHORT","entry_zone_rial":[5400,5520],"stop_loss_rial":5100,"target_rial":5800,"rr_after_fees":2.42,"position_pct":25.0,"reasons":["روند صعودی"],"blockers":[],"status":"EXPERIMENTAL","engine_version":"2.2.0","data_source":"tsetmc"}}],"medium_term_45d":[]},"blocked_candidates":[]}"""
        )
        assertTrue(finalEvent is HotPicksSseEvent.FinalResult)
        val result = (finalEvent as HotPicksSseEvent.FinalResult).result
        assertTrue(result.shortTermDays.size == 1)
        assertTrue(result.mediumTerm45d.isEmpty())
        val pick = result.shortTermDays.first()
        assertEquals("فولاد", pick.ticker)
        assertEquals(SafetyBadge.STRONG_CONVERGENCE, pick.safetyBadge)
        assertEquals("BUY_CANDIDATE", pick.signal?.action)
        assertEquals(2.42, pick.signal?.rrAfterFees ?: 0.0, 0.001)
        assertFalse(result.marketRegime.isNegative)
    }

    @Test
    fun `defensive regime maps to negative flag and empty horizons`() {
        val factory = FastApiClientFactory()
        val finalEvent = factory.parseSseLine(
            "final_result",
            """{"market_regime":{"state":"BEARISH_DEFENSIVE","title_fa":"رژیم بازار: تدافعی","summary_fa":"رژیم بازار تدافعی است؛ پیش‌فرض سیستم صبر است.","breadth_green_pct":20.0,"index_above_ema50":false,"index_data_available":true},"horizons":{"short_term_days":[],"medium_term_45d":[]},"blocked_candidates":[]}"""
        )
        assertTrue(finalEvent is HotPicksSseEvent.FinalResult)
        val result = (finalEvent as HotPicksSseEvent.FinalResult).result
        assertTrue(result.marketRegime.isNegative)
        assertTrue(result.marketRegime.summaryFa.contains("تدافعی"))
        assertTrue(result.shortTermDays.isEmpty() && result.mediumTerm45d.isEmpty())
    }
}
