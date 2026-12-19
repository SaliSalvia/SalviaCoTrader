package com.salisalvia.bourseintel

import com.salisalvia.bourseintel.data.local.PortfolioLotEntity
import com.salisalvia.bourseintel.data.model.BuyerActionCode
import com.salisalvia.bourseintel.data.model.HolderActionCode
import com.salisalvia.bourseintel.data.model.ImpactDirection
import com.salisalvia.bourseintel.data.model.MarketType
import com.salisalvia.bourseintel.data.model.NewsSourceTier
import com.salisalvia.bourseintel.data.model.RiskLevel
import com.salisalvia.bourseintel.data.model.TrafficLight
import com.salisalvia.bourseintel.data.remote.BuyerCardDto
import com.salisalvia.bourseintel.data.remote.CandleDto
import com.salisalvia.bourseintel.data.remote.CodalReportDto
import com.salisalvia.bourseintel.data.remote.HolderCardDto
import com.salisalvia.bourseintel.data.remote.InstrumentDetailDto
import com.salisalvia.bourseintel.data.remote.InstrumentSearchDto
import com.salisalvia.bourseintel.data.remote.LedgerPerformanceDto
import com.salisalvia.bourseintel.data.remote.LedgerRecordDto
import com.salisalvia.bourseintel.data.remote.LiveMappers
import com.salisalvia.bourseintel.data.remote.Metrics3DDto
import com.salisalvia.bourseintel.data.remote.PortfolioHoldingDto
import com.salisalvia.bourseintel.data.remote.PortfolioSummaryDto
import com.salisalvia.bourseintel.data.remote.SseCodalDto
import com.salisalvia.bourseintel.data.remote.SseEvidenceDto
import com.salisalvia.bourseintel.data.remote.SseNewsDto
import com.salisalvia.bourseintel.data.remote.SymbolAnalysisDto
import com.salisalvia.bourseintel.data.simulator.TseMarketSimulator
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class LiveMappersTest {

    @Test
    fun `market type maps server enums and defaults unknown to bourse`() {
        assertEquals(MarketType.FARABOURSE, LiveMappers.mapMarketType("farabourse"))
        assertEquals(MarketType.ETF, LiveMappers.mapMarketType("ETF"))
        assertEquals(MarketType.ETF, LiveMappers.mapMarketType("FUND"))
        assertEquals(MarketType.BOURSE, LiveMappers.mapMarketType("BOURSE"))
        assertEquals(MarketType.BOURSE, LiveMappers.mapMarketType("UNKNOWN"))
    }

    @Test
    fun `search item uses only server values and never simulator catalog values`() {
        // insCode belongs to the offline simulator's "فولاد" row; live result must not inherit it.
        val dto = InstrumentSearchDto(
            insCode = "46348559193224090",
            ticker = "نماد-سرور",
            companyName = "",
            marketType = "FARABOURSE",
            sectorName = "بخش-سرور",
            currentPriceRial = 12_345L,
            dailyChangePct = -1.25
        )
        val mapped = LiveMappers.mapSearchItem(dto)
        assertEquals("نماد-سرور", mapped.ticker)
        assertEquals("نماد-سرور", mapped.companyName)
        assertEquals(MarketType.FARABOURSE, mapped.marketType)
        assertEquals("بخش-سرور", mapped.sectorName)
        assertEquals(12_345L, mapped.currentPriceRial)
        assertEquals(-1.25, mapped.dailyChangePct, 0.0001)

        val simulator = TseMarketSimulator.findByInsCode("46348559193224090")!!
        assertNotEquals(simulator.ticker, mapped.ticker)
        assertNotEquals(simulator.currentPriceRial, mapped.currentPriceRial)
        assertNotEquals(simulator.candles, mapped.candles)
        assertNotEquals(simulator.codalReports, mapped.codalReports)
        assertTrue(mapped.candles.isEmpty())
        assertTrue(mapped.codalReports.isEmpty())
    }

    @Test
    fun `search item maps missing server price and change to neutral zeros`() {
        val mapped = LiveMappers.mapSearchItem(
            InstrumentSearchDto(
                insCode = "999",
                ticker = "تست",
                companyName = "شرکت تست",
                marketType = "BOURSE",
                currentPriceRial = null,
                dailyChangePct = null
            )
        )
        assertEquals(0L, mapped.currentPriceRial)
        assertEquals(0.0, mapped.dailyChangePct, 0.0001)
        assertEquals("—", mapped.sectorName)
        assertEquals(0.0, mapped.pe, 0.0001)
    }

    @Test
    fun `analysis maps every server field including candles codal cards and evidence`() {
        val dto = fullAnalysisDto()
        val mapped = LiveMappers.mapAnalysis(dto)

        val inst = mapped.instrument
        assertEquals("777777", inst.insCode)
        assertEquals("سرور", inst.ticker)
        assertEquals("شرکت سروری", inst.companyName)
        assertEquals(MarketType.FARABOURSE, inst.marketType)
        assertEquals("صنعت سرور", inst.sectorName)
        assertEquals(8_765L, inst.currentPriceRial)
        assertEquals(1.5, inst.dailyChangePct, 0.0001)
        assertEquals(2.4, inst.volumeRatioToMonthly, 0.0001)
        assertEquals(1.8, inst.buyerPowerRatio, 0.0001)
        assertEquals(9.5, inst.realMoneyFlowBillionToman, 0.0001)
        assertEquals(6.2, inst.pe, 0.0001)
        assertEquals(7.1, inst.sectorPe, 0.0001)
        assertEquals(55.5, inst.rsi14, 0.0001)
        assertEquals(8_100L, inst.supportRial)
        assertEquals(9_900L, inst.resistanceRial)
        assertEquals(7_800L, inst.atrStopLossRial)
        assertEquals(87, inst.dataQualityPct)
        assertEquals(1, inst.candles.size)
        assertEquals("20261216", inst.candles[0].label)
        assertEquals(8_700L, inst.candles[0].open)
        assertEquals(8_900L, inst.candles[0].high)
        assertEquals(8_600L, inst.candles[0].low)
        assertEquals(8_800L, inst.candles[0].close)
        assertEquals(12.5, inst.candles[0].volumeMillion, 0.0001)
        assertEquals(1, inst.codalReports.size)
        assertEquals("گزارش سرور", inst.codalReports[0].title)
        assertEquals("آذر", inst.codalReports[0].period)
        assertEquals(21.5, inst.codalReports[0].salesGrowthPct, 0.0001)
        assertEquals("۱۴۰۵/۰۹/۲۵", inst.codalReports[0].dateJalali)

        assertEquals(82, mapped.metrics3D.dataQualityPct)
        assertEquals(79, mapped.metrics3D.confluenceScore)
        assertEquals(RiskLevel.LOW, mapped.metrics3D.riskLevel)

        val buyer = mapped.buyerCard
        assertEquals(BuyerActionCode.SCALE_IN, buyer.actionCode)
        assertEquals(8_600L, buyer.entryLowRial)
        assertEquals(8_900L, buyer.entryHighRial)
        assertEquals(30, buyer.step1Pct)
        assertEquals(70, buyer.step2Pct)
        assertEquals(7_800L, buyer.stopLossRial)
        assertEquals(9_900L, buyer.targetRial)
        assertEquals(5.5, buyer.netExpectedProfitPct, 0.0001)
        assertEquals("دلیل خرید سرور", buyer.rationaleFa)
        assertEquals("هشدار سرور", buyer.guardrailNoteFa)
        assertEquals("خلاصه تکنیکال سرور", buyer.evidence.technicalSummary)
        assertEquals("سرور", buyer.evidence.symbolTicker)

        val holder = mapped.holderCard
        assertTrue(holder.isOwned)
        assertEquals(500L, holder.quantity)
        assertEquals(8_000L, holder.avgBuyPriceRial)
        assertEquals(8_100L, holder.breakEvenPriceRial)
        assertEquals(3_500L, holder.netPnlRial)
        assertEquals(0.85, holder.netPnlPct, 0.0001)
        assertEquals(HolderActionCode.HOLD_MEDIUM, holder.actionCode)
        assertEquals(7_900L, holder.trailingStopRial)
        assertTrue(holder.averagingDownLocked)
        assertEquals("اخطار سرور", holder.averagingDownWarningFa)
        assertEquals("دلیل نگهداری سرور", holder.rationaleFa)
        assertEquals("گزارش کدال سرور", holder.evidence.fundamentalCodal.summary)
        assertEquals("https://codal.ir/server", holder.evidence.fundamentalCodal.codalUrl)
    }

    @Test
    fun `analysis without instrument detail uses empty lists and neutral values not simulator data`() {
        // Same ins_code as simulator "فولاد"; server sent no instrument block.
        val dto = SymbolAnalysisDto(
            insCode = "46348559193224090",
            ticker = "فولاد-سرور",
            companyName = "",
            marketType = "BOURSE",
            currentPriceRial = 0L,
            dailyChangePct = 0.0,
            metrics3d = Metrics3DDto(),
            buyerCard = BuyerCardDto(),
            holderCard = HolderCardDto(),
            instrument = null
        )
        val mapped = LiveMappers.mapAnalysis(dto)
        val inst = mapped.instrument
        assertEquals("فولاد-سرور", inst.ticker)
        assertEquals("فولاد-سرور", inst.companyName)
        assertEquals("—", inst.sectorName)
        assertEquals(1L, inst.currentPriceRial) // coerceAtLeast(1) — never a simulated price
        assertEquals(0.0, inst.pe, 0.0001)
        assertEquals(0.0, inst.sectorPe, 0.0001)
        assertEquals(0L, inst.supportRial)
        assertEquals(0L, inst.resistanceRial)
        assertEquals(0L, inst.atrStopLossRial)
        assertTrue(inst.candles.isEmpty())
        assertTrue(inst.codalReports.isEmpty())
        assertEquals(BuyerActionCode.WAIT, mapped.buyerCard.actionCode)
        assertEquals(HolderActionCode.HOLD_SHORT, mapped.holderCard.actionCode)
        assertEquals(RiskLevel.MEDIUM, mapped.metrics3D.riskLevel)

        val simulator = TseMarketSimulator.findByInsCode("46348559193224090")!!
        assertTrue(simulator.candles.isNotEmpty())
        assertTrue(simulator.codalReports.isNotEmpty())
        assertFalse(inst.candles.containsAll(simulator.candles))
    }

    @Test
    fun `analysis unknown enums and blank ticker fall back safely`() {
        val mapped = LiveMappers.mapAnalysis(
            SymbolAnalysisDto(
                insCode = "1",
                ticker = " ",
                companyName = " ",
                marketType = "???",
                currentPriceRial = 5_000L,
                dailyChangePct = 2.0,
                metrics3d = Metrics3DDto(dataQualityPct = 140, confluenceScore = -5, riskLevel = "???"),
                buyerCard = BuyerCardDto(actionCode = "NOT_A_CODE", entryZoneRial = emptyList()),
                holderCard = HolderCardDto(actionCode = "NOT_A_CODE"),
                instrument = InstrumentDetailDto(
                    atrStopLossRial = 4_500L,
                    resistanceRial = 6_000L,
                    dataQualityPct = 61
                )
            )
        )
        assertEquals("—", mapped.instrument.ticker)
        assertEquals("—", mapped.instrument.companyName)
        assertEquals(MarketType.BOURSE, mapped.instrument.marketType)
        assertEquals("—", mapped.instrument.sectorName)
        assertEquals(100, mapped.metrics3D.dataQualityPct)
        assertEquals(0, mapped.metrics3D.confluenceScore)
        assertEquals(RiskLevel.MEDIUM, mapped.metrics3D.riskLevel)
        assertEquals(BuyerActionCode.WAIT, mapped.buyerCard.actionCode)
        assertEquals(5_000L, mapped.buyerCard.entryLowRial)
        assertEquals(5_000L, mapped.buyerCard.entryHighRial)
        assertEquals(4_500L, mapped.buyerCard.stopLossRial)
        assertEquals(6_000L, mapped.buyerCard.targetRial)
        assertEquals(HolderActionCode.HOLD_SHORT, mapped.holderCard.actionCode)
    }

    @Test
    fun `evidence maps server news and safe placeholders for blank fields`() {
        val bundle = LiveMappers.mapEvidence(
            SseEvidenceDto(
                technicalSummary = " ",
                orderbookFlowSummary = "ورود پول حقیقی سرور",
                fundamentalCodal = SseCodalDto(summary = "", codalUrl = ""),
                newsAndRumors = listOf(
                    SseNewsDto(
                        title = "خبر رسمی",
                        tier = "OFFICIAL_CODAL",
                        impact = "POSITIVE",
                        url = "https://codal.ir/1",
                        corroborationCount = 3
                    ),
                    SseNewsDto(
                        title = "خبر نامعتبر",
                        tier = "BAD",
                        impact = "BAD",
                        url = "https://example.com",
                        corroborationCount = 1
                    )
                ),
                invalidationAndRisk = ""
            ),
            ticker = "سرور"
        )
        assertEquals("سرور", bundle.symbolTicker)
        assertEquals("داده تکنیکال در دسترس نیست.", bundle.technicalSummary)
        assertEquals("ورود پول حقیقی سرور", bundle.orderbookFlowSummary)
        assertEquals("گزارش کدال در دسترس نیست.", bundle.fundamentalCodal.summary)
        assertEquals("https://codal.ir", bundle.fundamentalCodal.codalUrl)
        assertEquals("رعایت حد ضرر ATR الزامی است.", bundle.invalidationAndRisk)
        assertEquals(2, bundle.newsAndRumors.size)
        assertEquals(NewsSourceTier.OFFICIAL_CODAL, bundle.newsAndRumors[0].tier)
        assertEquals(ImpactDirection.POSITIVE, bundle.newsAndRumors[0].impact)
        assertEquals(3, bundle.newsAndRumors[0].corroborationCount)
        assertEquals(NewsSourceTier.UNVERIFIED_RUMOR, bundle.newsAndRumors[1].tier)
        assertEquals(ImpactDirection.NEUTRAL, bundle.newsAndRumors[1].impact)

        val missing = LiveMappers.mapEvidence(null, "خالی")
        assertTrue(missing.newsAndRumors.isEmpty())
        assertEquals("داده تابلو در دسترس نیست.", missing.orderbookFlowSummary)
    }

    @Test
    fun `portfolio summary maps server holdings and local lot ids`() {
        val localLots = listOf(
            PortfolioLotEntity(
                id = 11,
                insCode = "777777",
                ticker = "سرور",
                companyName = "شرکت سروری",
                quantity = 500,
                buyPriceRial = 8_000,
                feePaidRial = 1_000,
                buyDateEpoch = 1_700_000_000_000L
            ),
            PortfolioLotEntity(
                id = 12,
                insCode = "777777",
                ticker = "سرور",
                companyName = "شرکت سروری",
                quantity = 100,
                buyPriceRial = 8_100,
                feePaidRial = 200,
                buyDateEpoch = 1_700_000_100_000L
            )
        )
        val dto = PortfolioSummaryDto(
            totalValueRial = 5_280_000L,
            totalInvestedRial = 4_810_000L,
            totalNetPnlRial = 470_000L,
            totalNetPnlPct = 9.77,
            weeklyCommissionsPaidRial = 1_200L,
            holdings = listOf(
                PortfolioHoldingDto(
                    insCode = "777777",
                    ticker = "سرور",
                    companyName = "شرکت سروری",
                    quantity = 600,
                    avgBuyPriceRial = 8_016,
                    currentPriceRial = 8_800,
                    currentValueRial = 5_280_000,
                    breakEvenPriceRial = 8_116,
                    netPnlRial = 470_000,
                    netPnlPct = 9.77,
                    paidFeesRial = 1_200,
                    actionCode = "PARTIAL_SELL",
                    averagingDownLocked = false,
                    evidence = SseEvidenceDto(technicalSummary = "خلاصه سرور")
                ),
                PortfolioHoldingDto(
                    insCode = "888888",
                    ticker = "قفل",
                    companyName = "",
                    quantity = 10,
                    avgBuyPriceRial = 1_000,
                    currentPriceRial = 900,
                    currentValueRial = 9_000,
                    breakEvenPriceRial = 1_013,
                    netPnlRial = -1_130,
                    netPnlPct = -11.3,
                    paidFeesRial = 50,
                    actionCode = "EXIT_FAST",
                    averagingDownLocked = true,
                    evidence = null
                )
            )
        )
        val mapped = LiveMappers.mapPortfolioSummary(dto, localLots)
        assertEquals(5_280_000L, mapped.totalValueRial)
        assertEquals(4_810_000L, mapped.totalInvestedRial)
        assertEquals(470_000L, mapped.totalNetPnlRial)
        assertEquals(9.77, mapped.totalNetPnlPct, 0.0001)
        assertEquals(1_200L, mapped.weeklyCommissionsPaidRial)
        assertEquals(2, mapped.holdings.size)

        val first = mapped.holdings[0]
        assertEquals(HolderActionCode.PARTIAL_SELL, first.actionCode)
        assertEquals(TrafficLight.AMBER, first.trafficLight)
        assertEquals(listOf(11L, 12L), first.lotIds)
        assertEquals("خلاصه سرور", first.evidence.technicalSummary)
        assertFalse(first.averagingDownLocked)

        val second = mapped.holdings[1]
        assertEquals("قفل", second.companyName)
        assertEquals(HolderActionCode.EXIT_FAST, second.actionCode)
        assertEquals(TrafficLight.RED, second.trafficLight)
        assertTrue(second.lotIds.isEmpty())
        assertTrue(second.averagingDownLocked)
    }

    @Test
    fun `ledger maps server records labels and jalali dates`() {
        val dto = LedgerPerformanceDto(
            totalRecommendations = 2,
            evaluatedCount = 1,
            winRatePct = 50.0,
            avg5dReturnPct = 1.5,
            avg20dReturnPct = 4.2,
            avg60dReturnPct = 7.0,
            tedpix20dBenchmarkPct = 2.0,
            alphaVsIndexPct = 2.2,
            records = listOf(
                LedgerRecordDto(
                    id = "rec-1",
                    sourceType = "HOT_PICK_SHORT",
                    insCode = "777777",
                    ticker = "سرور",
                    actionCode = "BUY_NOW",
                    confluenceScore = 88,
                    eval5dReturnPct = 3.5,
                    eval20dReturnPct = 8.0,
                    eval60dReturnPct = 12.0,
                    benchmark20dPct = 2.5,
                    createdAt = "2026-12-16T10:30:00Z"
                ),
                LedgerRecordDto(
                    id = "",
                    sourceType = "ANALYSIS",
                    insCode = "999",
                    ticker = "",
                    actionCode = "WAIT",
                    confluenceScore = 60,
                    eval5dReturnPct = null,
                    eval20dReturnPct = null,
                    eval60dReturnPct = null,
                    benchmark20dPct = null,
                    createdAt = "bad-date"
                )
            )
        )
        val mapped = LiveMappers.mapLedger(dto)
        assertEquals(50.0, mapped.winRatePct, 0.0001)
        assertEquals(1.5, mapped.avg5dReturnPct, 0.0001)
        assertEquals(4.2, mapped.avg20dReturnPct, 0.0001)
        assertEquals(7.0, mapped.avg60dReturnPct, 0.0001)
        assertEquals(2.0, mapped.tedpix20dBenchmarkPct, 0.0001)
        assertEquals(2.2, mapped.alphaVsIndexPct, 0.0001)
        assertEquals(2, mapped.records.size)

        val first = mapped.records[0]
        assertEquals("rec-1", first.id)
        assertEquals("پیشنهاد کوتاه‌مدت", first.sourceLabelFa)
        assertEquals("سرور", first.ticker)
        assertEquals("ورود سریع", first.actionLabelFa)
        assertEquals(88, first.confluenceScore)
        assertEquals("۱۴۰۵/۰۹/۲۵", first.dateJalali)
        assertEquals(3.5, first.eval5dPct, 0.0001)
        assertEquals(8.0, first.eval20dPct, 0.0001)
        assertEquals(12.0, first.eval60dPct, 0.0001)
        assertEquals(2.5, first.benchmark20dPct, 0.0001)

        val second = mapped.records[1]
        assertEquals("999_bad-date", second.id)
        assertEquals("تحلیل تک‌سهم", second.sourceLabelFa)
        assertEquals("999", second.ticker)
        assertEquals("دست نگه دار (صبر)", second.actionLabelFa)
        assertEquals("bad-date", second.dateJalali)
        assertEquals(0.0, second.eval5dPct, 0.0001)
        assertEquals(0.0, second.eval60dPct, 0.0001)
    }

    private fun fullAnalysisDto() = SymbolAnalysisDto(
        insCode = "777777",
        ticker = "سرور",
        companyName = "شرکت سروری",
        marketType = "FARABOURSE",
        currentPriceRial = 8_765L,
        dailyChangePct = 1.5,
        metrics3d = Metrics3DDto(
            dataQualityPct = 82,
            confluenceScore = 79,
            riskLevel = "LOW"
        ),
        buyerCard = BuyerCardDto(
            actionCode = "SCALE_IN",
            entryZoneRial = listOf(8_600L, 8_900L),
            step1Pct = 30,
            step2Pct = 70,
            stopLossRial = 7_800L,
            targetRial = 9_900L,
            netExpectedProfitPct = 5.5,
            rationaleFa = "دلیل خرید سرور",
            guardrailNoteFa = "هشدار سرور",
            evidence = SseEvidenceDto(
                technicalSummary = "خلاصه تکنیکال سرور",
                orderbookFlowSummary = "خلاصه تابلو سرور",
                fundamentalCodal = SseCodalDto(
                    summary = "خلاصه کدال سرور",
                    codalUrl = "https://codal.ir/buyer"
                ),
                newsAndRumors = listOf(
                    SseNewsDto(
                        title = "خبر خریدار",
                        tier = "CREDIBLE_MEDIA",
                        impact = "POSITIVE",
                        url = "https://sena.ir/1",
                        corroborationCount = 2
                    )
                ),
                invalidationAndRisk = "ریسک خریدار"
            )
        ),
        holderCard = HolderCardDto(
            isOwned = true,
            quantity = 500L,
            avgBuyPriceRial = 8_000L,
            breakEvenPriceRial = 8_100L,
            netPnlRial = 3_500L,
            netPnlPct = 0.85,
            actionCode = "HOLD_MEDIUM",
            trailingStopRial = 7_900L,
            averagingDownLocked = true,
            averagingDownWarningFa = "اخطار سرور",
            rationaleFa = "دلیل نگهداری سرور",
            evidence = SseEvidenceDto(
                technicalSummary = "تکنیکال دارنده",
                orderbookFlowSummary = "تابلو دارنده",
                fundamentalCodal = SseCodalDto(
                    summary = "گزارش کدال سرور",
                    codalUrl = "https://codal.ir/server"
                ),
                newsAndRumors = emptyList(),
                invalidationAndRisk = "ریسک دارنده"
            )
        ),
        instrument = InstrumentDetailDto(
            sectorName = "صنعت سرور",
            pe = 6.2,
            sectorPe = 7.1,
            rsi14 = 55.5,
            supportRial = 8_100L,
            resistanceRial = 9_900L,
            atrStopLossRial = 7_800L,
            volumeRatio = 2.4,
            buyerPowerRatio = 1.8,
            realMoneyFlowBillionToman = 9.5,
            dataQualityPct = 87,
            candles = listOf(
                CandleDto(
                    label = "20261216",
                    open = 8_700.0,
                    high = 8_900.4,
                    low = 8_600.2,
                    close = 8_800.0,
                    volumeMillion = 12.5
                )
            ),
            codalReports = listOf(
                CodalReportDto(
                    title = "گزارش سرور",
                    period = "آذر",
                    salesGrowthPct = 21.5,
                    dateJalali = "۱۴۰۵/۰۹/۲۵",
                    url = "https://codal.ir/report"
                )
            )
        )
    )
}
