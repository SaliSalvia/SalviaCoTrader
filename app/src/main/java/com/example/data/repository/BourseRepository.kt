package com.example.data.repository

import com.example.data.local.AppPreferencesRepository
import com.example.data.local.AppSettings
import com.example.data.local.PortfolioLotDao
import com.example.data.local.PortfolioLotEntity
import com.example.data.model.BuyerActionCode
import com.example.data.model.CandlePoint
import com.example.data.model.HolderActionCode
import com.example.data.model.HotPicksSseEvent
import com.example.data.model.InstrumentInfo
import com.example.data.model.LedgerActionBreakdown
import com.example.data.model.LedgerPerformanceSummary
import com.example.data.model.LedgerRecord
import com.example.data.model.MarketType
import com.example.data.model.Metrics3D
import com.example.data.model.PortfolioHoldingView
import com.example.data.model.PortfolioLotView
import com.example.data.model.PortfolioSummary
import com.example.data.model.ProviderHealthItem
import com.example.data.model.ProviderStatus
import com.example.data.model.RiskLevel
import com.example.data.model.SymbolAnalysisResult
import com.example.data.model.SystemHealthSnapshot
import com.example.data.model.TrafficLight
import com.example.data.model.emptyEvidenceBundle
import com.example.data.offline.OfflineBackend
import com.example.data.remote.AddPortfolioLotRequestDto
import com.example.data.remote.AnalysisResponseDto
import com.example.data.remote.BourseFastApiService
import com.example.data.remote.CandleDto
import com.example.data.remote.FastApiClientFactory
import com.example.data.remote.PortfolioResponseDto
import com.example.data.remote.SearchInstrumentDto
import com.example.data.remote.mapEvidenceDto
import com.example.data.remote.mapSignalDto
import com.example.util.BourseMath
import com.example.util.JalaliCalendar
import com.example.util.PersianNormalizer
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import java.text.SimpleDateFormat
import java.util.Locale
import java.util.TimeZone
import kotlin.math.roundToLong

/** Portfolio snapshot fetched from the real server: summary + lots (same source of truth). */
data class RemotePortfolio(
    val summary: PortfolioSummary,
    val lots: List<PortfolioLotView>
)

