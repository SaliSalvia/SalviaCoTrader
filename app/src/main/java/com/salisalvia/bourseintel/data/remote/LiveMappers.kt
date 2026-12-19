package com.salisalvia.bourseintel.data.remote

import com.salisalvia.bourseintel.data.local.PortfolioLotEntity
import com.salisalvia.bourseintel.data.model.BuyerActionCode
import com.salisalvia.bourseintel.data.model.BuyerCard
import com.salisalvia.bourseintel.data.model.CandlePoint
import com.salisalvia.bourseintel.data.model.CodalEvidence
import com.salisalvia.bourseintel.data.model.CodalReportRow
import com.salisalvia.bourseintel.data.model.EvidenceBundle
import com.salisalvia.bourseintel.data.model.HolderActionCode
import com.salisalvia.bourseintel.data.model.HolderCard
import com.salisalvia.bourseintel.data.model.ImpactDirection
import com.salisalvia.bourseintel.data.model.InstrumentInfo
import com.salisalvia.bourseintel.data.model.LedgerPerformanceSummary
import com.salisalvia.bourseintel.data.model.LedgerRecord
import com.salisalvia.bourseintel.data.model.MarketType
import com.salisalvia.bourseintel.data.model.Metrics3D
import com.salisalvia.bourseintel.data.model.NewsRumorItem
import com.salisalvia.bourseintel.data.model.NewsSourceTier
import com.salisalvia.bourseintel.data.model.PortfolioHoldingView
import com.salisalvia.bourseintel.data.model.PortfolioSummary
import com.salisalvia.bourseintel.data.model.RiskLevel
import com.salisalvia.bourseintel.data.model.SymbolAnalysisResult
import com.salisalvia.bourseintel.data.model.TrafficLight
import com.salisalvia.bourseintel.util.JalaliCalendar
import com.salisalvia.bourseintel.util.PersianNormalizer
import kotlin.math.roundToLong

/**
 * Maps JSON DTOs returned by the live FastAPI backend into the app's domain models.
 *
 * Live mode is server-only: these mappers never read the offline simulator catalog and never
 * invent market prices, candles, Codal reports or P/E values. Missing server fields stay at
 * neutral placeholders / explicit "not available" messages.
 */
object LiveMappers {

    fun mapMarketType(raw: String): MarketType = when (raw.uppercase()) {
        "FARABOURSE" -> MarketType.FARABOURSE
        "ETF", "FUND" -> MarketType.ETF
        else -> MarketType.BOURSE
    }

    fun mapEvidence(dto: SseEvidenceDto?, ticker: String): EvidenceBundle {
        val ev = dto
        return EvidenceBundle(
            symbolTicker = ticker,
            technicalSummary = ev?.technicalSummary?.takeIf { it.isNotBlank() } ?: "داده تکنیکال در دسترس نیست.",
            orderbookFlowSummary = ev?.orderbookFlowSummary?.takeIf { it.isNotBlank() } ?: "داده تابلو در دسترس نیست.",
            fundamentalCodal = CodalEvidence(
                summary = ev?.fundamentalCodal?.summary?.takeIf { it.isNotBlank() } ?: "گزارش کدال در دسترس نیست.",
                codalUrl = ev?.fundamentalCodal?.codalUrl?.takeIf { it.isNotBlank() } ?: "https://codal.ir"
            ),
            newsAndRumors = ev?.newsAndRumors?.map { n ->
                NewsRumorItem(
                    title = n.title,
                    tier = runCatching { NewsSourceTier.valueOf(n.tier) }
                        .getOrDefault(NewsSourceTier.UNVERIFIED_RUMOR),
                    impact = runCatching { ImpactDirection.valueOf(n.impact) }
                        .getOrDefault(ImpactDirection.NEUTRAL),
                    url = n.url,
                    corroborationCount = n.corroborationCount
                )
            }.orEmpty(),
            invalidationAndRisk = ev?.invalidationAndRisk?.takeIf { it.isNotBlank() } ?: "رعایت حد ضرر ATR الزامی است."
        )
    }

    fun mapSearchItem(dto: InstrumentSearchDto): InstrumentInfo {
        val price = dto.currentPriceRial ?: 0L
        val change = dto.dailyChangePct ?: 0.0
        return InstrumentInfo(
            insCode = dto.insCode,
            ticker = dto.ticker,
            companyName = dto.companyName.ifBlank { dto.ticker },
            marketType = mapMarketType(dto.marketType),
            sectorName = dto.sectorName?.takeIf { it.isNotBlank() } ?: "—",
            currentPriceRial = price,
            dailyChangePct = change,
            volumeRatioToMonthly = 0.0,
            buyerPowerRatio = 0.0,
            realMoneyFlowBillionToman = 0.0,
            pe = 0.0,
            sectorPe = 0.0,
            rsi14 = 0.0,
            supportRial = 0L,
            resistanceRial = 0L,
            atrStopLossRial = 0L,
            evidence = mapEvidence(null, dto.ticker)
        )
    }

