package com.example.data.remote

import com.example.BuildConfig
import com.example.data.model.CodalEvidence
import com.example.data.model.EvidenceBundle
import com.example.data.model.HotPickCard
import com.example.data.model.HotPicksResult
import com.example.data.model.HotPicksSseEvent
import com.example.data.model.ImpactDirection
import com.example.data.model.MarketRegime
import com.example.data.model.NewsRumorItem
import com.example.data.model.NewsSourceTier
import com.example.data.model.SafetyBadge
import com.example.data.model.ScanStageId
import com.example.data.model.SignalBlockerView
import com.example.data.model.SignalView
import com.example.util.BourseMath
import com.squareup.moshi.Json
import com.squareup.moshi.JsonClass
import com.squareup.moshi.Moshi
import com.squareup.moshi.kotlin.reflect.KotlinJsonAdapterFactory
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response as OkHttpResponse
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.moshi.MoshiConverterFactory
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query
import java.io.BufferedReader
import java.io.InputStreamReader
import java.util.concurrent.TimeUnit

// ---------------------------------------------------------------------------
// DTOs — field names mirror backend/app/schemas.py 1:1.
// Every field has a default so an older/newer server never crashes the app.
// ---------------------------------------------------------------------------

@JsonClass(generateAdapter = true)
data class HealthProviderDto(
    @Json(name = "provider_id") val providerId: String = "",
    @Json(name = "status") val status: String = "DELAYED",
    @Json(name = "latency_ms") val latencyMs: Int? = null,
    @Json(name = "daily_quota_used") val dailyQuotaUsed: Int = 0,
    @Json(name = "last_error") val lastError: String? = null
)

@JsonClass(generateAdapter = true)
data class StopLossHealthDto(
    @Json(name = "active_lots") val activeLots: Int = 0,
    @Json(name = "covered_lots") val coveredLots: Int = 0,
    @Json(name = "uncovered_lots") val uncoveredLots: Int = 0,
    @Json(name = "uncovered_lot_ids") val uncoveredLotIds: List<Long> = emptyList(),
    @Json(name = "message_fa") val messageFa: String = ""
)

@JsonClass(generateAdapter = true)
data class StorageReportDto(
    @Json(name = "disk_free_gb") val diskFreeGb: Double = 0.0,
    @Json(name = "db_size_mb") val dbSizeMb: Double = 0.0,
    @Json(name = "local_backup_count") val localBackupCount: Int = 0,
    @Json(name = "backups_size_mb") val backupsSizeMb: Double = 0.0,
    @Json(name = "market_history_rows") val marketHistoryRows: Int = 0,
    @Json(name = "symbols_with_history") val symbolsWithHistory: Int = 0,
    @Json(name = "ledger_rows") val ledgerRows: Int = 0
)

@JsonClass(generateAdapter = true)
data class SystemHealthDto(
    @Json(name = "status") val status: String = "ok",
    @Json(name = "disk_free_gb") val diskFreeGb: Double = 0.0,
    @Json(name = "providers") val providers: List<HealthProviderDto> = emptyList(),
    @Json(name = "stop_loss") val stopLoss: StopLossHealthDto? = null,
    @Json(name = "storage") val storage: StorageReportDto? = null,
    @Json(name = "version") val version: String = "",
    @Json(name = "detail_visible") val detailVisible: Boolean = true,
    @Json(name = "checked_at_utc") val checkedAtUtc: String = ""
)

@JsonClass(generateAdapter = true)
data class AddPortfolioLotRequestDto(
    @Json(name = "ins_code") val insCode: String,
    @Json(name = "ticker") val ticker: String,
    @Json(name = "company_name") val companyName: String,
    @Json(name = "quantity") val quantity: Long,
    @Json(name = "buy_price_rial") val buyPriceRial: Long,
    @Json(name = "notes") val notes: String? = null
)

@JsonClass(generateAdapter = true)
data class SetStopLossRequestDto(
    @Json(name = "stop_loss_rial") val stopLossRial: Long
)

@JsonClass(generateAdapter = true)
data class PortfolioLotDto(
    @Json(name = "id") val id: Long = 0L,
    @Json(name = "ins_code") val insCode: String = "",
    @Json(name = "ticker") val ticker: String = "",
    @Json(name = "company_name") val companyName: String = "",
    @Json(name = "quantity") val quantity: Long = 0L,
    @Json(name = "buy_price_rial") val buyPriceRial: Long = 0L,
    @Json(name = "fee_paid_rial") val feePaidRial: Long = 0L,
    @Json(name = "buy_date_utc") val buyDateUtc: String = "",
    @Json(name = "notes") val notes: String? = null,
    @Json(name = "stop_loss_rial") val stopLossRial: Long? = null,
    @Json(name = "high_water_mark_rial") val highWaterMarkRial: Long? = null,
    @Json(name = "stop_loss_status") val stopLossStatus: String = "unavailable"
)

