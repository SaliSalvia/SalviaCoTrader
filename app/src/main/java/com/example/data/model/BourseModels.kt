package com.example.data.model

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
    val evidence: EvidenceBundle,
    val dataDateInt: Int? = null,
    val dataSourceLabelFa: String = "سرور FastAPI"
)

fun emptyEvidenceBundle(ticker: String = ""): EvidenceBundle = EvidenceBundle(
    symbolTicker = ticker,
    technicalSummary = "داده تکنیکال در دسترس نیست.",
    orderbookFlowSummary = "داده تابلو در دسترس نیست.",
    fundamentalCodal = CodalEvidence(
        summary = "اطلاعیه رسمی کدال در دسترس نیست.",
        codalUrl = "https://codal.ir"
    ),
    newsAndRumors = emptyList(),
    invalidationAndRisk = "رعایت حد ضرر الزامی است."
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

// Phase 2 vocabulary (backend/app/schemas.py): only BUY_CANDIDATE is a buy signal.
enum class BuyerActionCode(val labelFa: String) {
    BUY_CANDIDATE("کاندیدای خرید"),
    WAIT("دست نگه دار (صبر)"),
    NO_DATA("داده کافی نیست")
}

enum class HolderActionCode(val labelFa: String) {
    HOLD("نگهداری"),
    EXIT_ALERT("هشدار خروج")
}

data class SignalBlockerView(
    val code: String,
    val messageFa: String
)

/** UI view of backend SignalContract (single Phase 2 signal contract). */
data class SignalView(
    val action: String,
    val horizon: String = "SHORT",
    val dataDate: Int? = null,
    val entryLowRial: Long = 0L,
    val entryHighRial: Long = 0L,
    val stopLossRial: Long? = null,
    val targetRial: Long? = null,
    val rrAfterFees: Double? = null,
    val positionPct: Double = 0.0,
    val reasons: List<String> = emptyList(),
    val blockers: List<SignalBlockerView> = emptyList(),
    val status: String = "EXPERIMENTAL",
    val engineVersion: String = "2.3.0",
    val dataSource: String = ""
)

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
    val holderCard: HolderCard,
    val dataDateInt: Int? = null,
    val lastPriceRial: Long? = null,
    val closePriceRial: Long? = null,
    val signal: SignalView? = null,
    val dataSourceLabelFa: String = "سرور FastAPI"
)

enum class HotPickHorizon(val titleFa: String, val subtitleFa: String) {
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
    val evidence: EvidenceBundle,
    val riskRewardRatio: Double = 0.0,
    val signal: SignalView? = null,
    val dataDateInt: Int? = null
)

data class MarketRegime(
    val state: String,
    val titleFa: String,
    val summaryFa: String,
    val isNegative: Boolean,
    val breadthGreenPct: Double = 0.0,
    val indexAboveEma50: Boolean? = null,
    val indexDataAvailable: Boolean = false
)

data class HotPicksResult(
    val generatedAtEpoch: Long,
    val marketRegime: MarketRegime,
    val shortTermDays: List<HotPickCard>,
    val mediumTerm45d: List<HotPickCard>,
    val dataSourceLabelFa: String = "اسکن زنده سرور FastAPI"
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
    val actionCode: HolderActionCode?,
    val averagingDownLocked: Boolean,
    val trafficLight: TrafficLight,
    val shortAdviceFa: String,
    val lotIds: List<Long>,
    val evidence: EvidenceBundle,
    val priceAvailable: Boolean = true,
    val priceUnavailableReasonFa: String? = null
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
    val unpricedHoldingsCount: Int = 0,
    val generatedAtEpoch: Long? = null,
    val dataNoteFa: String? = null
) {
    companion object {
        fun empty(note: String? = null) = PortfolioSummary(
            totalValueRial = 0L,
            totalInvestedRial = 0L,
            totalNetPnlRial = 0L,
            totalNetPnlPct = 0.0,
            weeklyCommissionsPaidRial = 0L,
            holdings = emptyList(),
            dataNoteFa = note
        )
    }
}

/** UI model for one purchase lot. Live mode fills it from GET /api/v1/portfolio. */
data class PortfolioLotView(
    val id: Long,
    val insCode: String,
    val ticker: String,
    val companyName: String,
    val quantity: Long,
    val buyPriceRial: Long,
    val feePaidRial: Long,
    val buyDateEpoch: Long,
    val notes: String,
    val stopLossRial: Long? = null,
    val stopLossStatus: String = "unavailable",
    val highWaterMarkRial: Long? = null
)

data class LedgerRecord(
    val id: String,
    val sourceLabelFa: String,
    val ticker: String,
    val actionLabelFa: String,
    val confluenceScore: Int,
    val dateJalali: String,
    val eval5dPct: Double?,
    val eval20dPct: Double?,
    val eval60dPct: Double?,
    val benchmark20dPct: Double? = null,
    val evaluated: Boolean = true,
    val horizonLabelFa: String? = null,
    val engineVersion: String? = null,
    val targetHit: Boolean? = null,
    val stopHit: Boolean? = null
)

data class LedgerActionBreakdown(
    val actionCode: String,
    val labelFa: String,
    val total: Int = 0,
    val evaluated: Int = 0,
    val winRatePct: Double = 0.0,
    val avg20dReturnPct: Double = 0.0,
    val median20dReturnPct: Double = 0.0,
    val targetHitPct: Double = 0.0,
    val stopHitPct: Double = 0.0
)

data class LedgerPerformanceSummary(
    val winRatePct: Double,
    val avg5dReturnPct: Double,
    val avg20dReturnPct: Double,
    val avg60dReturnPct: Double,
    val tedpix20dBenchmarkPct: Double,
    val alphaVsIndexPct: Double,
    val records: List<LedgerRecord>,
    val totalRecommendations: Int = 0,
    val evaluatedCount: Int = 0,
    val median5dReturnPct: Double? = null,
    val median20dReturnPct: Double? = null,
    val median60dReturnPct: Double? = null,
    val dataNoteFa: String? = null,
    val allRecordsCount: Int = 0,
    val experimentalLabel: Boolean = true,
    val byAction: List<LedgerActionBreakdown> = emptyList()
) {
    companion object {
        fun empty(note: String? = null) = LedgerPerformanceSummary(
            winRatePct = 0.0,
            avg5dReturnPct = 0.0,
            avg20dReturnPct = 0.0,
            avg60dReturnPct = 0.0,
            tedpix20dBenchmarkPct = 0.0,
            alphaVsIndexPct = 0.0,
            records = emptyList(),
            dataNoteFa = note
        )
    }
}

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
    val providers: List<ProviderHealthItem>,
    val stopLossMessageFa: String? = null,
    val stopLossUncoveredCount: Int = 0,
    val dataNoteFa: String? = null,
    val backendVersion: String = "",
    val detailVisible: Boolean = true,
    val dbSizeMb: Double = 0.0,
    val localBackupCount: Int = 0,
    val backupsSizeMb: Double = 0.0,
    val marketHistoryRows: Int = 0,
    val symbolsWithHistory: Int = 0
)