    fun mapAnalysis(dto: SymbolAnalysisDto): SymbolAnalysisResult {
        val detail = dto.instrument ?: InstrumentDetailDto()
        val price = dto.currentPriceRial.coerceAtLeast(1L)
        val ticker = dto.ticker.ifBlank { "—" }
        val buyerEvidence = mapEvidence(dto.buyerCard.evidence, ticker)
        val holderEvidence = mapEvidence(dto.holderCard.evidence, ticker)

        // Server candles only. If the server sent none, the app shows no chart (never simulator candles).
        val candles = detail.candles.map { c ->
            CandlePoint(
                label = c.label,
                open = c.open.roundToLong(),
                high = c.high.roundToLong(),
                low = c.low.roundToLong(),
                close = c.close.roundToLong(),
                volumeMillion = c.volumeMillion
            )
        }

        // Server Codal rows only. No simulator fallback.
        val codalReports = detail.codalReports.map { r ->
            CodalReportRow(
                title = r.title,
                period = r.period,
                salesGrowthPct = r.salesGrowthPct,
                dateJalali = r.dateJalali,
                url = r.url
            )
        }

        val instrument = InstrumentInfo(
            insCode = dto.insCode,
            ticker = ticker,
            companyName = dto.companyName.ifBlank { ticker },
            marketType = mapMarketType(dto.marketType),
            sectorName = detail.sectorName.ifBlank { "—" },
            currentPriceRial = price,
            dailyChangePct = dto.dailyChangePct,
            volumeRatioToMonthly = detail.volumeRatio,
            buyerPowerRatio = detail.buyerPowerRatio,
            realMoneyFlowBillionToman = detail.realMoneyFlowBillionToman,
            pe = detail.pe ?: 0.0,
            sectorPe = detail.sectorPe ?: 0.0,
            rsi14 = detail.rsi14,
            supportRial = detail.supportRial,
            resistanceRial = detail.resistanceRial,
            atrStopLossRial = detail.atrStopLossRial,
            dataQualityPct = detail.dataQualityPct,
            candles = candles,
            codalReports = codalReports,
            evidence = buyerEvidence
        )

        val riskLevel = runCatching { RiskLevel.valueOf(dto.metrics3d.riskLevel.uppercase()) }
            .getOrDefault(RiskLevel.MEDIUM)
        val metrics3D = Metrics3D(
            dataQualityPct = dto.metrics3d.dataQualityPct.coerceIn(0, 100),
            confluenceScore = dto.metrics3d.confluenceScore.coerceIn(0, 100),
            riskLevel = riskLevel
        )

        val buyerAction = runCatching { BuyerActionCode.valueOf(dto.buyerCard.actionCode) }
            .getOrDefault(BuyerActionCode.WAIT)
        val entryLow = dto.buyerCard.entryZoneRial.getOrNull(0) ?: price
        val entryHigh = dto.buyerCard.entryZoneRial.getOrNull(1) ?: price
        val buyerCard = BuyerCard(
            actionCode = buyerAction,
            entryLowRial = entryLow,
            entryHighRial = entryHigh,
            step1Pct = dto.buyerCard.step1Pct,
            step2Pct = dto.buyerCard.step2Pct,
            stopLossRial = dto.buyerCard.stopLossRial.takeIf { it > 0L } ?: detail.atrStopLossRial,
            targetRial = dto.buyerCard.targetRial.takeIf { it > 0L } ?: detail.resistanceRial,
            netExpectedProfitPct = dto.buyerCard.netExpectedProfitPct,
            rationaleFa = dto.buyerCard.rationaleFa,
            guardrailNoteFa = dto.buyerCard.guardrailNoteFa,
            evidence = buyerEvidence
        )

        val holderAction = runCatching { HolderActionCode.valueOf(dto.holderCard.actionCode) }
            .getOrDefault(HolderActionCode.HOLD_SHORT)
        val holderCard = HolderCard(
            isOwned = dto.holderCard.isOwned,
            quantity = dto.holderCard.quantity,
            avgBuyPriceRial = dto.holderCard.avgBuyPriceRial,
            breakEvenPriceRial = dto.holderCard.breakEvenPriceRial,
            netPnlRial = dto.holderCard.netPnlRial,
            netPnlPct = dto.holderCard.netPnlPct,
            actionCode = holderAction,
            trailingStopRial = dto.holderCard.trailingStopRial,
            averagingDownLocked = dto.holderCard.averagingDownLocked,
            averagingDownWarningFa = dto.holderCard.averagingDownWarningFa,
            rationaleFa = dto.holderCard.rationaleFa,
            evidence = holderEvidence
        )

        return SymbolAnalysisResult(
            instrument = instrument,
            metrics3D = metrics3D,
            buyerCard = buyerCard,
            holderCard = holderCard
        )
    }