@JsonClass(generateAdapter = true)
data class DeleteLotResponseDto(
    @Json(name = "deleted") val deleted: Boolean = false,
    @Json(name = "id") val id: Long = 0L
)

@JsonClass(generateAdapter = true)
data class SseStageDto(
    @Json(name = "percent") val percent: Int = 0,
    @Json(name = "step_id") val stepId: String = "MARKET_FILTER",
    @Json(name = "message_fa") val messageFa: String = "در حال پردازش...",
    @Json(name = "eta_seconds") val etaSeconds: Int = 10
)

@JsonClass(generateAdapter = true)
data class SseThoughtDto(
    @Json(name = "delta") val delta: String = ""
)

@JsonClass(generateAdapter = true)
data class SseCodalDto(
    @Json(name = "summary") val summary: String = "گزارش کدال در دسترس نیست.",
    @Json(name = "codal_url") val codalUrl: String = "https://codal.ir"
)

@JsonClass(generateAdapter = true)
data class SseNewsDto(
    @Json(name = "title") val title: String = "",
    @Json(name = "tier") val tier: String = "UNVERIFIED_RUMOR",
    @Json(name = "impact") val impact: String = "NEUTRAL",
    @Json(name = "url") val url: String = "https://codal.ir",
    @Json(name = "corroboration_count") val corroborationCount: Int = 1
)

@JsonClass(generateAdapter = true)
data class SseEvidenceDto(
    @Json(name = "technical_summary") val technicalSummary: String = "داده تکنیکال در دسترس نیست.",
    @Json(name = "orderbook_flow_summary") val orderbookFlowSummary: String = "داده تابلو در دسترس نیست.",
    @Json(name = "fundamental_codal") val fundamentalCodal: SseCodalDto? = null,
    @Json(name = "news_and_rumors") val newsAndRumors: List<SseNewsDto> = emptyList(),
    @Json(name = "invalidation_and_risk") val invalidationAndRisk: String = "رعایت حد ضرر الزامی است."
)

