package com.example.data.remote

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
import okhttp3.OkHttpClient
import okhttp3.Request
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.moshi.MoshiConverterFactory
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query
import java.io.BufferedReader
import java.io.InputStreamReader
import java.util.concurrent.TimeUnit

@JsonClass(generateAdapter = true)
data class HealthProviderDto(
    @Json(name = "provider_id") val providerId: String,
    @Json(name = "status") val status: String,
    @Json(name = "latency_ms") val latencyMs: Int?,
    @Json(name = "daily_quota_used") val dailyQuotaUsed: Int = 0
)

@JsonClass(generateAdapter = true)
data class SystemHealthDto(
    @Json(name = "status") val status: String = "ok",
    @Json(name = "disk_free_gb") val diskFreeGb: Double = 1.7,
    @Json(name = "providers") val providers: List<HealthProviderDto> = emptyList()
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
    @Json(name = "invalidation_and_risk") val invalidationAndRisk: String = "رعایت حد ضرر ATR الزامی است."
)

@JsonClass(generateAdapter = true)
data class SseHotPickDto(
    @Json(name = "rank") val rank: Int = 1,
    @Json(name = "ins_code") val insCode: String = "",
    @Json(name = "ticker") val ticker: String = "—",
    @Json(name = "company_name") val companyName: String = "",
    @Json(name = "current_price_rial") val currentPriceRial: Long = 0L,
    @Json(name = "confluence_score") val confluenceScore: Int = 70,
    @Json(name = "safety_badge") val safetyBadge: String = "",
    @Json(name = "entry_zone_rial") val entryZoneRial: List<Long> = emptyList(),
    @Json(name = "target_rial") val targetRial: Long = 0L,
    @Json(name = "net_expected_profit_pct") val netExpectedProfitPct: Double = 0.0,
    @Json(name = "stop_loss_rial") val stopLossRial: Long = 0L,
    @Json(name = "action_label_fa") val actionLabelFa: String = "بررسی پله‌ای",
    @Json(name = "short_reason_fa") val shortReasonFa: String = "",
    @Json(name = "evidence") val evidence: SseEvidenceDto? = null
)

@JsonClass(generateAdapter = true)
data class SseMarketRegimeDto(
    @Json(name = "state") val state: String = "CAUTIOUS_SIDEWAYS",
    @Json(name = "title_fa") val titleFa: String? = null,
    @Json(name = "summary_fa") val summaryFa: String = "ورود فقط با رعایت پله و حد ضرر."
)

@JsonClass(generateAdapter = true)
data class SseHorizonsDto(
    @Json(name = "intraday_hours") val intradayHours: List<SseHotPickDto> = emptyList(),
    @Json(name = "short_term_days") val shortTermDays: List<SseHotPickDto> = emptyList(),
    @Json(name = "medium_term_45d") val mediumTerm45d: List<SseHotPickDto> = emptyList()
)

@JsonClass(generateAdapter = true)
data class SseFinalResultDto(
    @Json(name = "market_regime") val marketRegime: SseMarketRegimeDto? = null,
    @Json(name = "horizons") val horizons: SseHorizonsDto? = null
)

interface BourseFastApiService {
    @GET("/api/v1/system/health")
    suspend fun getSystemHealth(): Response<SystemHealthDto>

    @POST("/api/v1/portfolio/lots")
    suspend fun addPortfolioLot(@Body body: AddPortfolioLotRequestDto): Response<Unit>

    @DELETE("/api/v1/portfolio/lots/{id}")
    suspend fun deletePortfolioLot(@Path("id") id: Long): Response<Unit>

    @GET("/api/v1/instruments/search")
    suspend fun searchInstruments(@Query("q") query: String): Response<List<Map<String, Any>>>

    @POST("/api/v1/analysis/{ins_code}")
    suspend fun analyzeSymbol(
        @Path("ins_code") insCode: String,
        @Query("force") force: Boolean = false
    ): Response<Map<String, Any>>

    @GET("/api/v1/ledger/performance")
    suspend fun getLedgerPerformance(): Response<Map<String, Any>>
}

class FastApiClientFactory {
    private val moshi: Moshi = Moshi.Builder()
        .addLast(KotlinJsonAdapterFactory())
        .build()

    private val stageAdapter = moshi.adapter(SseStageDto::class.java)
    private val thoughtAdapter = moshi.adapter(SseThoughtDto::class.java)
    private val finalResultAdapter = moshi.adapter(SseFinalResultDto::class.java)

    private val okHttpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(25, TimeUnit.SECONDS)
        .writeTimeout(10, TimeUnit.SECONDS)
        .build()

    // Dedicated SSE client: live Runflare scan hits Codal with >=2.6s anti-block delays
    private val sseOkHttpClient: OkHttpClient = okHttpClient.newBuilder()
        .readTimeout(90, TimeUnit.SECONDS)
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
     * Real Server-Sent Events (SSE) consumer for GET /api/v1/hot-picks/stream
     * Handles `stage`, `ai_thought`, and `final_result` events per System Design v2.1 Section 6.3.
     */
    fun streamHotPicks(baseUrl: String, force: Boolean): Flow<HotPicksSseEvent> = flow {
        val validBase = normalizeBaseUrl(baseUrl)?.trimEnd('/')
        if (validBase == null) {
            emit(HotPicksSseEvent.Error("آدرس سرور FastAPI معتبر نیست."))
            return@flow
        }

        val request = Request.Builder()
            .url("$validBase/api/v1/hot-picks/stream?force=$force")
            .header("Accept", "text/event-stream")
            .build()

        sseOkHttpClient.newCall(request).execute().use { response ->
            if (!response.isSuccessful) {
                emit(HotPicksSseEvent.Error("خطا در اتصال به سرور FastAPI (کد ${response.code})"))
                return@flow
            }

            val body = response.body ?: run {
                emit(HotPicksSseEvent.Error("پاسخ استریم از سرور خالی بود."))
                return@flow
            }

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
        val regimeState = regimeDto?.state ?: "CAUTIOUS_SIDEWAYS"
        val isNegative = regimeState.contains("BEAR", ignoreCase = true) ||
            regimeState.contains("NEGATIVE", ignoreCase = true)
        val regime = MarketRegime(
            state = regimeState,
            titleFa = regimeDto?.titleFa?.takeIf { it.isNotBlank() }
                ?: if (isNegative) "رژیم بازار: منفی / احتیاط بالا" else "رژیم بازار: متعادل متمایل به احتیاط",
            summaryFa = regimeDto?.summaryFa ?: "ورود فقط با رعایت پله و حد ضرر.",
            isNegative = isNegative
        )
        val horizons = dto.horizons
        return HotPicksResult(
            generatedAtEpoch = System.currentTimeMillis(),
            marketRegime = regime,
            intradayHours = horizons?.intradayHours?.mapIndexed { idx, p -> mapPick(idx, p) }.orEmpty(),
            shortTermDays = horizons?.shortTermDays?.mapIndexed { idx, p -> mapPick(idx, p) }.orEmpty(),
            mediumTerm45d = horizons?.mediumTerm45d?.mapIndexed { idx, p -> mapPick(idx, p) }.orEmpty()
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
        val ev = dto.evidence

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
            evidence = EvidenceBundle(
                symbolTicker = dto.ticker,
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
                invalidationAndRisk = ev?.invalidationAndRisk ?: "رعایت حد ضرر ATR الزامی است."
            )
        )
    }
}
