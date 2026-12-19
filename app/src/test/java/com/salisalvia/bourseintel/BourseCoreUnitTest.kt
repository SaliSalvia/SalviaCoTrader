package com.salisalvia.bourseintel

import com.salisalvia.bourseintel.data.local.PortfolioLotEntity
import com.salisalvia.bourseintel.data.model.HotPicksSseEvent
import com.salisalvia.bourseintel.data.model.SafetyBadge
import com.salisalvia.bourseintel.data.remote.FastApiClientFactory
import com.salisalvia.bourseintel.data.simulator.TseMarketSimulator
import com.salisalvia.bourseintel.util.BourseMath
import com.salisalvia.bourseintel.util.CurrencyFormatter
import com.salisalvia.bourseintel.util.CurrencyUnit
import com.salisalvia.bourseintel.util.JalaliCalendar
import com.salisalvia.bourseintel.util.PersianNormalizer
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
    fun `hot picks returns 4 cards per horizon and enforces caution badge below 75`() {
        val result = TseMarketSimulator.buildHotPicksResult()
        assertEquals(4, result.intradayHours.size)
        assertEquals(4, result.shortTermDays.size)
        assertEquals(4, result.mediumTerm45d.size)

        val allCards = result.intradayHours + result.shortTermDays + result.mediumTerm45d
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
            """{"market_regime":{"state":"CAUTIOUS_SIDEWAYS","summary_fa":"بازار متعادل"},"horizons":{"intraday_hours":[{"rank":1,"ins_code":"1","ticker":"فولاد","company_name":"فولاد مبارکه","current_price_rial":5480,"confluence_score":86,"safety_badge":"STRONG_CONVERGENCE","entry_zone_rial":[5400,5520],"target_rial":5800,"net_expected_profit_pct":4.6,"stop_loss_rial":5100,"action_label_fa":"خرید پله‌ای","short_reason_fa":"حجم بالا"}]}}"""
        )
        assertTrue(finalEvent is HotPicksSseEvent.FinalResult)
        val picks = (finalEvent as HotPicksSseEvent.FinalResult).result.intradayHours
        assertEquals(1, picks.size)
        assertEquals("فولاد", picks.first().ticker)
        assertEquals(SafetyBadge.STRONG_CONVERGENCE, picks.first().safetyBadge)
    }
}
