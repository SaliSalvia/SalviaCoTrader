package com.example.data.repository

import com.example.data.local.AppPreferencesRepository
import com.example.data.local.AppSettings
import com.example.data.local.PortfolioLotDao
import com.example.data.local.PortfolioLotEntity
import com.example.data.model.CodalEvidence
import com.example.data.model.EvidenceBundle
import com.example.data.model.HotPicksResult
import com.example.data.model.HotPicksSseEvent
import com.example.data.model.InstrumentInfo
import com.example.data.model.LedgerPerformanceSummary
import com.example.data.model.PortfolioHoldingView
import com.example.data.model.PortfolioSummary
import com.example.data.model.ProviderHealthItem
import com.example.data.model.ProviderStatus
import com.example.data.model.SymbolAnalysisResult
import com.example.data.model.SystemHealthSnapshot
import com.example.data.model.TrafficLight
import com.example.data.remote.AddPortfolioLotRequestDto
import com.example.data.remote.FastApiClientFactory
import com.example.data.simulator.TseMarketSimulator
import com.example.util.BourseMath
import com.example.util.CurrencyUnit
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

class BourseRepository(
    private val lotDao: PortfolioLotDao,
    private val prefsRepo: AppPreferencesRepository,
    private val apiFactory: FastApiClientFactory = FastApiClientFactory()
) {
    val settingsFlow: Flow<AppSettings> = prefsRepo.settingsFlow

    val activeLotsFlow: Flow<List<PortfolioLotEntity>> = lotDao.observeActiveLots()

    val portfolioSummaryFlow: Flow<PortfolioSummary> = activeLotsFlow.map { lots ->
        buildPortfolioSummary(lots)
    }

    suspend fun ensureSeedPortfolioIfEmpty() {
        if (lotDao.getTotalCount() == 0) {
            lotDao.insertAll(TseMarketSimulator.defaultFatherLots())
        }
    }

    suspend fun addPortfolioLot(
        instrument: InstrumentInfo,
        quantity: Long,
        buyPriceRial: Long,
        notes: String
    ) {
        val fee = BourseMath.estimatedBuyFeeRial(quantity, buyPriceRial)
        val entity = PortfolioLotEntity(
            insCode = instrument.insCode,
            ticker = instrument.ticker,
            companyName = instrument.companyName,
            quantity = quantity,
            buyPriceRial = buyPriceRial,
            feePaidRial = fee,
            buyDateEpoch = System.currentTimeMillis(),
            notes = notes
        )
        lotDao.insertLot(entity)

        val settings = prefsRepo.settingsFlow.first()
        if (settings.isLiveFastApiMode) {
            runCatching {
                apiFactory.createService(settings.serverBaseUrl)?.addPortfolioLot(
                    AddPortfolioLotRequestDto(
                        insCode = instrument.insCode,
                        ticker = instrument.ticker,
                        companyName = instrument.companyName,
                        quantity = quantity,
                        buyPriceRial = buyPriceRial,
                        notes = notes.ifBlank { null }
                    )
                )
            }
        }
    }

    suspend fun deleteLot(lotId: Long) {
        lotDao.deleteLotById(lotId)
    }

    fun searchInstruments(query: String): List<InstrumentInfo> =
        TseMarketSimulator.search(query)

    fun allInstruments(): List<InstrumentInfo> = TseMarketSimulator.instruments

    fun analyzeSymbol(
        insCode: String,
        lots: List<PortfolioLotEntity>
    ): SymbolAnalysisResult {
        val instrument = TseMarketSimulator.findByInsCode(insCode)
            ?: TseMarketSimulator.instruments.first()
        val ownedLots = lots.filter { it.insCode == instrument.insCode }
        return TseMarketSimulator.analyzeSymbol(instrument, ownedLots)
    }

    fun streamHotPicks(
        settings: AppSettings,
        force: Boolean = false
    ): Flow<HotPicksSseEvent> {
        return if (settings.isLiveFastApiMode) {
            apiFactory.streamHotPicks(settings.serverBaseUrl, force)
                .catch { err ->
                    // Transparent survival fallback so user knows live server wasn't reached
                    val reason = err.localizedMessage?.take(80) ?: "خطای شبکه"
                    emit(
                        HotPicksSseEvent.AiThoughtDelta(
                            "⚠️ اتصال زنده به سرور FastAPI برقرار نشد ($reason)؛ نمایش موقت شبیه‌ساز آفلاین.\n"
                        )
                    )
                    TseMarketSimulator.streamLiveHotPicks().collect { event -> emit(event) }
                }
        } else {
            TseMarketSimulator.streamLiveHotPicks()
        }
    }

    fun getInitialHotPicks(): HotPicksResult = TseMarketSimulator.buildHotPicksResult()

    fun getLedgerPerformance(): LedgerPerformanceSummary = TseMarketSimulator.getLedgerPerformance()

    suspend fun checkSystemHealth(settings: AppSettings): SystemHealthSnapshot {
        if (!settings.isLiveFastApiMode) {
            return TseMarketSimulator.getSimulatedSystemHealth(settings.serverBaseUrl, isLiveMode = false)
        }
        val service = apiFactory.createService(settings.serverBaseUrl)
            ?: return SystemHealthSnapshot(
                checkedAtEpoch = System.currentTimeMillis(),
                isLiveMode = true,
                serverUrl = settings.serverBaseUrl,
                diskFreeGb = 0.0,
                overallMessageFa = "آدرس سرور FastAPI معتبر نیست؛ فرمت صحیح: https://api.yourdomain.ir",
                providers = emptyList()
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
                        quotaInfoFa = "مصرف روزانه: ${dto.dailyQuotaUsed}"
                    )
                }
                SystemHealthSnapshot(
                    checkedAtEpoch = System.currentTimeMillis(),
                    isLiveMode = true,
                    serverUrl = settings.serverBaseUrl,
                    diskFreeGb = body.diskFreeGb,
                    overallMessageFa = "اتصال زنده به سرور FastAPI برقرار و تایید شد.",
                    providers = mappedProviders
                )
            } else {
                SystemHealthSnapshot(
                    checkedAtEpoch = System.currentTimeMillis(),
                    isLiveMode = true,
                    serverUrl = settings.serverBaseUrl,
                    diskFreeGb = 0.0,
                    overallMessageFa = "سرور پاسخ معتبر نداد (کد HTTP ${response.code()}). تنظیمات رانفلر را بررسی کنید.",
                    providers = listOf(
                        ProviderHealthItem(
                            id = "fastapi_gateway",
                            nameFa = "درگاه سرور FastAPI",
                            roleFa = settings.serverBaseUrl,
                            status = ProviderStatus.FAILED,
                            latencyMs = 0,
                            quotaInfoFa = "کد خطای HTTP: ${response.code()}"
                        )
                    )
                )
            }
        }.getOrElse { exc ->
            SystemHealthSnapshot(
                checkedAtEpoch = System.currentTimeMillis(),
                isLiveMode = true,
                serverUrl = settings.serverBaseUrl,
                diskFreeGb = 0.0,
                overallMessageFa = "اتصال به سرور برقرار نشد (${exc.localizedMessage?.take(60) ?: "خطای شبکه"}).",
                providers = listOf(
                    ProviderHealthItem(
                        id = "fastapi_gateway",
                        nameFa = "درگاه سرور FastAPI",
                        roleFa = settings.serverBaseUrl,
                        status = ProviderStatus.FAILED,
                        latencyMs = 0,
                        quotaInfoFa = "بررسی دامنه، SSL و فعال بودن سرویس رانفلر"
                    )
                )
            )
        }
    }

    private fun providerDisplayMeta(providerId: String): Pair<String, String> = when (providerId) {
        "tsetmc" -> "تابلوی بورس (TSETMC)" to "قیمت لحظه‌ای، صف و حقیقی/حقوقی"
        "brsapi" -> "پشتیبان بازار (BrsApi.ir)" to "فالبک تابلوی بورس و نرخ طلا/ارز"
        "codal" -> "سامانه کدال (Codal.ir)" to "اطلاعیه‌ها، شفاف‌سازی و گزارش ماهانه"
        "commodities" -> "شاخص کلان و کامودیتی" to "اثر نرخ دلار، طلا و نفت بر گروه‌ها"
        "news_search", "news_rss" -> "خزشگر اخبار و شایعات" to "RSS موازی + خوشه‌بندی ضدتکرار"
        "ai_engine" -> "هسته استدلال AI" to "Gemini Worker / درگاه ایرانی / پشتیبان قطعی"
        else -> providerId.uppercase() to "سرویس متصل روی سرور FastAPI"
    }

    suspend fun setCurrencyUnit(unit: CurrencyUnit) = prefsRepo.setCurrencyUnit(unit)
    suspend fun setLiveFastApiMode(enabled: Boolean) = prefsRepo.setLiveFastApiMode(enabled)
    suspend fun setServerBaseUrl(url: String) = prefsRepo.setServerBaseUrl(url)
    suspend fun markOnboardingSeen() = prefsRepo.markOnboardingSeen()

    private fun buildPortfolioSummary(lots: List<PortfolioLotEntity>): PortfolioSummary {
        val weekAgoEpoch = System.currentTimeMillis() - (7L * 86_400_000L)
        val weeklyFees = lots.filter { it.buyDateEpoch >= weekAgoEpoch }.sumOf { it.feePaidRial }

        val grouped = lots.groupBy { it.insCode }
        val holdings = grouped.map { (insCode, symbolLots) ->
            val knownInstrument = TseMarketSimulator.findByInsCode(insCode)
            if (knownInstrument != null) {
                val analysis = TseMarketSimulator.analyzeSymbol(knownInstrument, symbolLots)
                val holder = analysis.holderCard
                val currentVal = holder.quantity * knownInstrument.currentPriceRial
                val paidFees = symbolLots.sumOf { it.feePaidRial }
                val light = TseMarketSimulator.evaluateTrafficLight(
                    holder.actionCode,
                    holder.averagingDownLocked
                )
                PortfolioHoldingView(
                    insCode = insCode,
                    ticker = knownInstrument.ticker,
                    companyName = knownInstrument.companyName,
                    totalQuantity = holder.quantity,
                    avgBuyPriceRial = holder.avgBuyPriceRial,
                    currentPriceRial = knownInstrument.currentPriceRial,
                    currentValueRial = currentVal,
                    breakEvenPriceRial = holder.breakEvenPriceRial,
                    netPnlRial = holder.netPnlRial,
                    netPnlPct = holder.netPnlPct,
                    paidFeesRial = paidFees,
                    actionCode = holder.actionCode,
                    averagingDownLocked = holder.averagingDownLocked,
                    trafficLight = light,
                    shortAdviceFa = if (holder.averagingDownLocked) {
                        "منع میانگین‌کم‌کردن در ضرر • آماده خروج در پولبک"
                    } else {
                        holder.actionCode.labelFa
                    },
                    lotIds = symbolLots.map { it.id },
                    evidence = knownInstrument.evidence
                )
            } else {
                // Preserve real lot identity if symbol is not present in offline simulator catalog
                val qty = symbolLots.sumOf { it.quantity }
                val costBasis = symbolLots.sumOf { it.quantity * it.buyPriceRial }
                val avgBuy = if (qty > 0L) costBasis / qty else 0L
                val paidFees = symbolLots.sumOf { it.feePaidRial }
                val bEven = BourseMath.breakEvenPriceRial(avgBuy)
                val firstLot = symbolLots.first()
                PortfolioHoldingView(
                    insCode = insCode,
                    ticker = firstLot.ticker,
                    companyName = firstLot.companyName,
                    totalQuantity = qty,
                    avgBuyPriceRial = avgBuy,
                    currentPriceRial = avgBuy,
                    currentValueRial = costBasis,
                    breakEvenPriceRial = bEven,
                    netPnlRial = BourseMath.netProfitLossRial(qty, avgBuy, avgBuy),
                    netPnlPct = BourseMath.netProfitLossPct(avgBuy, avgBuy),
                    paidFeesRial = paidFees,
                    actionCode = com.example.data.model.HolderActionCode.HOLD_SHORT,
                    averagingDownLocked = false,
                    trafficLight = TrafficLight.AMBER,
                    shortAdviceFa = "برای قیمت لحظه‌ای به سرور FastAPI متصل شوید",
                    lotIds = symbolLots.map { it.id },
                    evidence = EvidenceBundle(
                        symbolTicker = firstLot.ticker,
                        technicalSummary = "داده لحظه‌ای این نماد در شبیه‌ساز آفلاین موجود نیست.",
                        orderbookFlowSummary = "نیازمند اتصال به سرور زنده.",
                        fundamentalCodal = CodalEvidence(
                            summary = "اطلاعیه‌های رسمی از codal.ir پس از اتصال سرور دریافت می‌شود.",
                            codalUrl = "https://codal.ir"
                        ),
                        newsAndRumors = emptyList(),
                        invalidationAndRisk = "تا دریافت قیمت زنده، پیش‌فرض سیستم «صبر» است."
                    )
                )
            }
        }.sortedByDescending { it.currentValueRial }

        val totalVal = holdings.sumOf { it.currentValueRial }
        val totalInvested = holdings.sumOf { it.totalQuantity * it.avgBuyPriceRial }
        val totalNetPnl = holdings.sumOf { it.netPnlRial }
        val totalNetPnlPct = if (totalInvested > 0L) {
            (totalNetPnl.toDouble() / totalInvested.toDouble()) * 100.0
        } else 0.0

        return PortfolioSummary(
            totalValueRial = totalVal,
            totalInvestedRial = totalInvested,
            totalNetPnlRial = totalNetPnl,
            totalNetPnlPct = totalNetPnlPct,
            weeklyCommissionsPaidRial = weeklyFees,
            holdings = holdings
        )
    }
}