fun mapEvidenceDto(ev: SseEvidenceDto?, ticker: String): EvidenceBundle = EvidenceBundle(
    symbolTicker = ticker,
    technicalSummary = ev?.technicalSummary ?: "داده تکنیکال در دسترس نیست.",
    orderbookFlowSummary = ev?.orderbookFlowSummary ?: "داده تابلو در دسترس نیست.",
    fundamentalCodal = CodalEvidence(
        summary = ev?.fundamentalCodal?.summary ?: "گزارش کدال در دسترس نیست.",
        codalUrl = ev?.fundamentalCodal?.codalUrl ?: "https://codal.ir"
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
    invalidationAndRisk = ev?.invalidationAndRisk ?: "رعایت حد ضرر الزامی است."
)

@JsonClass(generateAdapter = true)
data class SseSignalBlockerDto(
    @Json(name = "code") val code: String = "",
    @Json(name = "message_fa") val messageFa: String = ""
)

@JsonClass(generateAdapter = true)
data class SseSignalDto(
    @Json(name = "action") val action: String = "WAIT",
    @Json(name = "horizon") val horizon: String = "SHORT",
    @Json(name = "data_date") val dataDate: Int? = null,
    @Json(name = "entry_zone_rial") val entryZoneRial: List<Long> = emptyList(),
    @Json(name = "stop_loss_rial") val stopLossRial: Long? = null,
    @Json(name = "target_rial") val targetRial: Long? = null,
    @Json(name = "rr_after_fees") val rrAfterFees: Double? = null,
    @Json(name = "position_pct") val positionPct: Double = 0.0,
    @Json(name = "reasons") val reasons: List<String> = emptyList(),
    @Json(name = "blockers") val blockers: List<SseSignalBlockerDto> = emptyList(),
    @Json(name = "status") val status: String = "EXPERIMENTAL",
    @Json(name = "engine_version") val engineVersion: String = "2.3.0",
    @Json(name = "data_source") val dataSource: String = ""
)

fun mapSignalDto(dto: SseSignalDto?): SignalView? = dto?.let {
    SignalView(
        action = it.action,
        horizon = it.horizon,
        dataDate = it.dataDate,
        entryLowRial = it.entryZoneRial.getOrNull(0) ?: 0L,
        entryHighRial = it.entryZoneRial.getOrNull(1) ?: 0L,
        stopLossRial = it.stopLossRial,
        targetRial = it.targetRial,
        rrAfterFees = it.rrAfterFees,
        positionPct = it.positionPct,
        reasons = it.reasons,
        blockers = it.blockers.map { b -> SignalBlockerView(code = b.code, messageFa = b.messageFa) },
        status = it.status,
        engineVersion = it.engineVersion,
        dataSource = it.dataSource
    )
}

@JsonClass(generateAdapter = true)
data class SseHotPickDto(
    @Json(name = "rank") val rank: Int = 1,
    @Json(name = "ins_code") val insCode: String = "",
    @Json(name = "ticker") val ticker: String = "—",
    @Json(name = "company_name") val companyName: String = "",
    @Json(name = "current_price_rial") val currentPriceRial: Long = 0L,
    @Json(name = "data_date") val dataDate: Int? = null,
    @Json(name = "confluence_score") val confluenceScore: Int = 0,
    @Json(name = "safety_badge") val safetyBadge: String = "",
    @Json(name = "entry_zone_rial") val entryZoneRial: List<Long> = emptyList(),
    @Json(name = "target_rial") val targetRial: Long = 0L,
    @Json(name = "net_expected_profit_pct") val netExpectedProfitPct: Double = 0.0,
    @Json(name = "stop_loss_rial") val stopLossRial: Long = 0L,
    @Json(name = "risk_reward_ratio") val riskRewardRatio: Double = 0.0,
    @Json(name = "action_label_fa") val actionLabelFa: String = "بررسی پله‌ای",
    @Json(name = "short_reason_fa") val shortReasonFa: String = "",
    @Json(name = "evidence") val evidence: SseEvidenceDto? = null,
    @Json(name = "signal") val signal: SseSignalDto? = null
)

@JsonClass(generateAdapter = true)
data class SseMarketRegimeDto(
    @Json(name = "state") val state: String = "BEARISH_DEFENSIVE",
    @Json(name = "title_fa") val titleFa: String? = null,
    @Json(name = "summary_fa") val summaryFa: String = "رژیم بازار تدافعی است؛ پیش‌فرض سیستم صبر است.",
    @Json(name = "breadth_green_pct") val breadthGreenPct: Double = 0.0,
    @Json(name = "index_above_ema50") val indexAboveEma50: Boolean? = null,
    @Json(name = "index_data_available") val indexDataAvailable: Boolean = false
)

@JsonClass(generateAdapter = true)
data class SseHorizonsDto(
    @Json(name = "short_term_days") val shortTermDays: List<SseHotPickDto> = emptyList(),
    @Json(name = "medium_term_45d") val mediumTerm45d: List<SseHotPickDto> = emptyList()
)

@JsonClass(generateAdapter = true)
data class SseFinalResultDto(
    @Json(name = "market_regime") val marketRegime: SseMarketRegimeDto? = null,
    @Json(name = "horizons") val horizons: SseHorizonsDto? = null
)

@JsonClass(generateAdapter = true)
data class SearchInstrumentDto(
    @Json(name = "ins_code") val insCode: String = "",
    @Json(name = "isin") val isin: String? = null,
    @Json(name = "ticker") val ticker: String = "",
    @Json(name = "company_name") val companyName: String = "",
    @Json(name = "market_type") val marketType: String = "BOURSE",
    @Json(name = "sector_name") val sectorName: String? = null,
    @Json(name = "current_price_rial") val currentPriceRial: Long? = null,
    @Json(name = "close_price_rial") val closePriceRial: Long? = null,
    @Json(name = "daily_change_pct") val dailyChangePct: Double? = null,
    @Json(name = "data_date") val dataDate: Int? = null
)

@JsonClass(generateAdapter = true)
data class CandleDto(
    @Json(name = "date_int") val dateInt: Int = 0,
    @Json(name = "open") val open: Double = 0.0,
    @Json(name = "high") val high: Double = 0.0,
    @Json(name = "low") val low: Double = 0.0,
    @Json(name = "close") val close: Double = 0.0,
    @Json(name = "volume") val volume: Double = 0.0
)

@JsonClass(generateAdapter = true)
data class CandlesResponseDto(
    @Json(name = "ins_code") val insCode: String = "",
    @Json(name = "data_date") val dataDate: Int? = null,
    @Json(name = "count") val count: Int = 0,
    @Json(name = "adjusted") val adjusted: Boolean = false,
    @Json(name = "source") val source: String = "market_history",
    @Json(name = "candles") val candles: List<CandleDto> = emptyList()
)

@JsonClass(generateAdapter = true)
data class Metrics3DDto(
    @Json(name = "data_quality_pct") val dataQualityPct: Int = 0,
    @Json(name = "confluence_score") val confluenceScore: Int = 0,
    @Json(name = "risk_level") val riskLevel: String = "MEDIUM",
    @Json(name = "risk_per_trade_pct") val riskPerTradePct: Double = 1.0
)

@JsonClass(generateAdapter = true)
data class BuyerCardDto(
    @Json(name = "action_code") val actionCode: String = "WAIT",
    @Json(name = "entry_zone_rial") val entryZoneRial: List<Long> = emptyList(),
    @Json(name = "step1_pct") val step1Pct: Int = 30,
    @Json(name = "step2_pct") val step2Pct: Int = 30,
    @Json(name = "stop_loss_rial") val stopLossRial: Long = 0L,
    @Json(name = "target_rial") val targetRial: Long = 0L,
    @Json(name = "net_expected_profit_pct") val netExpectedProfitPct: Double = 0.0,
    @Json(name = "risk_reward_ratio") val riskRewardRatio: Double = 0.0,
    @Json(name = "suggested_position_pct") val suggestedPositionPct: Double = 0.0,
    @Json(name = "rationale_fa") val rationaleFa: String = "",
    @Json(name = "guardrail_note_fa") val guardrailNoteFa: String? = null,
    @Json(name = "evidence") val evidence: SseEvidenceDto? = null
)

@JsonClass(generateAdapter = true)
data class HolderCardDto(
    @Json(name = "is_owned") val isOwned: Boolean = false,
    @Json(name = "quantity") val quantity: Long = 0L,
    @Json(name = "avg_buy_price_rial") val avgBuyPriceRial: Long = 0L,
    @Json(name = "break_even_price_rial") val breakEvenPriceRial: Long = 0L,
    @Json(name = "net_pnl_rial") val netPnlRial: Long = 0L,
    @Json(name = "net_pnl_pct") val netPnlPct: Double = 0.0,
    @Json(name = "action_code") val actionCode: String = "HOLD",
    @Json(name = "trailing_stop_rial") val trailingStopRial: Long = 0L,
    @Json(name = "averaging_down_locked") val averagingDownLocked: Boolean = false,
    @Json(name = "averaging_down_warning_fa") val averagingDownWarningFa: String? = null,
    @Json(name = "rationale_fa") val rationaleFa: String = "",
    @Json(name = "evidence") val evidence: SseEvidenceDto? = null
)

@JsonClass(generateAdapter = true)
data class TechnicalIndicatorsDto(
    @Json(name = "rsi_14") val rsi14: Double? = null,
    @Json(name = "ema_9") val ema9: Double? = null,
    @Json(name = "ema_20") val ema20: Double? = null,
    @Json(name = "ema_50") val ema50: Double? = null,
    @Json(name = "macd_hist") val macdHist: Double? = null,
    @Json(name = "ichimoku_kijun") val ichimokuKijun: Double? = null,
    @Json(name = "atr_14") val atr14: Double? = null,
    @Json(name = "volume_ratio_20d") val volumeRatio20d: Double? = null,
    @Json(name = "support_rial") val supportRial: Double? = null,
    @Json(name = "resistance_rial") val resistanceRial: Double? = null,
    @Json(name = "atr_stop_loss_rial") val atrStopLossRial: Double? = null
)

@JsonClass(generateAdapter = true)
data class AnalysisResponseDto(
    @Json(name = "ins_code") val insCode: String = "",
    @Json(name = "ticker") val ticker: String = "",
    @Json(name = "company_name") val companyName: String = "",
    @Json(name = "market_type") val marketType: String = "BOURSE",
    @Json(name = "current_price_rial") val currentPriceRial: Long = 0L,
    @Json(name = "last_price_rial") val lastPriceRial: Long = 0L,
    @Json(name = "close_price_rial") val closePriceRial: Long = 0L,
    @Json(name = "data_date") val dataDate: Int? = null,
    @Json(name = "daily_change_pct") val dailyChangePct: Double = 0.0,
    @Json(name = "metrics_3d") val metrics3d: Metrics3DDto? = null,
    @Json(name = "buyer_card") val buyerCard: BuyerCardDto? = null,
    @Json(name = "holder_card") val holderCard: HolderCardDto? = null,
    @Json(name = "signal") val signal: SseSignalDto? = null,
    @Json(name = "technical_indicators") val technicalIndicators: TechnicalIndicatorsDto? = null,
    @Json(name = "generated_at_utc") val generatedAtUtc: String = "",
    @Json(name = "data_sources") val dataSources: List<String> = emptyList()
)

@JsonClass(generateAdapter = true)
data class PortfolioHoldingDto(
    @Json(name = "ins_code") val insCode: String = "",
    @Json(name = "ticker") val ticker: String = "",
    @Json(name = "company_name") val companyName: String = "",
    @Json(name = "quantity") val quantity: Long = 0L,
    @Json(name = "avg_buy_price_rial") val avgBuyPriceRial: Long = 0L,
    @Json(name = "current_price_rial") val currentPriceRial: Long = 0L,
    @Json(name = "current_value_rial") val currentValueRial: Long = 0L,
    @Json(name = "break_even_price_rial") val breakEvenPriceRial: Long = 0L,
    @Json(name = "net_pnl_rial") val netPnlRial: Long = 0L,
    @Json(name = "net_pnl_pct") val netPnlPct: Double = 0.0,
    @Json(name = "paid_fees_rial") val paidFeesRial: Long = 0L,
    @Json(name = "action_code") val actionCode: String? = null,
    @Json(name = "averaging_down_locked") val averagingDownLocked: Boolean = false,
    @Json(name = "price_available") val priceAvailable: Boolean = true,
    @Json(name = "price_unavailable_reason_fa") val priceUnavailableReasonFa: String? = null,
    @Json(name = "evidence") val evidence: SseEvidenceDto? = null
)

@JsonClass(generateAdapter = true)
data class PortfolioResponseDto(
    @Json(name = "total_value_rial") val totalValueRial: Long = 0L,
    @Json(name = "total_invested_rial") val totalInvestedRial: Long = 0L,
    @Json(name = "total_net_pnl_rial") val totalNetPnlRial: Long = 0L,
    @Json(name = "total_net_pnl_pct") val totalNetPnlPct: Double = 0.0,
    @Json(name = "weekly_commissions_paid_rial") val weeklyCommissionsPaidRial: Long = 0L,
    @Json(name = "unpriced_holdings_count") val unpricedHoldingsCount: Int = 0,
    @Json(name = "generated_at_utc") val generatedAtUtc: String = "",
    @Json(name = "holdings") val holdings: List<PortfolioHoldingDto> = emptyList(),
    @Json(name = "lots") val lots: List<PortfolioLotDto> = emptyList()
)

@JsonClass(generateAdapter = true)
data class LedgerRecordDto(
    @Json(name = "id") val id: String = "",
    @Json(name = "source_type") val sourceType: String = "",
    @Json(name = "ins_code") val insCode: String = "",
    @Json(name = "ticker") val ticker: String = "",
    @Json(name = "role") val role: String = "",
    @Json(name = "action_code") val actionCode: String = "",
    @Json(name = "confluence_score") val confluenceScore: Int = 0,
    @Json(name = "price_at_rec_rial") val priceAtRecRial: Long = 0L,
    @Json(name = "eval_5d_return_pct") val eval5dReturnPct: Double? = null,
    @Json(name = "eval_20d_return_pct") val eval20dReturnPct: Double? = null,
    @Json(name = "eval_60d_return_pct") val eval60dReturnPct: Double? = null,
    @Json(name = "benchmark_20d_pct") val benchmark20dPct: Double? = null,
    @Json(name = "created_at") val createdAt: String = "",
    @Json(name = "horizon") val horizon: String? = null,
    @Json(name = "engine_version") val engineVersion: String? = null,
    @Json(name = "target_hit") val targetHit: Int? = null,
    @Json(name = "stop_hit") val stopHit: Int? = null,
    @Json(name = "target_hit_date") val targetHitDate: Int? = null,
    @Json(name = "stop_hit_date") val stopHitDate: Int? = null,
    @Json(name = "evaluated_at") val evaluatedAt: String? = null
)

@JsonClass(generateAdapter = true)
data class LedgerActionBreakdownDto(
    @Json(name = "action_code") val actionCode: String = "",
    @Json(name = "total") val total: Int = 0,
    @Json(name = "evaluated") val evaluated: Int = 0,
    @Json(name = "win_rate_pct") val winRatePct: Double = 0.0,
    @Json(name = "avg_20d_return_pct") val avg20dReturnPct: Double = 0.0,
    @Json(name = "median_20d_return_pct") val median20dReturnPct: Double = 0.0,
    @Json(name = "target_hit_pct") val targetHitPct: Double = 0.0,
    @Json(name = "stop_hit_pct") val stopHitPct: Double = 0.0
)

@JsonClass(generateAdapter = true)
data class LedgerPerformanceDto(
    @Json(name = "total_recommendations") val totalRecommendations: Int = 0,
    @Json(name = "evaluated_count") val evaluatedCount: Int = 0,
    @Json(name = "win_rate_pct") val winRatePct: Double = 0.0,
    @Json(name = "avg_5d_return_pct") val avg5dReturnPct: Double = 0.0,
    @Json(name = "avg_20d_return_pct") val avg20dReturnPct: Double = 0.0,
    @Json(name = "avg_60d_return_pct") val avg60dReturnPct: Double = 0.0,
    @Json(name = "median_5d_return_pct") val median5dReturnPct: Double = 0.0,
    @Json(name = "median_20d_return_pct") val median20dReturnPct: Double = 0.0,
    @Json(name = "median_60d_return_pct") val median60dReturnPct: Double = 0.0,
    @Json(name = "tedpix_20d_benchmark_pct") val tedpix20dBenchmarkPct: Double = 0.0,
    @Json(name = "alpha_vs_index_pct") val alphaVsIndexPct: Double = 0.0,
    @Json(name = "all_records_count") val allRecordsCount: Int = 0,
    @Json(name = "experimental_label") val experimentalLabel: Boolean = true,
    @Json(name = "by_action") val byAction: List<LedgerActionBreakdownDto> = emptyList(),
    @Json(name = "records") val records: List<LedgerRecordDto> = emptyList()
)

interface BourseFastApiService {
    @GET("/api/v1/system/health")
    suspend fun getSystemHealth(): Response<SystemHealthDto>

    @GET("/api/v1/portfolio")
    suspend fun getPortfolio(): Response<PortfolioResponseDto>

    @POST("/api/v1/portfolio/lots")
    suspend fun addPortfolioLot(@Body body: AddPortfolioLotRequestDto): Response<PortfolioLotDto>

    @DELETE("/api/v1/portfolio/lots/{id}")
    suspend fun deletePortfolioLot(@Path("id") id: Long): Response<DeleteLotResponseDto>

    @PATCH("/api/v1/portfolio/lots/{id}/stop-loss")
    suspend fun setLotStopLoss(
        @Path("id") id: Long,
        @Body body: SetStopLossRequestDto
    ): Response<PortfolioLotDto>

    @GET("/api/v1/instruments/search")
    suspend fun searchInstruments(@Query("q") query: String): Response<List<SearchInstrumentDto>>

    @GET("/api/v1/instruments/{ins_code}/candles")
    suspend fun getCandles(
        @Path("ins_code") insCode: String,
        @Query("days") days: Int = 90
    ): Response<CandlesResponseDto>

    @POST("/api/v1/analysis/{ins_code}")
    suspend fun analyzeSymbol(
        @Path("ins_code") insCode: String,
        @Query("force") force: Boolean = false
    ): Response<AnalysisResponseDto>

    @GET("/api/v1/ledger/performance")
    suspend fun getLedgerPerformance(): Response<LedgerPerformanceDto>
}

/**
 * Adds `Authorization: Bearer <API_TOKEN>` to every REST and SSE request.
 * Token and base URL come from BuildConfig (injected by Gradle from env / -P / CI secrets).
 */
class AuthInterceptor(private val tokenProvider: () -> String) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): OkHttpResponse {
        val original = chain.request()
        val token = tokenProvider().trim()
        if (token.isEmpty() || original.header("Authorization") != null) {
            return chain.proceed(original)
        }
        val authorized = original.newBuilder()
            .header("Authorization", "Bearer $token")
            .build()
        return chain.proceed(authorized)
    }
}

