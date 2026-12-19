package com.salisalvia.bourseintel.data.repository

import com.salisalvia.bourseintel.data.local.AppPreferencesRepository
import com.salisalvia.bourseintel.data.local.AppSettings
import com.salisalvia.bourseintel.data.local.PortfolioLotDao
import com.salisalvia.bourseintel.data.local.PortfolioLotEntity
import com.salisalvia.bourseintel.data.model.CodalEvidence
import com.salisalvia.bourseintel.data.model.EvidenceBundle
import com.salisalvia.bourseintel.data.model.HotPicksResult
import com.salisalvia.bourseintel.data.model.HotPicksSseEvent
import com.salisalvia.bourseintel.data.model.InstrumentInfo
import com.salisalvia.bourseintel.data.model.LedgerPerformanceSummary
import com.salisalvia.bourseintel.data.model.PortfolioHoldingView
import com.salisalvia.bourseintel.data.model.PortfolioSummary
import com.salisalvia.bourseintel.data.model.ProviderHealthItem
import com.salisalvia.bourseintel.data.model.ProviderStatus
import com.salisalvia.bourseintel.data.model.SymbolAnalysisResult
import com.salisalvia.bourseintel.data.model.SystemHealthSnapshot
import com.salisalvia.bourseintel.data.model.TrafficLight
import com.salisalvia.bourseintel.data.remote.AddPortfolioLotRequestDto
import com.salisalvia.bourseintel.data.remote.FastApiClientFactory
import com.salisalvia.bourseintel.data.remote.LiveMappers
import com.salisalvia.bourseintel.data.simulator.TseMarketSimulator
import com.salisalvia.bourseintel.util.BourseMath
import com.salisalvia.bourseintel.util.CurrencyUnit
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.first

/**
 * Data source switch:
 * - Offline mode: the on-device simulator supplies all market data.
 * - Live mode: ONLY real data returned by the FastAPI server is used. If the server fails,
 *   the affected screen shows an explicit notice/error and never falls back to simulator data.
 */
