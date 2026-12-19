package com.salisalvia.bourseintel.data.model

enum class MarketType(val labelFa: String) {
    BOURSE("بورس"),
    FARABOURSE("فرابورس"),
    ETF("صندوق ETF")
}

enum class NewsSourceTier(val labelFa: String) {
    OFFICIAL_CODAL("تایید رسمی کدال"),
    CREDIBLE_MEDIA("رسانه معتبر"),
    UNVERIFIED_RUMOR("شایعه تاییدنشده"),
    CONTRADICTED("ردشده توسط کدال")
}

enum class ImpactDirection(val labelFa: String) {
    POSITIVE("مثبت"),
    NEGATIVE("منفی"),
    NEUTRAL("خنثی")
}

data class CodalEvidence(
    val summary: String,
    val codalUrl: String
)

data class NewsRumorItem(
    val title: String,
    val tier: NewsSourceTier,
    val impact: ImpactDirection,
    val url: String,
    val corroborationCount: Int = 1
)

data class EvidenceBundle(
    val symbolTicker: String,
    val technicalSummary: String,
    val orderbookFlowSummary: String,
    val fundamentalCodal: CodalEvidence,
    val newsAndRumors: List<NewsRumorItem>,
    val invalidationAndRisk: String
)

data class CandlePoint(
    val label: String,
    val open: Long,
    val high: Long,
    val low: Long,
    val close: Long,
    val volumeMillion: Double
)

data class CodalReportRow(
    val title: String,
    val period: String,
    val salesGrowthPct: Double,
    val dateJalali: String,
    val url: String
)

data class InstrumentInfo(
    val insCode: String,
    val ticker: String,
    val companyName: String,
    val marketType: MarketType,
    val sectorName: String,
    val currentPriceRial: Long,
    val dailyChangePct: Double,
    val volumeRatioToMonthly: Double,
    val buyerPowerRatio: Double,
    val realMoneyFlowBillionToman: Double,
    val pe: Double,
    val sectorPe: Double,
    val rsi14: Double,
    val supportRial: Long,
    val resistanceRial: Long,
    val atrStopLossRial: Long,
    val isHalted: Boolean = false,
    val isBuyQueueLocked: Boolean = false,
    val isSellQueueLocked: Boolean = false,
    val isDowntrend: Boolean = false,
    val isCodalNegative: Boolean = false,
    val dataQualityPct: Int = 94,
    val techScore: Int = 80,
    val fundScore: Int = 78,
    val newsScore: Int = 72,
    val macroScore: Int = 75,
    val flowScore: Int = 80,
    val rrScore: Int = 82,
    val candles: List<CandlePoint> = emptyList(),
    val codalReports: List<CodalReportRow> = emptyList(),
    val evidence: EvidenceBundle
)

enum class RiskLevel(val labelFa: String) {
    LOW("کم‌ریسک"),
    MEDIUM("متوسط"),
    HIGH("پرریسک")
}

data class Metrics3D(
    val dataQualityPct: Int,
    val confluenceScore: Int,
    val riskLevel: RiskLevel
)

enum class BuyerActionCode(val labelFa: String) {
    BUY_NOW("ورود سریع"),
    SCALE_IN("خرید پله‌ای"),
    BUY_PULLBACK("کمین در اصلاح"),
    WAIT("دست نگه دار (صبر)"),
    AVOID("پرهیز قطعی")
}

enum class HolderActionCode(val labelFa: String) {
    HOLD_SHORT("نگهداری کوتاه‌مدت"),
    HOLD_MEDIUM("نگهداری میان‌مدت"),
    SCALE_IN_SAFE("اضافه‌کردن امن"),
    PARTIAL_SELL("فروش پله‌ای (سیو سود)"),
    EXIT_FAST("خروج سریع / حد ضرر")
}

data class BuyerCard(
    val actionCode: BuyerActionCode,
    val entryLowRial: Long,
    val entryHighRial: Long,
    val step1Pct: Int,
    val step2Pct: Int,
    val stopLossRial: Long,
    val targetRial: Long,
    val netExpectedProfitPct: Double,
    val rationaleFa: String,
    val guardrailNoteFa: String?,
    val evidence: EvidenceBundle
)

data class HolderCard(
    val isOwned: Boolean,
    val quantity: Long,
    val avgBuyPriceRial: Long,
    val breakEvenPriceRial: Long,
    val netPnlRial: Long,
    val netPnlPct: Double,
    val actionCode: HolderActionCode,
    val trailingStopRial: Long,
    val averagingDownLocked: Boolean,
    val averagingDownWarningFa: String?,
    val rationaleFa: String,
    val evidence: EvidenceBundle
)

data class SymbolAnalysisResult(
    val instrument: InstrumentInfo,
    val metrics3D: Metrics3D,
    val buyerCard: BuyerCard,
    val holderCard: HolderCard
)

enum class HotPickHorizon(val titleFa: String, val subtitleFa: String) {
    INTRADAY_HOURS("چند ساعته", "همان‌روز / T+1"),
    SHORT_TERM_DAYS("کوتاه‌مدت", "۳ تا ۱۰ روز کاری"),
    MEDIUM_TERM_45D("میان‌مدت", "۱۵ تا ۴۵ روز کاری")
}