class BourseRepository(
    private val lotDao: PortfolioLotDao,
    private val prefsRepo: AppPreferencesRepository,
    private val apiFactory: FastApiClientFactory = FastApiClientFactory()
) {
    val settingsFlow: Flow<AppSettings> = prefsRepo.settingsFlow

    val activeLotsFlow: Flow<List<PortfolioLotEntity>> = lotDao.observeActiveLots()

    /** True only in debug builds, where the offline simulator is compiled in. */
    fun offlineAvailable(): Boolean = OfflineBackend.isAvailable()

    // ------------------------------------------------------------------
    // LIVE API (source of truth for release builds)
    // ------------------------------------------------------------------

    suspend fun fetchPortfolio(settings: AppSettings): Result<RemotePortfolio> = runCatching {
        val service = requireService(settings)
        val response = service.getPortfolio()
        if (!response.isSuccessful) {
            throw IllegalStateException(
                httpError("خطا در دریافت پرتفوی از سرور", response.code(), response.errorBody()?.string())
            )
        }
        val body = response.body() ?: throw IllegalStateException("پاسخ پرتفوی از سرور خالی بود.")
        mapPortfolio(body)
    }

    suspend fun addPortfolioLot(
        settings: AppSettings,
        instrument: InstrumentInfo,
        quantity: Long,
        buyPriceRial: Long,
        notes: String
    ): Result<PortfolioLotView> = runCatching {
        val service = requireService(settings)
        val response = service.addPortfolioLot(
            AddPortfolioLotRequestDto(
                insCode = instrument.insCode,
                ticker = instrument.ticker,
                companyName = instrument.companyName.ifBlank { instrument.ticker },
                quantity = quantity,
                buyPriceRial = buyPriceRial,
                notes = notes.ifBlank { null }
            )
        )
        if (!response.isSuccessful) {
            throw IllegalStateException(
                httpError("ثبت خرید در سرور ناموفق بود", response.code(), response.errorBody()?.string())
            )
        }
        val body = response.body() ?: throw IllegalStateException("پاسخ ثبت خرید از سرور خالی بود.")
        mapLot(body)
    }

    suspend fun deletePortfolioLot(settings: AppSettings, lotId: Long): Result<Unit> = runCatching {
        val service = requireService(settings)
        val response = service.deletePortfolioLot(lotId)
        if (!response.isSuccessful) {
            throw IllegalStateException(
                httpError("حذف پله خرید از سرور ناموفق بود", response.code(), response.errorBody()?.string())
            )
        }
    }

    suspend fun setLotStopLoss(
        settings: AppSettings,
        lotId: Long,
        stopLossRial: Long
    ): Result<PortfolioLotView> = runCatching {
        val service = requireService(settings)
        val response = service.setLotStopLoss(
            lotId,
            com.example.data.remote.SetStopLossRequestDto(stopLossRial)
        )
        if (!response.isSuccessful) {
            throw IllegalStateException(
                httpError("ثبت حد ضرر ناموفق بود", response.code(), response.errorBody()?.string())
            )
        }
        val body = response.body() ?: throw IllegalStateException("پاسخ ثبت حد ضرر از سرور خالی بود.")
        mapLot(body)
    }

    suspend fun searchRemote(settings: AppSettings, query: String): Result<List<InstrumentInfo>> = runCatching {
        val service = requireService(settings)
        val response = service.searchInstruments(query.trim())
        if (!response.isSuccessful) {
            throw IllegalStateException(
                httpError("جستجوی نماد ناموفق بود", response.code(), response.errorBody()?.string())
            )
        }
        response.body().orEmpty().map { mapSearchInstrument(it) }
    }

    suspend fun fetchCandlesRemote(
        settings: AppSettings,
        insCode: String,
        days: Int = 90
    ): Result<List<CandlePoint>> = runCatching {
        val service = requireService(settings)
        fetchCandlesFromService(service, insCode, days)
    }

    suspend fun analyzeRemote(settings: AppSettings, insCode: String): Result<SymbolAnalysisResult> = runCatching {
        val service = requireService(settings)
        val response = service.analyzeSymbol(insCode, force = false)
        if (!response.isSuccessful) {
            throw IllegalStateException(
                httpError("تحلیل نماد ناموفق بود", response.code(), response.errorBody()?.string())
            )
        }
        val body = response.body() ?: throw IllegalStateException("پاسخ تحلیل نماد از سرور خالی بود.")
        val candles = runCatching { fetchCandlesFromService(service, insCode, 90) }.getOrDefault(emptyList())
        mapAnalysis(body, candles, sourceLabel = "سرور FastAPI")
    }

    suspend fun fetchLedgerRemote(settings: AppSettings): Result<LedgerPerformanceSummary> = runCatching {
        val service = requireService(settings)
        val response = service.getLedgerPerformance()
        if (!response.isSuccessful) {
            throw IllegalStateException(
                httpError("دریافت کارنامه از سرور ناموفق بود", response.code(), response.errorBody()?.string())
            )
        }
        val body = response.body() ?: throw IllegalStateException("پاسخ کارنامه از سرور خالی بود.")
        mapLedger(body)
    }

    fun streamHotPicksLive(settings: AppSettings, force: Boolean = false): Flow<HotPicksSseEvent> {
        return apiFactory.streamHotPicks(settings.serverBaseUrl, force)
            .catch { err ->
                emit(
                    HotPicksSseEvent.Error(
                        "ارتباط با سرور قطع شد (${err.localizedMessage?.take(60) ?: "خطای شبکه"}). دکمه «تلاش مجدد» را بزنید."
                    )
                )
            }
    }

    suspend fun checkSystemHealth(settings: AppSettings): SystemHealthSnapshot {
        if (!settings.isLiveFastApiMode) {
            return OfflineBackend.systemHealth(settings.serverBaseUrl, isLiveMode = false)
        }
        val service = apiFactory.createService(settings.serverBaseUrl)
            ?: return failedHealth(
                settings.serverBaseUrl,
                "آدرس سرور FastAPI معتبر یا تنظیم نشده است؛ آن را در بخش تنظیمات وارد کنید."
            )
        return runCatching {
            val response = service.getSystemHealth()
            val body = response.body()
            if (response.isSuccessful && body != null) {
                val mappedProviders = body.providers.map { dto ->
                    val (titleFa, roleFa) = providerDisplayMeta(dto.providerId)
                    val status = runCatching { ProviderStatus.valueOf(dto.status) }
                        .getOrDefault(ProviderStatus.DELAYED)
                    ProviderHealthItem(
                        id = dto.providerId,
                        nameFa = titleFa,
                        roleFa = roleFa,
                        status = status,
                        latencyMs = dto.latencyMs ?: 0,
                        quotaInfoFa = buildString {
                            append("مصرف روزانه: ${PersianNormalizer.toPersianDigits(dto.dailyQuotaUsed.toString())}")
                            dto.lastError?.takeIf { it.isNotBlank() }?.let { append(" • آخرین خطا: $it") }
                        }
                    )
                }
                SystemHealthSnapshot(
                    checkedAtEpoch = System.currentTimeMillis(),
                    isLiveMode = true,
                    serverUrl = settings.serverBaseUrl,
                    diskFreeGb = body.diskFreeGb,
                    overallMessageFa = if (body.detailVisible) {
                        "اتصال زنده به سرور FastAPI برقرار و تایید شد."
                    } else {
                        "اتصال زنده برقرار شد؛ جزئیات سلامت پنهان است چون توکن API برنامه با سرور هم‌خوانی ندارد."
                    },
                    providers = mappedProviders,
                    stopLossMessageFa = body.stopLoss?.messageFa,
                    stopLossUncoveredCount = body.stopLoss?.uncoveredLots ?: 0,
                    dataNoteFa = "منبع: سرور FastAPI (${settings.serverBaseUrl})",
                    backendVersion = body.version,
                    detailVisible = body.detailVisible,
                    dbSizeMb = body.storage?.dbSizeMb ?: 0.0,
                    localBackupCount = body.storage?.localBackupCount ?: 0,
                    backupsSizeMb = body.storage?.backupsSizeMb ?: 0.0,
                    marketHistoryRows = body.storage?.marketHistoryRows ?: 0,
                    symbolsWithHistory = body.storage?.symbolsWithHistory ?: 0
                )
            } else if (response.code() == 401 || response.code() == 403) {
                failedHealth(
                    settings.serverBaseUrl,
                    "دسترسی رد شد (کد ${response.code()}): توکن API برنامه با سرور همخوانی ندارد."
                )
            } else {
                failedHealth(
                    settings.serverBaseUrl,
                    "سرور پاسخ معتبر نداد (کد HTTP ${response.code()}). تنظیمات سرور را بررسی کنید."
                )
            }
        }.getOrElse { exc ->
            failedHealth(
                settings.serverBaseUrl,
                "اتصال به سرور برقرار نشد (${exc.localizedMessage?.take(60) ?: "خطای شبکه"})."
            )
        }
    }

    // ------------------------------------------------------------------
    // OFFLINE (debug simulator in debug builds; empty/no-data in release)
    // ------------------------------------------------------------------

    fun offlineSearch(query: String): List<InstrumentInfo> = OfflineBackend.search(query)

    fun offlineAllInstruments(): List<InstrumentInfo> = OfflineBackend.allInstruments()

    fun offlineLedger(): LedgerPerformanceSummary = OfflineBackend.ledgerPerformance()

    fun offlineStreamHotPicks(): Flow<HotPicksSseEvent> = OfflineBackend.streamHotPicks()

    fun offlineAnalyze(insCode: String, lots: List<PortfolioLotEntity>): SymbolAnalysisResult? =
        OfflineBackend.analyze(insCode, lots)

    suspend fun loadOfflinePortfolio(): RemotePortfolio {
        val lots = lotDao.observeActiveLots().first()
        val lotViews = lots.map { it.toView() }
        val weekAgoEpoch = System.currentTimeMillis() - (7L * 86_400_000L)
        val weeklyFees = lots.filter { it.buyDateEpoch >= weekAgoEpoch }.sumOf { it.feePaidRial }
        var unpricedCount = 0

        val holdings = lots.groupBy { it.insCode }.map { (insCode, symbolLots) ->
            val knownInstrument = OfflineBackend.findByInsCode(insCode)
            val analysis = if (knownInstrument != null) OfflineBackend.analyze(insCode, symbolLots) else null
            if (knownInstrument != null && analysis != null && knownInstrument.currentPriceRial > 0L) {
                val holder = analysis.holderCard
                PortfolioHoldingView(
                    insCode = insCode,
                    ticker = knownInstrument.ticker,
                    companyName = knownInstrument.companyName,
                    totalQuantity = holder.quantity,
                    avgBuyPriceRial = holder.avgBuyPriceRial,
                    currentPriceRial = knownInstrument.currentPriceRial,
                    currentValueRial = holder.quantity * knownInstrument.currentPriceRial,
                    breakEvenPriceRial = holder.breakEvenPriceRial,
                    netPnlRial = holder.netPnlRial,
                    netPnlPct = holder.netPnlPct,
                    paidFeesRial = symbolLots.sumOf { it.feePaidRial },
                    actionCode = holder.actionCode,
                    averagingDownLocked = holder.averagingDownLocked,
                    trafficLight = trafficLightFor(holder.actionCode, holder.averagingDownLocked),
                    shortAdviceFa = if (holder.averagingDownLocked) {
                        "منع میانگین‌کم‌کردن در ضرر • آماده خروج در پولبک"
                    } else {
                        holder.actionCode.labelFa
                    },
                    lotIds = symbolLots.map { it.id },
                    evidence = knownInstrument.evidence,
                    priceAvailable = true
                )
            } else {
                unpricedCount += 1
                val qty = symbolLots.sumOf { it.quantity }
                val costBasis = symbolLots.sumOf { it.quantity * it.buyPriceRial }
                val avgBuy = if (qty > 0L) costBasis / qty else 0L
                val firstLot = symbolLots.first()
                PortfolioHoldingView(
                    insCode = insCode,
                    ticker = firstLot.ticker,
                    companyName = firstLot.companyName,
                    totalQuantity = qty,
                    avgBuyPriceRial = avgBuy,
                    currentPriceRial = 0L,
                    currentValueRial = 0L,
                    breakEvenPriceRial = BourseMath.breakEvenPriceRial(avgBuy),
                    netPnlRial = 0L,
                    netPnlPct = 0.0,
                    paidFeesRial = symbolLots.sumOf { it.feePaidRial },
                    actionCode = null,
                    averagingDownLocked = false,
                    trafficLight = TrafficLight.AMBER,
                    shortAdviceFa = "قیمت لحظه‌ای در دسترس نیست",
                    lotIds = symbolLots.map { it.id },
                    evidence = emptyEvidenceBundle(firstLot.ticker),
                    priceAvailable = false,
                    priceUnavailableReasonFa = "قیمت زنده این نماد در دسترس نیست؛ در جمع کل لحاظ نشد."
                )
            }
        }.sortedByDescending { it.currentValueRial }

        val priced = holdings.filter { it.priceAvailable }
        val totalVal = priced.sumOf { it.currentValueRial }
        val totalInvested = priced.sumOf { it.totalQuantity * it.avgBuyPriceRial }
        val totalNetPnl = priced.sumOf { it.netPnlRial }
        val totalNetPnlPct = if (totalInvested > 0L) {
            (totalNetPnl.toDouble() / totalInvested.toDouble()) * 100.0
        } else 0.0

        return RemotePortfolio(
            summary = PortfolioSummary(
                totalValueRial = totalVal,
                totalInvestedRial = totalInvested,
                totalNetPnlRial = totalNetPnl,
                totalNetPnlPct = totalNetPnlPct,
                weeklyCommissionsPaidRial = weeklyFees,
                holdings = holdings,
                unpricedHoldingsCount = unpricedCount,
                generatedAtEpoch = System.currentTimeMillis(),
                dataNoteFa = "منبع: شبیه‌ساز آفلاین (فقط نسخه دیباگ)"
            ),
            lots = lotViews
        )
    }

    suspend fun addOfflineLot(
        instrument: InstrumentInfo,
        quantity: Long,
        buyPriceRial: Long,
        notes: String
    ) {
        val fee = BourseMath.estimatedBuyFeeRial(quantity, buyPriceRial)
        lotDao.insertLot(
            PortfolioLotEntity(
                insCode = instrument.insCode,
                ticker = instrument.ticker,
                companyName = instrument.companyName,
                quantity = quantity,
                buyPriceRial = buyPriceRial,
                feePaidRial = fee,
                buyDateEpoch = System.currentTimeMillis(),
                notes = notes
            )
        )
    }

    suspend fun deleteOfflineLot(lotId: Long) {
        lotDao.deleteLotById(lotId)
    }

    suspend fun setCurrencyUnit(unit: com.example.util.CurrencyUnit) = prefsRepo.setCurrencyUnit(unit)
    suspend fun setLiveFastApiMode(enabled: Boolean) = prefsRepo.setLiveFastApiMode(enabled)
    suspend fun setServerBaseUrl(url: String) = prefsRepo.setServerBaseUrl(url)
    suspend fun markOnboardingSeen() = prefsRepo.markOnboardingSeen()

    // ------------------------------------------------------------------
    // Mapping helpers
    // ------------------------------------------------------------------

    private fun requireService(settings: AppSettings): BourseFastApiService {
        val normalized = apiFactory.normalizeBaseUrl(settings.serverBaseUrl)
            ?: throw IllegalStateException("آدرس سرور FastAPI معتبر یا تنظیم نشده است؛ آن را در بخش تنظیمات وارد کنید.")
        return apiFactory.createService(normalized)
            ?: throw IllegalStateException("ساخت کلاینت سرور ناموفق بود.")
    }

    private fun httpError(prefix: String, code: Int, rawBody: String?): String {
        val detail = rawBody?.let { extractDetail(it) }
        return when (code) {
            401, 403 -> "$prefix: دسترسی رد شد (کد $code). توکن API برنامه با سرور همخوانی ندارد."
            422 -> "$prefix: داده ورودی نامعتبر است (کد ۴۲۲)" + (detail?.let { " — $it" } ?: "")
            429 -> "$prefix: تعداد درخواست‌ها زیاد است (کد ۴۲۹). کمی بعد دوباره تلاش کنید."
            else -> "$prefix (کد HTTP $code)" + (detail?.let { " — $it" } ?: "")
        }
    }

    private fun extractDetail(rawBody: String): String? {
        val match = Regex("\"detail\"\\s*:\\s*\"([^\"]+)\"").find(rawBody) ?: return null
        return match.groupValues[1].take(120)
    }

    private fun failedHealth(serverUrl: String, message: String): SystemHealthSnapshot =
        SystemHealthSnapshot(
            checkedAtEpoch = System.currentTimeMillis(),
            isLiveMode = true,
            serverUrl = serverUrl,
            diskFreeGb = 0.0,
            overallMessageFa = message,
            providers = listOf(
                ProviderHealthItem(
                    id = "fastapi_gateway",
                    nameFa = "درگاه سرور FastAPI",
                    roleFa = serverUrl.ifBlank { "آدرس تنظیم نشده" },
                    status = ProviderStatus.FAILED,
                    latencyMs = 0,
                    quotaInfoFa = "بررسی دامنه، SSL، توکن API و فعال بودن سرویس"
                )
            ),
            dataNoteFa = "منبع: تلاش اتصال به سرور FastAPI"
        )

    private fun providerDisplayMeta(providerId: String): Pair<String, String> = when (providerId) {
        "tsetmc" -> "تابلوی بورس (TSETMC)" to "قیمت لحظه‌ای، صف و حقیقی/حقوقی"
        "brsapi" -> "پشتیبان بازار (BrsApi.ir)" to "فالبک تابلوی بورس و نرخ طلا/ارز"
        "codal" -> "سامانه کدال (Codal.ir)" to "اطلاعیه‌ها، شفاف‌سازی و گزارش ماهانه"
        "commodities" -> "شاخص کلان و کامودیتی" to "اثر نرخ دلار، طلا و نفت بر گروه‌ها"
        "news_search", "news_rss" -> "خزشگر اخبار و شایعات" to "RSS موازی + خوشه‌بندی ضدتکرار"
        "ai_engine" -> "هسته استدلال AI" to "Gemini Worker / درگاه ایرانی / پشتیبان قطعی"
        else -> providerId.uppercase() to "سرویس متصل روی سرور FastAPI"
    }

    private fun mapPortfolio(dto: PortfolioResponseDto): RemotePortfolio {
        val holdings = dto.holdings.map { mapHolding(it) }.sortedByDescending { it.currentValueRial }
        val lots = dto.lots.map { mapLot(it) }
        val noteParts = mutableListOf<String>()
        if (dto.unpricedHoldingsCount > 0) {
            noteParts += "قیمت ${PersianNormalizer.toPersianDigits(dto.unpricedHoldingsCount.toString())} نماد از سرور در دسترس نبود و در جمع کل لحاظ نشد."
        }
        val summary = PortfolioSummary(
            totalValueRial = dto.totalValueRial,
            totalInvestedRial = dto.totalInvestedRial,
            totalNetPnlRial = dto.totalNetPnlRial,
            totalNetPnlPct = dto.totalNetPnlPct,
            weeklyCommissionsPaidRial = dto.weeklyCommissionsPaidRial,
            holdings = holdings,
            unpricedHoldingsCount = dto.unpricedHoldingsCount,
            generatedAtEpoch = parseUtcIsoToEpochOrNull(dto.generatedAtUtc) ?: System.currentTimeMillis(),
            dataNoteFa = noteParts.joinToString(" ").ifBlank { null }
        )
        return RemotePortfolio(summary, lots)
    }

    private fun mapHolding(dto: com.example.data.remote.PortfolioHoldingDto): PortfolioHoldingView {
        val action = dto.actionCode?.let { runCatching { HolderActionCode.valueOf(it) }.getOrNull() }
        val light = if (!dto.priceAvailable) {
            TrafficLight.AMBER
        } else {
            trafficLightFor(action, dto.averagingDownLocked)
        }
        val advice = when {
            !dto.priceAvailable -> "قیمت لحظه‌ای در دسترس نیست"
            dto.averagingDownLocked -> "منع میانگین‌کم‌کردن در ضرر • آماده خروج در پولبک"
            action != null -> action.labelFa
            else -> "بدون تحلیل (داده کافی نیست)"
        }
        return PortfolioHoldingView(
            insCode = dto.insCode,
            ticker = dto.ticker,
            companyName = dto.companyName.ifBlank { dto.ticker },
            totalQuantity = dto.quantity,
            avgBuyPriceRial = dto.avgBuyPriceRial,
            currentPriceRial = if (dto.priceAvailable) dto.currentPriceRial else 0L,
            currentValueRial = if (dto.priceAvailable) dto.currentValueRial else 0L,
            breakEvenPriceRial = dto.breakEvenPriceRial,
            netPnlRial = if (dto.priceAvailable) dto.netPnlRial else 0L,
            netPnlPct = if (dto.priceAvailable) dto.netPnlPct else 0.0,
            paidFeesRial = dto.paidFeesRial,
            actionCode = if (dto.priceAvailable) action else null,
            averagingDownLocked = dto.priceAvailable && dto.averagingDownLocked,
            trafficLight = light,
            shortAdviceFa = advice,
            lotIds = emptyList(),
            evidence = mapEvidenceDto(dto.evidence, dto.ticker),
            priceAvailable = dto.priceAvailable,
            priceUnavailableReasonFa = dto.priceUnavailableReasonFa
        )
    }

    private fun mapLot(dto: com.example.data.remote.PortfolioLotDto): PortfolioLotView =
        PortfolioLotView(
            id = dto.id,
            insCode = dto.insCode,
            ticker = dto.ticker,
            companyName = dto.companyName,
            quantity = dto.quantity,
            buyPriceRial = dto.buyPriceRial,
            feePaidRial = dto.feePaidRial,
            buyDateEpoch = parseUtcIsoToEpochOrNull(dto.buyDateUtc) ?: System.currentTimeMillis(),
            notes = dto.notes.orEmpty(),
            stopLossRial = dto.stopLossRial,
            stopLossStatus = dto.stopLossStatus,
            highWaterMarkRial = dto.highWaterMarkRial
        )

    private fun mapSearchInstrument(dto: SearchInstrumentDto): InstrumentInfo =
        InstrumentInfo(
            insCode = dto.insCode,
            ticker = dto.ticker,
            companyName = dto.companyName.ifBlank { dto.ticker },
            marketType = mapMarketType(dto.marketType),
            sectorName = dto.sectorName.orEmpty(),
            currentPriceRial = dto.currentPriceRial ?: dto.closePriceRial ?: 0L,
            dailyChangePct = dto.dailyChangePct ?: 0.0,
            volumeRatioToMonthly = 0.0,
            buyerPowerRatio = 0.0,
            realMoneyFlowBillionToman = 0.0,
            pe = 0.0,
            sectorPe = 0.0,
            rsi14 = 0.0,
            supportRial = 0L,
            resistanceRial = 0L,
            atrStopLossRial = 0L,
            evidence = emptyEvidenceBundle(dto.ticker),
            dataDateInt = dto.dataDate,
            dataSourceLabelFa = "سرور FastAPI"
        )

    private suspend fun fetchCandlesFromService(
        service: BourseFastApiService,
        insCode: String,
        days: Int
    ): List<CandlePoint> {
        val response = service.getCandles(insCode, days)
        if (!response.isSuccessful) {
            throw IllegalStateException(httpError("دریافت کندل ناموفق بود", response.code(), response.errorBody()?.string()))
        }
        return response.body()?.candles.orEmpty()
            .sortedBy { it.dateInt }
            .map { mapCandle(it) }
            .filter { it.close > 0L }
    }

    private fun mapCandle(dto: CandleDto): CandlePoint {
        val raw = dto.dateInt.toString()
        val label = if (raw.length == 8) {
            PersianNormalizer.toPersianDigits("${raw.substring(4, 6)}/${raw.substring(6, 8)}")
        } else {
            PersianNormalizer.toPersianDigits(raw)
        }
        return CandlePoint(
            label = label,
            open = dto.open.roundToLong(),
            high = dto.high.roundToLong(),
            low = dto.low.roundToLong(),
            close = dto.close.roundToLong(),
            volumeMillion = dto.volume / 1_000_000.0
        )
    }

    private fun mapAnalysis(
        dto: AnalysisResponseDto,
        candles: List<CandlePoint>,
        sourceLabel: String
    ): SymbolAnalysisResult {
        val tech = dto.technicalIndicators
        val buyerDto = dto.buyerCard
        val holderDto = dto.holderCard
        val lastPrice = dto.lastPriceRial.takeIf { it > 0L } ?: dto.currentPriceRial
        val buyEvidence = mapEvidenceDto(buyerDto?.evidence, dto.ticker)
        val holderEvidence = mapEvidenceDto(holderDto?.evidence, dto.ticker)
        val instrument = InstrumentInfo(
            insCode = dto.insCode,
            ticker = dto.ticker,
            companyName = dto.companyName.ifBlank { dto.ticker },
            marketType = mapMarketType(dto.marketType),
            sectorName = "",
            currentPriceRial = lastPrice,
            dailyChangePct = dto.dailyChangePct,
            volumeRatioToMonthly = tech?.volumeRatio20d ?: 0.0,
            buyerPowerRatio = 0.0,
            realMoneyFlowBillionToman = 0.0,
            pe = 0.0,
            sectorPe = 0.0,
            rsi14 = tech?.rsi14 ?: 0.0,
            supportRial = tech?.supportRial?.roundToLong() ?: buyerDto?.stopLossRial ?: 0L,
            resistanceRial = tech?.resistanceRial?.roundToLong() ?: buyerDto?.targetRial ?: 0L,
            atrStopLossRial = tech?.atrStopLossRial?.roundToLong() ?: buyerDto?.stopLossRial ?: 0L,
            candles = candles,
            codalReports = emptyList(),
            evidence = buyEvidence,
            dataDateInt = dto.dataDate,
            dataSourceLabelFa = sourceLabel
        )
        val metricsDto = dto.metrics3d
        val metrics = Metrics3D(
            dataQualityPct = (metricsDto?.dataQualityPct ?: 0).coerceIn(0, 100),
            confluenceScore = (metricsDto?.confluenceScore ?: 0).coerceIn(0, 100),
            riskLevel = runCatching { RiskLevel.valueOf(metricsDto?.riskLevel ?: "MEDIUM") }
                .getOrDefault(RiskLevel.MEDIUM)
        )
        val buyerAction = runCatching { BuyerActionCode.valueOf(buyerDto?.actionCode ?: "WAIT") }
            .getOrDefault(BuyerActionCode.WAIT)
        val buyerCard = com.example.data.model.BuyerCard(
            actionCode = buyerAction,
            entryLowRial = buyerDto?.entryZoneRial?.getOrNull(0) ?: lastPrice,
            entryHighRial = buyerDto?.entryZoneRial?.getOrNull(1) ?: lastPrice,
            step1Pct = buyerDto?.step1Pct ?: 0,
            step2Pct = buyerDto?.step2Pct ?: 0,
            stopLossRial = buyerDto?.stopLossRial ?: 0L,
            targetRial = buyerDto?.targetRial ?: 0L,
            netExpectedProfitPct = buyerDto?.netExpectedProfitPct ?: 0.0,
            rationaleFa = buyerDto?.rationaleFa.orEmpty(),
            guardrailNoteFa = buyerDto?.guardrailNoteFa,
            evidence = buyEvidence
        )
        val holderAction = runCatching { HolderActionCode.valueOf(holderDto?.actionCode ?: "HOLD") }
            .getOrDefault(HolderActionCode.HOLD)
        val holderCard = com.example.data.model.HolderCard(
            isOwned = holderDto?.isOwned ?: false,
            quantity = holderDto?.quantity ?: 0L,
            avgBuyPriceRial = holderDto?.avgBuyPriceRial ?: 0L,
            breakEvenPriceRial = holderDto?.breakEvenPriceRial ?: 0L,
            netPnlRial = holderDto?.netPnlRial ?: 0L,
            netPnlPct = holderDto?.netPnlPct ?: 0.0,
            actionCode = holderAction,
            trailingStopRial = holderDto?.trailingStopRial ?: 0L,
            averagingDownLocked = holderDto?.averagingDownLocked ?: false,
            averagingDownWarningFa = holderDto?.averagingDownWarningFa,
            rationaleFa = holderDto?.rationaleFa.orEmpty(),
            evidence = holderEvidence
        )
        return SymbolAnalysisResult(
            instrument = instrument,
            metrics3D = metrics,
            buyerCard = buyerCard,
            holderCard = holderCard,
            dataDateInt = dto.dataDate,
            lastPriceRial = lastPrice.takeIf { it > 0L },
            closePriceRial = dto.closePriceRial.takeIf { it > 0L },
            signal = mapSignalDto(dto.signal),
            dataSourceLabelFa = sourceLabel
        )
    }

    private fun mapLedger(dto: com.example.data.remote.LedgerPerformanceDto): LedgerPerformanceSummary {
        val records = dto.records.map { rec ->
            val evaluatedRec = rec.eval5dReturnPct != null ||
                rec.eval20dReturnPct != null ||
                rec.eval60dReturnPct != null
            val sourceLabel = when (rec.sourceType.lowercase()) {
                "hot_picks" -> "پیشنهاد داغ"
                "analysis" -> "تحلیل نماد"
                else -> rec.sourceType.ifBlank { "سیستم" }
            }
            LedgerRecord(
                id = rec.id.ifBlank { "${rec.insCode}-${rec.createdAt}" },
                sourceLabelFa = sourceLabel,
                ticker = rec.ticker,
                actionLabelFa = labelForAction(rec.actionCode),
                confluenceScore = rec.confluenceScore,
                dateJalali = JalaliCalendar.formatEpochToJalali(
                    parseUtcIsoToEpochOrNull(rec.createdAt) ?: 0L
                ),
                eval5dPct = rec.eval5dReturnPct,
                eval20dPct = rec.eval20dReturnPct,
                eval60dPct = rec.eval60dReturnPct,
                benchmark20dPct = rec.benchmark20dPct,
                evaluated = evaluatedRec,
                horizonLabelFa = horizonLabelFor(rec.horizon),
                engineVersion = rec.engineVersion,
                targetHit = rec.targetHit?.let { it == 1 },
                stopHit = rec.stopHit?.let { it == 1 }
            )
        }
        val byAction = dto.byAction.map { item ->
            LedgerActionBreakdown(
                actionCode = item.actionCode,
                labelFa = labelForAction(item.actionCode),
                total = item.total,
                evaluated = item.evaluated,
                winRatePct = item.winRatePct,
                avg20dReturnPct = item.avg20dReturnPct,
                median20dReturnPct = item.median20dReturnPct,
                targetHitPct = item.targetHitPct,
                stopHitPct = item.stopHitPct
            )
        }
        return LedgerPerformanceSummary(
            winRatePct = dto.winRatePct,
            avg5dReturnPct = dto.avg5dReturnPct,
            avg20dReturnPct = dto.avg20dReturnPct,
            avg60dReturnPct = dto.avg60dReturnPct,
            tedpix20dBenchmarkPct = dto.tedpix20dBenchmarkPct,
            alphaVsIndexPct = dto.alphaVsIndexPct,
            records = records,
            totalRecommendations = dto.totalRecommendations,
            evaluatedCount = dto.evaluatedCount,
            median5dReturnPct = if (dto.evaluatedCount > 0) dto.median5dReturnPct else null,
            median20dReturnPct = if (dto.evaluatedCount > 0) dto.median20dReturnPct else null,
            median60dReturnPct = if (dto.evaluatedCount > 0) dto.median60dReturnPct else null,
            dataNoteFa = if (dto.totalRecommendations == 0) {
                "هنوز توصیه‌ای در کارنامه ثبت نشده است؛ آمار فقط از رکوردهای واقعی سرور ساخته می‌شود."
            } else null,
            allRecordsCount = dto.allRecordsCount,
            experimentalLabel = dto.experimentalLabel,
            byAction = byAction
        )
    }

    private fun horizonLabelFor(horizon: String?): String? = when (horizon?.uppercase()) {
        "SHORT" -> "کوتاه‌مدت"
        "MEDIUM" -> "میان‌مدت"
        else -> null
    }

    private fun labelForAction(code: String): String {
        val buyer = runCatching { BuyerActionCode.valueOf(code) }.getOrNull()
        if (buyer != null) return buyer.labelFa
        val holder = runCatching { HolderActionCode.valueOf(code) }.getOrNull()
        if (holder != null) return holder.labelFa
        return code.ifBlank { "—" }
    }

    private fun mapMarketType(raw: String): MarketType = when (raw.uppercase()) {
        "FARABOURSE" -> MarketType.FARABOURSE
        "ETF", "FUND" -> MarketType.ETF
        else -> MarketType.BOURSE
    }

    private fun parseUtcIsoToEpochOrNull(iso: String?): Long? {
        if (iso.isNullOrBlank()) return null
        return runCatching {
            val clean = iso.trim().substringBefore('.').removeSuffix("Z").take(19)
            val sdf = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US)
            sdf.timeZone = TimeZone.getTimeZone("UTC")
            sdf.parse(clean)?.time
        }.getOrNull()
    }

    private fun PortfolioLotEntity.toView(): PortfolioLotView = PortfolioLotView(
        id = id,
        insCode = insCode,
        ticker = ticker,
        companyName = companyName,
        quantity = quantity,
        buyPriceRial = buyPriceRial,
        feePaidRial = feePaidRial,
        buyDateEpoch = buyDateEpoch,
        notes = notes
    )
}

/** Traffic light derived from real holder action; AMBER when there is no analysis. */
fun trafficLightFor(action: HolderActionCode?, locked: Boolean): TrafficLight = when {
    action == null -> TrafficLight.AMBER
    locked -> TrafficLight.RED
    action == HolderActionCode.EXIT_ALERT -> TrafficLight.RED
    action == HolderActionCode.HOLD -> TrafficLight.GREEN
    else -> TrafficLight.AMBER
}