class BourseRepository(
    private val lotDao: PortfolioLotDao,
    private val prefsRepo: AppPreferencesRepository,
    private val apiFactory: FastApiClientFactory = FastApiClientFactory()
) {
    val settingsFlow: Flow<AppSettings> = prefsRepo.settingsFlow

    val activeLotsFlow: Flow<List<PortfolioLotEntity>> = lotDao.observeActiveLots()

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
        val localId = lotDao.insertLot(entity)

        val settings = prefsRepo.settingsFlow.first()
        if (settings.isLiveFastApiMode) {
            runCatching {
                val service = apiFactory.createService(settings.serverBaseUrl) ?: return@runCatching
                val resp = service.addPortfolioLot(
                    AddPortfolioLotRequestDto(
                        insCode = instrument.insCode,
                        ticker = instrument.ticker,
                        companyName = instrument.companyName,
                        quantity = quantity,
                        buyPriceRial = buyPriceRial,
                        notes = notes.ifBlank { null }
                    )
                )
                val remote = resp.body()
                if (resp.isSuccessful && remote != null && remote.id > 0L) {
                    lotDao.updateRemoteId(localId, remote.id)
                }
            }
        }
    }

    suspend fun deleteLot(lotId: Long) {
        val lot = lotDao.getLotById(lotId)
        val settings = prefsRepo.settingsFlow.first()
        val remoteId = lot?.remoteId
        if (remoteId != null && settings.isLiveFastApiMode) {
            runCatching {
                apiFactory.createService(settings.serverBaseUrl)?.deletePortfolioLot(remoteId)
            }
        }
        lotDao.deleteLotById(lotId)
    }

    suspend fun searchInstruments(query: String, settings: AppSettings): List<InstrumentInfo> {
        if (!settings.isLiveFastApiMode) return TseMarketSimulator.search(query)
        val service = apiFactory.createService(settings.serverBaseUrl) ?: return emptyList()
        return runCatching {
            val resp = service.searchInstruments(query)
            val body = resp.body()
            if (resp.isSuccessful && body != null) {
                // Server results only — no built-in simulator catalog is merged in live mode.
                body.map { dto -> LiveMappers.mapSearchItem(dto) }
            } else {
                emptyList()
            }
        }.getOrElse { emptyList() }
    }

    fun allInstruments(): List<InstrumentInfo> = TseMarketSimulator.instruments

    fun analyzeSymbolLocal(
        insCode: String,
        lots: List<PortfolioLotEntity>
    ): SymbolAnalysisResult {
        val instrument = TseMarketSimulator.findByInsCode(insCode)
            ?: TseMarketSimulator.instruments.first()
        val ownedLots = lots.filter { it.insCode == instrument.insCode }
        return TseMarketSimulator.analyzeSymbol(instrument, ownedLots)
    }

    suspend fun analyzeSymbol(
        insCode: String,
        lots: List<PortfolioLotEntity>,
        settings: AppSettings,
        force: Boolean = false
    ): Result<SymbolAnalysisResult> {
        if (!settings.isLiveFastApiMode) return Result.success(analyzeSymbolLocal(insCode, lots))
        val service = apiFactory.createService(settings.serverBaseUrl)
            ?: return Result.failure(
                IllegalStateException(
                    "آدرس سرور FastAPI معتبر نیست؛ آن را در تب «کارنامه و سلامت» وارد و ذخیره کنید."
                )
            )
        return runCatching {
            val resp = service.analyzeSymbol(insCode, force)
            val body = resp.body()
            if (!resp.isSuccessful || body == null) {
                throw IllegalStateException(
                    when (resp.code()) {
                        404 -> "این نماد در منابع بازار سرور FastAPI پیدا نشد (کد 404)."
                        else -> "سرور FastAPI پاسخ معتبر برای تحلیل این نماد نداد (کد HTTP ${resp.code()})."
                    }
                )
            }
            // Server payload only — no simulator values are merged into live analysis.
            LiveMappers.mapAnalysis(body)
        }
    }

    suspend fun getPortfolioSummary(
        lots: List<PortfolioLotEntity>,
        settings: AppSettings
    ): PortfolioSummary {
        if (!settings.isLiveFastApiMode) return buildPortfolioSummary(lots)
        if (lots.isEmpty()) {
            return PortfolioSummary(0, 0, 0, 0.0, 0, emptyList())
        }
        val service = apiFactory.createService(settings.serverBaseUrl)
            ?: return unavailablePortfolioSummary(
                "آدرس سرور FastAPI معتبر نیست؛ برای دیدن ارزش زنده سبد آن را در تب «کارنامه و سلامت» تنظیم کنید."
            )
        return runCatching {
            // Push any local-only lots (e.g. added before enabling live mode) once.
            for (lot in lots.filter { it.remoteId == null }) {
                runCatching {
                    val resp = service.addPortfolioLot(
                        AddPortfolioLotRequestDto(
                            insCode = lot.insCode,
                            ticker = lot.ticker,
                            companyName = lot.companyName,
                            quantity = lot.quantity,
                            buyPriceRial = lot.buyPriceRial,
                            notes = lot.notes.ifBlank { null }
                        )
                    )
                    val remote = resp.body()
                    if (resp.isSuccessful && remote != null && remote.id > 0L) {
                        lotDao.updateRemoteId(lot.id, remote.id)
                    }
                }
            }
            val resp = service.getPortfolioSummary()
            val body = resp.body()
            if (resp.isSuccessful && body != null) {
                if (body.holdings.isEmpty()) {
                    unavailablePortfolioSummary(
                        "سرور FastAPI هنوز ارزش‌گذاری زنده‌ای برای پله‌های سبد برنگرداند؛ لطفاً اتصال و وضعیت سرور را بررسی کنید."
                    )
                } else {
                    LiveMappers.mapPortfolioSummary(body, lots)
                }
            } else {
                unavailablePortfolioSummary(
                    "سرور FastAPI پاسخ معتبر نداد (کد HTTP ${resp.code()}). جزئیات را در تب «کارنامه و سلامت» ببینید."
                )
            }
        }.getOrElse { exc ->
            unavailablePortfolioSummary(
                "اتصال به سرور FastAPI برقرار نشد (${exc.localizedMessage?.take(60) ?: "خطای شبکه"})."
            )
        }
    }

    fun streamHotPicks(
        settings: AppSettings,
        force: Boolean = false
    ): Flow<HotPicksSseEvent> {
        return if (settings.isLiveFastApiMode) {
            apiFactory.streamHotPicks(settings.serverBaseUrl, force)
                .catch { err ->
                    // Live mode never falls back to simulator data; report the error instead.
                    val reason = err.localizedMessage?.take(80) ?: "خطای شبکه"
                    emit(
                        HotPicksSseEvent.Error(
                            "اتصال زنده به سرور FastAPI برقرار نشد ($reason). در حالت زنده فقط داده واقعی سرور نمایش داده می‌شود."
                        )
                    )
                }
        } else {
            TseMarketSimulator.streamLiveHotPicks()
        }
    }

    fun getInitialHotPicks(): HotPicksResult = TseMarketSimulator.buildHotPicksResult()

    fun getLedgerPerformanceLocal(): LedgerPerformanceSummary = TseMarketSimulator.getLedgerPerformance()

    suspend fun getLedgerPerformance(settings: AppSettings): LedgerPerformanceSummary {
        if (!settings.isLiveFastApiMode) return getLedgerPerformanceLocal()
        val service = apiFactory.createService(settings.serverBaseUrl)
            ?: return emptyLedger(
                "آدرس سرور FastAPI معتبر نیست؛ کارنامه زنده از سرور خوانده نمی‌شود."
            )
        return runCatching {
            val resp = service.getLedgerPerformance()
            val body = resp.body()
            if (resp.isSuccessful && body != null) {
                LiveMappers.mapLedger(body)
            } else {
                emptyLedger("سرور FastAPI پاسخ معتبر برای کارنامه نداد (کد HTTP ${resp.code()}).")
            }
        }.getOrElse { exc ->
            emptyLedger(
                "اتصال به سرور FastAPI برقرار نشد (${exc.localizedMessage?.take(60) ?: "خطای شبکه"})."
            )
        }
    }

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
                        quotaInfoFa = if (!dto.lastError.isNullOrBlank()) {
                            "آخرین خطا: ${dto.lastError}"
                        } else {
                            "مصرف روزانه: ${dto.dailyQuotaUsed}"
                        }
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
        "gemini_search" -> "جستجوی وب Gemini" to "جستجوی خبری رایگان با Google Search"
        "tavily_search" -> "جستجوی Tavily" to "جستجوی خبری تکمیلی (سطح رایگان)"
        "brave_search" -> "جستجوی Brave" to "جستجوی وب تکمیلی (سطح رایگان)"
        "ai_engine" -> "هسته استدلال AI" to "Gemini / Groq / رله ابری / پشتیبان قطعی"
        "gemini_ai" -> "تحلیل Gemini" to "استدلال هوش مصنوعی (سطح رایگان)"
        "groq_ai" -> "تحلیل Groq" to "استدلال سریع هوش مصنوعی (سطح رایگان)"
        "cloud_relay" -> "رله ابری (Cloudflare)" to "درگاه سازگار OpenAI روی Worker"
        "domestic_ai" -> "درگاه سازگار OpenAI" to "درگاه داخلی یا بین‌المللی اختیاری"
        else -> providerId.uppercase() to "سرویس متصل روی سرور FastAPI"
    }

    suspend fun setCurrencyUnit(unit: CurrencyUnit) = prefsRepo.setCurrencyUnit(unit)
    suspend fun setLiveFastApiMode(enabled: Boolean) = prefsRepo.setLiveFastApiMode(enabled)
    suspend fun setServerBaseUrl(url: String) = prefsRepo.setServerBaseUrl(url)
    suspend fun markOnboardingSeen() = prefsRepo.markOnboardingSeen()

    private fun unavailablePortfolioSummary(reason: String): PortfolioSummary {
        return PortfolioSummary(
            totalValueRial = 0,
            totalInvestedRial = 0,
            totalNetPnlRial = 0,
            totalNetPnlPct = 0.0,
            weeklyCommissionsPaidRial = 0,
            holdings = emptyList(),
            noticeFa = "$reason در حالت زنده فقط داده واقعی سرور نمایش داده می‌شود؛ برای شبیه‌ساز آفلاین اتصال زنده را خاموش کنید."
        )
    }

    private fun emptyLedger(notice: String): LedgerPerformanceSummary {
        return LedgerPerformanceSummary(
            winRatePct = 0.0,
            avg5dReturnPct = 0.0,
            avg20dReturnPct = 0.0,
            avg60dReturnPct = 0.0,
            tedpix20dBenchmarkPct = 0.0,
            alphaVsIndexPct = 0.0,
            records = emptyList(),
            noticeFa = notice
        )
    }

    /** Offline-only summary built from the built-in simulator. */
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
                    actionCode = com.salisalvia.bourseintel.data.model.HolderActionCode.HOLD_SHORT,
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