enum class SafetyBadge(val labelFa: String) {
    STRONG_CONVERGENCE("هم‌گرایی قوی"),
    CAUTION_BEST_AVAILABLE("بهترینِ موجود — احتیاط زیر حد نصاب")
}

data class HotPickCard(
    val rank: Int,
    val insCode: String,
    val ticker: String,
    val companyName: String,
    val currentPriceRial: Long,
    val confluenceScore: Int,
    val safetyBadge: SafetyBadge,
    val entryLowRial: Long,
    val entryHighRial: Long,
    val targetRial: Long,
    val netExpectedProfitPct: Double,
    val stopLossRial: Long,
    val actionLabelFa: String,
    val shortReasonFa: String,
    val evidence: EvidenceBundle
)

data class MarketRegime(
    val state: String,
    val titleFa: String,
    val summaryFa: String,
    val isNegative: Boolean
)

data class HotPicksResult(
    val generatedAtEpoch: Long,
    val marketRegime: MarketRegime,
    val intradayHours: List<HotPickCard>,
    val shortTermDays: List<HotPickCard>,
    val mediumTerm45d: List<HotPickCard>
)

enum class ScanStageId(val titleFa: String, val ringIndex: Int) {
    MARKET_FILTER("فیلتر اولیه ۸۰۰ نماد تابلو", 0),
    CHARTS_TA("دریافت نمودارها و اندیکاتورها", 1),
    CODAL_SCAN("جستجو و تطبیق گزارش‌های کدال", 2),
    WEB_NEWS("خزش اخبار و راستی‌آزمایی شایعات", 3),
    AI_THINKING("استدلال موازی هوش مصنوعی", 4),
    RISK_GUARD("اعمال ۵ قانون سخت ضدضرر", 4)
}

enum class StageStatus {
    PENDING,
    RUNNING,
    DONE
}

data class ScanStageState(
    val stageId: ScanStageId,
    val status: StageStatus,
    val detailFa: String
)

sealed class HotPicksSseEvent {
    data class StageUpdate(
        val percent: Int,
        val stepId: ScanStageId,
        val messageFa: String,
        val etaSeconds: Int
    ) : HotPicksSseEvent()

    data class AiThoughtDelta(
        val delta: String
    ) : HotPicksSseEvent()

    data class FinalResult(
        val result: HotPicksResult
    ) : HotPicksSseEvent()

    data class Error(
        val messageFa: String
    ) : HotPicksSseEvent()
}

data class PortfolioHoldingView(
    val insCode: String,
    val ticker: String,
    val companyName: String,
    val totalQuantity: Long,
    val avgBuyPriceRial: Long,
    val currentPriceRial: Long,
    val currentValueRial: Long,
    val breakEvenPriceRial: Long,
    val netPnlRial: Long,
    val netPnlPct: Double,
    val paidFeesRial: Long,
    val actionCode: HolderActionCode,
    val averagingDownLocked: Boolean,
    val trafficLight: TrafficLight,
    val shortAdviceFa: String,
    val lotIds: List<Long>,
    val evidence: EvidenceBundle
)

enum class TrafficLight {
    GREEN,
    AMBER,
    RED
}

data class PortfolioSummary(
    val totalValueRial: Long,
    val totalInvestedRial: Long,
    val totalNetPnlRial: Long,
    val totalNetPnlPct: Double,
    val weeklyCommissionsPaidRial: Long,
    val holdings: List<PortfolioHoldingView>,
    val noticeFa: String? = null
)

data class LedgerRecord(
    val id: String,
    val sourceLabelFa: String,
    val ticker: String,
    val actionLabelFa: String,
    val confluenceScore: Int,
    val dateJalali: String,
    val eval5dPct: Double,
    val eval20dPct: Double,
    val eval60dPct: Double,
    val benchmark20dPct: Double
)

data class LedgerPerformanceSummary(
    val winRatePct: Double,
    val avg5dReturnPct: Double,
    val avg20dReturnPct: Double,
    val avg60dReturnPct: Double,
    val tedpix20dBenchmarkPct: Double,
    val alphaVsIndexPct: Double,
    val records: List<LedgerRecord>,
    val noticeFa: String? = null
)

enum class ProviderStatus(val labelFa: String) {
    CONNECTED("متصل و پایدار"),
    DELAYED("تاخیر جزئی"),
    RATE_LIMITED("محدودیت سهمیه"),
    FAILED("قطع / حالت بقا")
}

data class ProviderHealthItem(
    val id: String,
    val nameFa: String,
    val roleFa: String,
    val status: ProviderStatus,
    val latencyMs: Int,
    val quotaInfoFa: String
)

data class SystemHealthSnapshot(
    val checkedAtEpoch: Long,
    val isLiveMode: Boolean,
    val serverUrl: String,
    val diskFreeGb: Double,
    val overallMessageFa: String,
    val providers: List<ProviderHealthItem>
)