    fun mapPortfolioSummary(dto: PortfolioSummaryDto, localLots: List<PortfolioLotEntity>): PortfolioSummary {
        val holdings = dto.holdings.map { h ->
            val action = runCatching { HolderActionCode.valueOf(h.actionCode) }
                .getOrDefault(HolderActionCode.HOLD_SHORT)
            val light = when {
                h.averagingDownLocked -> TrafficLight.RED
                action == HolderActionCode.PARTIAL_SELL -> TrafficLight.AMBER
                action == HolderActionCode.EXIT_FAST -> TrafficLight.RED
                else -> TrafficLight.GREEN
            }
            PortfolioHoldingView(
                insCode = h.insCode,
                ticker = h.ticker,
                companyName = h.companyName.ifBlank { h.ticker },
                totalQuantity = h.quantity,
                avgBuyPriceRial = h.avgBuyPriceRial,
                currentPriceRial = h.currentPriceRial,
                currentValueRial = h.currentValueRial,
                breakEvenPriceRial = h.breakEvenPriceRial,
                netPnlRial = h.netPnlRial,
                netPnlPct = h.netPnlPct,
                paidFeesRial = h.paidFeesRial,
                actionCode = action,
                averagingDownLocked = h.averagingDownLocked,
                trafficLight = light,
                shortAdviceFa = if (h.averagingDownLocked) {
                    "منع میانگین‌کم‌کردن در ضرر • آماده خروج در پولبک"
                } else {
                    action.labelFa
                },
                lotIds = localLots.filter { it.insCode == h.insCode }.map { it.id },
                evidence = mapEvidence(h.evidence, h.ticker)
            )
        }
        return PortfolioSummary(
            totalValueRial = dto.totalValueRial,
            totalInvestedRial = dto.totalInvestedRial,
            totalNetPnlRial = dto.totalNetPnlRial,
            totalNetPnlPct = dto.totalNetPnlPct,
            weeklyCommissionsPaidRial = dto.weeklyCommissionsPaidRial,
            holdings = holdings
        )
    }

    fun mapLedger(dto: LedgerPerformanceDto): LedgerPerformanceSummary {
        val records = dto.records.map { r ->
            LedgerRecord(
                id = r.id.ifBlank { "${r.insCode}_${r.createdAt}" },
                sourceLabelFa = sourceLabel(r.sourceType),
                ticker = r.ticker.ifBlank { r.insCode },
                actionLabelFa = actionLabel(r.actionCode),
                confluenceScore = r.confluenceScore,
                dateJalali = jalaliDateFromIso(r.createdAt),
                eval5dPct = r.eval5dReturnPct ?: 0.0,
                eval20dPct = r.eval20dReturnPct ?: 0.0,
                eval60dPct = r.eval60dReturnPct ?: 0.0,
                benchmark20dPct = r.benchmark20dPct ?: 0.0
            )
        }
        return LedgerPerformanceSummary(
            winRatePct = dto.winRatePct,
            avg5dReturnPct = dto.avg5dReturnPct,
            avg20dReturnPct = dto.avg20dReturnPct,
            avg60dReturnPct = dto.avg60dReturnPct,
            tedpix20dBenchmarkPct = dto.tedpix20dBenchmarkPct,
            alphaVsIndexPct = dto.alphaVsIndexPct,
            records = records
        )
    }

    private fun sourceLabel(sourceType: String): String = when (sourceType.uppercase()) {
        "HOT_PICK_INTRADAY" -> "پیشنهاد چند ساعته"
        "HOT_PICK_SHORT" -> "پیشنهاد کوتاه‌مدت"
        "HOT_PICK_MEDIUM" -> "پیشنهاد میان‌مدت"
        "SYMBOL_CHECK", "ANALYSIS" -> "تحلیل تک‌سهم"
        else -> "پیشنهاد سیستم"
    }

    private fun actionLabel(code: String): String = when (code.uppercase()) {
        "BUY_NOW" -> "ورود سریع"
        "SCALE_IN" -> "خرید پله‌ای"
        "BUY_PULLBACK" -> "کمین در اصلاح"
        "WAIT" -> "دست نگه دار (صبر)"
        "AVOID" -> "پرهیز قطعی"
        "HOLD_SHORT" -> "نگهداری کوتاه‌مدت"
        "HOLD_MEDIUM" -> "نگهداری میان‌مدت"
        "SCALE_IN_SAFE" -> "اضافه‌کردن امن"
        "PARTIAL_SELL" -> "فروش پله‌ای (سیو سود)"
        "EXIT_FAST" -> "خروج سریع / حد ضرر"
        "STRONG_CONVERGENCE" -> "هم‌گرایی قوی"
        "CAUTION_BEST_AVAILABLE" -> "احتیاط زیر حد نصاب"
        else -> code.ifBlank { "—" }
    }

    private fun jalaliDateFromIso(iso: String): String {
        val datePart = iso.take(10)
        val parts = datePart.split("-")
        if (parts.size == 3) {
            val gy = parts[0].toIntOrNull()
            val gm = parts[1].toIntOrNull()
            val gd = parts[2].toIntOrNull()
            if (gy != null && gm != null && gd != null && gm in 1..12 && gd in 1..31) {
                val (jy, jm, jd) = JalaliCalendar.gregorianToJalali(gy, gm, gd)
                return PersianNormalizer.toPersianDigits(String.format("%04d/%02d/%02d", jy, jm, jd))
            }
        }
        return datePart.ifBlank { "—" }
    }
}