class FastApiClientFactory(
    private val apiToken: String = BuildConfig.API_TOKEN
) {
    private val moshi: Moshi = Moshi.Builder()
        .addLast(KotlinJsonAdapterFactory())
        .build()

    private val stageAdapter = moshi.adapter(SseStageDto::class.java)
    private val thoughtAdapter = moshi.adapter(SseThoughtDto::class.java)
    private val finalResultAdapter = moshi.adapter(SseFinalResultDto::class.java)

    private val okHttpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        // Portfolios with many holdings serialise Codal calls (>=2.6s apart), so allow
        // up to 90s for regular REST responses; live SSE scanning uses its own 600s client.
        .readTimeout(90, TimeUnit.SECONDS)
        .writeTimeout(10, TimeUnit.SECONDS)
        .addInterceptor(AuthInterceptor { apiToken })
        .build()

    // Dedicated SSE client: the server enriches candidates with >=0.5s TSETMC spacing
    // and >=2.6s Codal spacing, so a full live scan can exceed two minutes.
    private val sseOkHttpClient: OkHttpClient = okHttpClient.newBuilder()
        .readTimeout(600, TimeUnit.SECONDS)
        .retryOnConnectionFailure(true)
        .build()

    fun normalizeBaseUrl(rawUrl: String): String? {
        val trimmed = rawUrl.trim()
        if (trimmed.isEmpty()) return null
        val withScheme = if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
            trimmed
        } else {
            "https://$trimmed"
        }
        val parsed = withScheme.toHttpUrlOrNull() ?: return null
        // Release builds embed the bearer token, so cleartext HTTP is refused there.
        // Debug builds may still use http:// for a local development server.
        if (!BuildConfig.DEBUG && parsed.scheme != "https") return null
        return parsed.toString().trimEnd('/') + "/"
    }

    fun createService(baseUrl: String): BourseFastApiService? {
        val validUrl = normalizeBaseUrl(baseUrl) ?: return null
        return Retrofit.Builder()
            .baseUrl(validUrl)
            .client(okHttpClient)
            .addConverterFactory(MoshiConverterFactory.create(moshi))
            .build()
            .create(BourseFastApiService::class.java)
    }

    /**
     * Real Server-Sent Events (SSE) consumer for GET /api/v1/hot-picks/stream.
     * Emits an Error event for HTTP failures (including 401) and network errors;
     * it never substitutes simulated data.
     */
    fun streamHotPicks(baseUrl: String, force: Boolean): Flow<HotPicksSseEvent> = flow {
        val validBase = normalizeBaseUrl(baseUrl)?.trimEnd('/')
        if (validBase == null) {
            emit(HotPicksSseEvent.Error("آدرس سرور FastAPI معتبر نیست. آدرس سرور را در تنظیمات وارد کنید."))
            return@flow
        }

        val request = Request.Builder()
            .url("$validBase/api/v1/hot-picks/stream?force=$force")
            .header("Accept", "text/event-stream")
            .build()

        val response = try {
            sseOkHttpClient.newCall(request).execute()
        } catch (e: Exception) {
            emit(
                HotPicksSseEvent.Error(
                    "اتصال به سرور برقرار نشد (${e.localizedMessage?.take(60) ?: "خطای شبکه"}). دکمه «تلاش مجدد» را بزنید."
                )
            )
            return@flow
        }

        response.use { res ->
            if (!res.isSuccessful) {
                val message = when (res.code) {
                    401, 403 -> "دسترسی رد شد (کد ${res.code}): توکن API با سرور همخوانی ندارد."
                    429 -> "تعداد درخواست‌ها زیاد است؛ کمی بعد دوباره تلاش کنید (کد ۴۲۹)."
                    else -> "خطا در اتصال به سرور FastAPI (کد ${res.code})"
                }
                emit(HotPicksSseEvent.Error(message))
                return@flow
            }

            val body = res.body ?: run {
                emit(HotPicksSseEvent.Error("پاسخ استریم از سرور خالی بود."))
                return@flow
            }

            try {
                BufferedReader(InputStreamReader(body.byteStream())).use { reader ->
                    var currentEvent = ""
                    var line: String?
                    while (reader.readLine().also { line = it } != null) {
                        val trimmed = line?.trim().orEmpty()
                        when {
                            trimmed.isEmpty() -> {
                                currentEvent = ""
                            }
                            trimmed.startsWith(":") -> {
                                // SSE heartbeat comment — ignore
                            }
                            trimmed.startsWith("event:") -> {
                                currentEvent = trimmed.removePrefix("event:").trim()
                            }
                            trimmed.startsWith("data:") -> {
                                val payload = trimmed.removePrefix("data:").trim()
                                parseSseLine(currentEvent, payload)?.let { emit(it) }
                            }
                        }
                    }
                }
            } catch (e: Exception) {
                emit(
                    HotPicksSseEvent.Error(
                        "ارتباط با سرور در میانه اسکن قطع شد (${e.localizedMessage?.take(60) ?: "خطای شبکه"})."
                    )
                )
            }
        }
    }.flowOn(Dispatchers.IO)

    internal fun parseSseLine(eventName: String, jsonPayload: String): HotPicksSseEvent? {
        return runCatching {
            when (eventName) {
                "stage" -> {
                    val dto = stageAdapter.fromJson(jsonPayload) ?: return null
                    val stepId = runCatching {
                        ScanStageId.valueOf(dto.stepId)
                    }.getOrDefault(ScanStageId.MARKET_FILTER)
                    HotPicksSseEvent.StageUpdate(
                        percent = dto.percent,
                        stepId = stepId,
                        messageFa = dto.messageFa,
                        etaSeconds = dto.etaSeconds
                    )
                }
                "ai_thought" -> {
                    val dto = thoughtAdapter.fromJson(jsonPayload) ?: return null
                    HotPicksSseEvent.AiThoughtDelta(delta = dto.delta)
                }
                "final_result" -> {
                    val dto = finalResultAdapter.fromJson(jsonPayload) ?: return null
                    HotPicksSseEvent.FinalResult(mapFinalResult(dto))
                }
                else -> null
            }
        }.getOrNull()
    }

    private fun mapFinalResult(dto: SseFinalResultDto): HotPicksResult {
        val regimeDto = dto.marketRegime
        val regimeState = regimeDto?.state ?: "BEARISH_DEFENSIVE"
        val isNegative = regimeState.contains("BEAR", ignoreCase = true) ||
            regimeState.contains("DEFENSIVE", ignoreCase = true) ||
            regimeState.contains("NEGATIVE", ignoreCase = true)
        val regime = MarketRegime(
            state = regimeState,
            titleFa = regimeDto?.titleFa?.takeIf { it.isNotBlank() }
                ?: if (isNegative) "رژیم بازار: تدافعی — صبر پیش‌فرض است" else "رژیم بازار: صعودی / مجاز",
            summaryFa = regimeDto?.summaryFa
                ?: if (isNegative) "رژیم بازار تدافعی است؛ پیش‌فرض سیستم صبر است." else "رژیم دو شرطی برقرار است.",
            isNegative = isNegative,
            breadthGreenPct = regimeDto?.breadthGreenPct ?: 0.0,
            indexAboveEma50 = regimeDto?.indexAboveEma50,
            indexDataAvailable = regimeDto?.indexDataAvailable ?: false
        )
        val horizons = dto.horizons
        return HotPicksResult(
            generatedAtEpoch = System.currentTimeMillis(),
            marketRegime = regime,
            shortTermDays = horizons?.shortTermDays?.mapIndexed { idx, p -> mapPick(idx, p) }.orEmpty(),
            mediumTerm45d = horizons?.mediumTerm45d?.mapIndexed { idx, p -> mapPick(idx, p) }.orEmpty(),
            dataSourceLabelFa = "اسکن زنده سرور FastAPI"
        )
    }

    private fun mapPick(index: Int, dto: SseHotPickDto): HotPickCard {
        val badge = if (dto.safetyBadge == "STRONG_CONVERGENCE" &&
            dto.confluenceScore >= BourseMath.SAFE_CONFLUENCE_THRESHOLD
        ) {
            SafetyBadge.STRONG_CONVERGENCE
        } else {
            SafetyBadge.CAUTION_BEST_AVAILABLE
        }
        val entryLow = dto.entryZoneRial.getOrNull(0) ?: dto.currentPriceRial
        val entryHigh = dto.entryZoneRial.getOrNull(1) ?: dto.currentPriceRial

        return HotPickCard(
            rank = if (dto.rank > 0) dto.rank else index + 1,
            insCode = dto.insCode,
            ticker = dto.ticker,
            companyName = dto.companyName.ifBlank { dto.ticker },
            currentPriceRial = dto.currentPriceRial,
            confluenceScore = dto.confluenceScore,
            safetyBadge = badge,
            entryLowRial = entryLow,
            entryHighRial = entryHigh,
            targetRial = dto.targetRial,
            netExpectedProfitPct = dto.netExpectedProfitPct,
            stopLossRial = dto.stopLossRial,
            actionLabelFa = dto.actionLabelFa,
            shortReasonFa = dto.shortReasonFa,
            evidence = mapEvidenceDto(dto.evidence, dto.ticker),
            riskRewardRatio = dto.riskRewardRatio,
            signal = mapSignalDto(dto.signal),
            dataDateInt = dto.dataDate
        )
    }
}
