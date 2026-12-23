package com.example.viewmodel

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.BuildConfig
import com.example.data.local.AppPreferencesRepository
import com.example.data.local.AppSettings
import com.example.data.local.BourseDatabase
import com.example.data.model.EvidenceBundle
import com.example.data.model.HotPickHorizon
import com.example.data.model.HotPicksResult
import com.example.data.model.HotPicksSseEvent
import com.example.data.model.InstrumentInfo
import com.example.data.model.LedgerPerformanceSummary
import com.example.data.model.PortfolioLotView
import com.example.data.model.PortfolioSummary
import com.example.data.model.ScanStageId
import com.example.data.model.ScanStageState
import com.example.data.model.StageStatus
import com.example.data.model.SymbolAnalysisResult
import com.example.data.model.SystemHealthSnapshot
import com.example.data.repository.BourseRepository
import com.example.util.CurrencyFormatter
import com.example.util.CurrencyUnit
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

enum class MainTab(val route: String, val labelFa: String) {
    HOME("home", "خانه"),
    HOT_PICKS("hot_picks", "پیشنهادات داغ"),
    SEARCH("search", "جستجو"),
    PORTFOLIO("portfolio", "سبد من"),
    LEDGER_HEALTH("ledger_health", "کارنامه و سلامت")
}

data class HotPicksUiState(
    val isScanning: Boolean = false,
    val hasCompletedOnce: Boolean = false,
    val progressPercent: Int = 0,
    val etaSeconds: Int = 10,
    val activeRingCount: Int = 0,
    val currentStageMessageFa: String = "آماده شروع اسکن زنده سرور...",
    val stages: List<ScanStageState> = defaultStages(),
    val aiThoughtLog: String = "",
    val selectedHorizon: HotPickHorizon = HotPickHorizon.SHORT_TERM_DAYS,
    val result: HotPicksResult? = null,
    val errorMessage: String? = null
) {
    companion object {
        fun defaultStages(): List<ScanStageState> = listOf(
            ScanStageState(ScanStageId.MARKET_FILTER, StageStatus.PENDING, "در صف اجرا"),
            ScanStageState(ScanStageId.CHARTS_TA, StageStatus.PENDING, "در صف اجرا"),
            ScanStageState(ScanStageId.CODAL_SCAN, StageStatus.PENDING, "در صف اجرا"),
            ScanStageState(ScanStageId.WEB_NEWS, StageStatus.PENDING, "در صف اجرا"),
            ScanStageState(ScanStageId.AI_THINKING, StageStatus.PENDING, "در صف اجرا")
        )
    }
}

class BourseViewModel(application: Application) : AndroidViewModel(application) {
    private val database = BourseDatabase.getInstance(application)
    private val prefsRepo = AppPreferencesRepository(application)
    private val repository = BourseRepository(database.portfolioLotDao(), prefsRepo)

    val settings: StateFlow<AppSettings> = repository.settingsFlow.stateIn(
        scope = viewModelScope,
        started = SharingStarted.Eagerly,
        initialValue = AppSettings()
    )

    // ---- Portfolio (from server in live mode; from Room only in debug offline mode) ----
    private val _activeLots = MutableStateFlow<List<PortfolioLotView>>(emptyList())
    val activeLots: StateFlow<List<PortfolioLotView>> = _activeLots.asStateFlow()

    private val _portfolioSummary = MutableStateFlow(PortfolioSummary.empty("در حال دریافت پرتفوی از سرور..."))
    val portfolioSummary: StateFlow<PortfolioSummary> = _portfolioSummary.asStateFlow()

    private val _portfolioLoading = MutableStateFlow(false)
    val portfolioLoading: StateFlow<Boolean> = _portfolioLoading.asStateFlow()

    private val _uiMessage = MutableStateFlow<String?>(null)
    val uiMessage: StateFlow<String?> = _uiMessage.asStateFlow()

    private val _selectedTab = MutableStateFlow(MainTab.HOME)
    val selectedTab: StateFlow<MainTab> = _selectedTab.asStateFlow()

    private val _activeEvidence = MutableStateFlow<EvidenceBundle?>(null)
    val activeEvidence: StateFlow<EvidenceBundle?> = _activeEvidence.asStateFlow()

    // ---- Search ----
    private val _searchQuery = MutableStateFlow("")
    val searchQuery: StateFlow<String> = _searchQuery.asStateFlow()

    private val _searchResults = MutableStateFlow<List<InstrumentInfo>>(emptyList())
    val searchResults: StateFlow<List<InstrumentInfo>> = _searchResults.asStateFlow()

    private val _searchError = MutableStateFlow<String?>(null)
    val searchError: StateFlow<String?> = _searchError.asStateFlow()

    private var searchJob: Job? = null

    // ---- Symbol analysis ----
    private val _selectedSymbolInsCode = MutableStateFlow("")
    val selectedSymbolInsCode: StateFlow<String> = _selectedSymbolInsCode.asStateFlow()

    private val _selectedSymbolAnalysis = MutableStateFlow<SymbolAnalysisResult?>(null)
    val selectedSymbolAnalysis: StateFlow<SymbolAnalysisResult?> = _selectedSymbolAnalysis.asStateFlow()

    private val _analysisLoading = MutableStateFlow(false)
    val analysisLoading: StateFlow<Boolean> = _analysisLoading.asStateFlow()

    private val _analysisError = MutableStateFlow<String?>(null)
    val analysisError: StateFlow<String?> = _analysisError.asStateFlow()

    private var analysisJob: Job? = null

    // ---- Instrument catalog used by the "add lot" form ----
    private val _instrumentCatalog = MutableStateFlow<List<InstrumentInfo>>(emptyList())
    val instrumentCatalog: StateFlow<List<InstrumentInfo>> = _instrumentCatalog.asStateFlow()

    private val _catalogQuery = MutableStateFlow("")
    val catalogQuery: StateFlow<String> = _catalogQuery.asStateFlow()

    private var catalogJob: Job? = null

    // ---- Hot picks (SSE only; errors stay errors, never simulated data) ----
    private val _hotPicksState = MutableStateFlow(HotPicksUiState())
    val hotPicksState: StateFlow<HotPicksUiState> = _hotPicksState.asStateFlow()

    // ---- Ledger (real server records only) ----
    private val _ledgerPerformance = MutableStateFlow(
        LedgerPerformanceSummary.empty("در حال دریافت کارنامه از سرور...")
    )
    val ledgerPerformance: StateFlow<LedgerPerformanceSummary> = _ledgerPerformance.asStateFlow()

    // ---- System health ----
    private val _systemHealth = MutableStateFlow(
        SystemHealthSnapshot(
            checkedAtEpoch = System.currentTimeMillis(),
            isLiveMode = true,
            serverUrl = BuildConfig.API_BASE_URL,
            diskFreeGb = 0.0,
            overallMessageFa = "در حال بررسی سلامت سرویس‌ها...",
            providers = emptyList()
        )
    )
    val systemHealth: StateFlow<SystemHealthSnapshot> = _systemHealth.asStateFlow()

    private val _isCheckingHealth = MutableStateFlow(false)
    val isCheckingHealth: StateFlow<Boolean> = _isCheckingHealth.asStateFlow()

    private var scanJob: Job? = null

    init {
        viewModelScope.launch {
            val current = repository.settingsFlow.first()
            _systemHealth.update { it.copy(serverUrl = current.serverBaseUrl, isLiveMode = current.isLiveFastApiMode) }
            runSearchInternal(current, "")
            loadCatalogInternal(current, "")
            refreshPortfolioInternal(current)
            refreshLedgerInternal(current)
            refreshSystemHealthInternal(current)
        }
    }

    fun selectTab(tab: MainTab) {
        _selectedTab.value = tab
        when (tab) {
            MainTab.HOME -> refreshPortfolio()
            MainTab.PORTFOLIO -> {
                refreshPortfolio()
                viewModelScope.launch {
                    val current = repository.settingsFlow.first()
                    if (_instrumentCatalog.value.isEmpty()) loadCatalogInternal(current, _catalogQuery.value)
                }
            }
            MainTab.LEDGER_HEALTH -> {
                refreshLedger()
                refreshSystemHealth()
            }
            MainTab.HOT_PICKS -> {
                if (!_hotPicksState.value.isScanning && !_hotPicksState.value.hasCompletedOnce) {
                    startLiveHotPicksScan(force = false)
                }
            }
            MainTab.SEARCH -> Unit
        }
    }

    fun openHotPicksAndScan(force: Boolean = true) {
        _selectedTab.value = MainTab.HOT_PICKS
        startLiveHotPicksScan(force = force)
    }

    fun openSymbolAnalysis(insCode: String) {
        _selectedSymbolInsCode.value = insCode
        _selectedTab.value = MainTab.SEARCH
        analysisJob?.cancel()
        analysisJob = viewModelScope.launch {
            val current = repository.settingsFlow.first()
            _analysisLoading.value = true
            _analysisError.value = null
            _selectedSymbolAnalysis.value = null
            if (current.isLiveFastApiMode) {
                repository.analyzeRemote(current, insCode)
                    .onSuccess { _selectedSymbolAnalysis.value = it }
                    .onFailure { _analysisError.value = it.message ?: "تحلیل نماد ناموفق بود" }
            } else {
                val lots = database.portfolioLotDao().observeActiveLots().first()
                val result = repository.offlineAnalyze(insCode, lots)
                if (result != null) {
                    _selectedSymbolAnalysis.value = result
                } else {
                    _analysisError.value = if (repository.offlineAvailable()) {
                        "این نماد در فهرست آفلاین (دیباگ) موجود نیست."
                    } else {
                        "اتصال به سرور برقرار نیست؛ در نسخه انتشار داده جایگزینی نمایش داده نمی‌شود."
                    }
                }
            }
            _analysisLoading.value = false
        }
    }

    fun retrySymbolAnalysis() {
        val code = _selectedSymbolInsCode.value
        if (code.isNotBlank()) openSymbolAnalysis(code)
    }

    fun openEvidence(bundle: EvidenceBundle) {
        _activeEvidence.value = bundle
    }

    fun dismissEvidence() {
        _activeEvidence.value = null
    }

    fun updateSearchQuery(query: String) {
        _searchQuery.value = query
        searchJob?.cancel()
        searchJob = viewModelScope.launch {
            delay(250)
            val current = repository.settingsFlow.first()
            runSearchInternal(current, query)
        }
    }

    private suspend fun runSearchInternal(current: AppSettings, query: String) {
        if (current.isLiveFastApiMode) {
            repository.searchRemote(current, query)
                .onSuccess {
                    _searchResults.value = it
                    _searchError.value = null
                }
                .onFailure {
                    _searchResults.value = emptyList()
                    _searchError.value = it.message ?: "جستجوی نماد ناموفق بود."
                }
        } else {
            _searchResults.value = repository.offlineSearch(query)
            _searchError.value = null
        }
    }

    fun updateCatalogQuery(query: String) {
        _catalogQuery.value = query
        catalogJob?.cancel()
        catalogJob = viewModelScope.launch {
            delay(250)
            val current = repository.settingsFlow.first()
            loadCatalogInternal(current, query)
        }
    }

    private suspend fun loadCatalogInternal(current: AppSettings, query: String) {
        if (current.isLiveFastApiMode) {
            repository.searchRemote(current, query).onSuccess { _instrumentCatalog.value = it }
        } else {
            _instrumentCatalog.value = repository.offlineSearch(query)
        }
    }

    fun selectHorizon(horizon: HotPickHorizon) {
        _hotPicksState.update { it.copy(selectedHorizon = horizon) }
    }

    fun startLiveHotPicksScan(force: Boolean = true) {
        scanJob?.cancel()
        _hotPicksState.value = HotPicksUiState(
            isScanning = true,
            hasCompletedOnce = _hotPicksState.value.hasCompletedOnce,
            progressPercent = 2,
            etaSeconds = 10,
            activeRingCount = 1,
            currentStageMessageFa = "اتصال به سرور FastAPI برای اسکن زنده...",
            stages = HotPicksUiState.defaultStages(),
            aiThoughtLog = "",
            selectedHorizon = _hotPicksState.value.selectedHorizon,
            result = if (force) null else _hotPicksState.value.result,
            errorMessage = null
        )

        scanJob = viewModelScope.launch {
            val current = repository.settingsFlow.first()
            val stream = if (current.isLiveFastApiMode) {
                repository.streamHotPicksLive(current, force = force)
            } else {
                // Debug: offline simulator stream. Release: honest Error event (no data).
                repository.offlineStreamHotPicks()
            }
            stream.collect { event ->
                when (event) {
                    is HotPicksSseEvent.StageUpdate -> {
                        _hotPicksState.update { state ->
                            val updatedStages = state.stages.map { stage ->
                                when {
                                    event.stepId == ScanStageId.RISK_GUARD ->
                                        stage.copy(status = StageStatus.DONE, detailFa = "تکمیل شد")
                                    stage.stageId.ringIndex < event.stepId.ringIndex ->
                                        stage.copy(status = StageStatus.DONE, detailFa = "تکمیل شد")
                                    stage.stageId == event.stepId ->
                                        stage.copy(status = StageStatus.RUNNING, detailFa = event.messageFa)
                                    else -> stage
                                }
                            }
                            state.copy(
                                progressPercent = event.percent,
                                etaSeconds = event.etaSeconds,
                                activeRingCount = (event.stepId.ringIndex + 1).coerceIn(1, 5),
                                currentStageMessageFa = event.messageFa,
                                stages = updatedStages
                            )
                        }
                    }
                    is HotPicksSseEvent.AiThoughtDelta -> {
                        _hotPicksState.update { state ->
                            state.copy(aiThoughtLog = state.aiThoughtLog + event.delta)
                        }
                    }
                    is HotPicksSseEvent.FinalResult -> {
                        _hotPicksState.update { state ->
                            state.copy(
                                isScanning = false,
                                hasCompletedOnce = true,
                                progressPercent = 100,
                                etaSeconds = 0,
                                activeRingCount = 5,
                                currentStageMessageFa = "نتیجه اسکن زنده سرور آماده شد.",
                                stages = state.stages.map {
                                    it.copy(status = StageStatus.DONE, detailFa = "تکمیل شد")
                                },
                                result = event.result,
                                errorMessage = null
                            )
                        }
                    }
                    is HotPicksSseEvent.Error -> {
                        _hotPicksState.update { state ->
                            state.copy(
                                isScanning = false,
                                errorMessage = event.messageFa,
                                currentStageMessageFa = "اسکن ناموفق بود"
                            )
                        }
                    }
                }
            }
            _hotPicksState.update { state ->
                if (state.isScanning) {
                    state.copy(
                        isScanning = false,
                        errorMessage = state.errorMessage
                            ?: "استریم سرور بدون نتیجه پایان یافت. دکمه «تلاش مجدد» را بزنید."
                    )
                } else {
                    state
                }
            }
        }
    }

    fun addPortfolioLot(
        insCode: String,
        quantity: Long,
        priceInputInSelectedUnit: Long,
        notes: String
    ) {
        viewModelScope.launch {
            val current = repository.settingsFlow.first()
            val instrument = _instrumentCatalog.value.firstOrNull { it.insCode == insCode }
                ?: _searchResults.value.firstOrNull { it.insCode == insCode }
                ?: _selectedSymbolAnalysis.value?.instrument?.takeIf { it.insCode == insCode }
            if (instrument == null) {
                _uiMessage.value = "نماد انتخاب‌شده در فهرست سرور نیست؛ دوباره جستجو کنید."
                return@launch
            }
            val priceRial = if (current.currencyUnit == CurrencyUnit.TOMAN) {
                priceInputInSelectedUnit * 10L
            } else {
                priceInputInSelectedUnit
            }
            if (quantity <= 0L || priceRial <= 0L) {
                _uiMessage.value = "تعداد و قیمت باید بزرگ‌تر از صفر باشد."
                return@launch
            }
            if (current.isLiveFastApiMode) {
                repository.addPortfolioLot(current, instrument, quantity, priceRial, notes)
                    .onSuccess { lot ->
                        val stopNote = lot.stopLossRial?.let { stop ->
                            "حد ضرر محاسبه‌شده: ${CurrencyFormatter.formatPrice(stop, current.currencyUnit)}"
                        } ?: "حد ضرر در دسترس نبود؛ این لات «بدون حد ضرر» ثبت شد."
                        _uiMessage.value = "پله خرید در سرور ثبت شد. $stopNote"
                        refreshPortfolioInternal(current)
                        loadCatalogInternal(current, _catalogQuery.value)
                    }
                    .onFailure { _uiMessage.value = it.message ?: "ثبت خرید ناموفق بود." }
            } else {
                repository.addOfflineLot(instrument, quantity, priceRial, notes)
                _uiMessage.value = "پله خرید در حالت آفلاین (دیباگ) ذخیره شد."
                refreshPortfolioInternal(current)
            }
        }
    }

    fun deleteLot(lotId: Long) {
        viewModelScope.launch {
            val current = repository.settingsFlow.first()
            if (current.isLiveFastApiMode) {
                repository.deletePortfolioLot(current, lotId)
                    .onSuccess {
                        _uiMessage.value = "پله خرید از سرور حذف شد."
                        // Re-read the portfolio from the server so the list mirrors server state.
                        refreshPortfolioInternal(current)
                    }
                    .onFailure {
                        _uiMessage.value = "${it.message ?: "حذف ناموفق بود"} — پله‌ای حذف نشد."
                    }
            } else {
                repository.deleteOfflineLot(lotId)
                _uiMessage.value = "پله خرید از حالت آفلاین (دیباگ) حذف شد."
                refreshPortfolioInternal(current)
            }
        }
    }

    fun consumeUiMessage() {
        _uiMessage.value = null
    }

    fun toggleCurrencyUnit() {
        val next = if (settings.value.currencyUnit == CurrencyUnit.TOMAN) {
            CurrencyUnit.RIAL
        } else {
            CurrencyUnit.TOMAN
        }
        viewModelScope.launch { repository.setCurrencyUnit(next) }
    }

    fun setLiveFastApiMode(enabled: Boolean) {
        viewModelScope.launch {
            repository.setLiveFastApiMode(enabled)
            val current = repository.settingsFlow.first()
            runSearchInternal(current, _searchQuery.value)
            loadCatalogInternal(current, _catalogQuery.value)
            refreshPortfolioInternal(current)
            refreshLedgerInternal(current)
            refreshSystemHealthInternal(current)
        }
    }

    fun updateServerBaseUrl(url: String) {
        viewModelScope.launch {
            repository.setServerBaseUrl(url)
            val current = repository.settingsFlow.first()
            _instrumentCatalog.value = emptyList()
            _selectedSymbolAnalysis.value = null
            _analysisError.value = null
            runSearchInternal(current, _searchQuery.value)
            loadCatalogInternal(current, _catalogQuery.value)
            refreshPortfolioInternal(current)
            refreshLedgerInternal(current)
            refreshSystemHealthInternal(current)
        }
    }

    fun dismissOnboarding() {
        viewModelScope.launch { repository.markOnboardingSeen() }
    }

    fun refreshPortfolio() {
        viewModelScope.launch {
            val current = repository.settingsFlow.first()
            refreshPortfolioInternal(current)
        }
    }

    private suspend fun refreshPortfolioInternal(current: AppSettings) {
        _portfolioLoading.value = true
        if (current.isLiveFastApiMode) {
            repository.fetchPortfolio(current)
                .onSuccess { remote ->
                    _activeLots.value = remote.lots
                    _portfolioSummary.value = remote.summary
                }
                .onFailure { err ->
                    _activeLots.value = emptyList()
                    _portfolioSummary.value = PortfolioSummary.empty(
                        "خطا در دریافت پرتفوی از سرور: ${err.message ?: "ارتباط برقرار نشد"}"
                    )
                }
        } else if (repository.offlineAvailable()) {
            val remote = repository.loadOfflinePortfolio()
            _activeLots.value = remote.lots
            _portfolioSummary.value = remote.summary
        } else {
            _activeLots.value = emptyList()
            _portfolioSummary.value = PortfolioSummary.empty(
                "اتصال به سرور برقرار نیست. در نسخه انتشار هیچ داده جایگزینی نمایش داده نمی‌شود."
            )
        }
        _portfolioLoading.value = false
    }

    fun refreshLedger() {
        viewModelScope.launch {
            val current = repository.settingsFlow.first()
            refreshLedgerInternal(current)
        }
    }

    private suspend fun refreshLedgerInternal(current: AppSettings) {
        if (current.isLiveFastApiMode) {
            repository.fetchLedgerRemote(current)
                .onSuccess { _ledgerPerformance.value = it }
                .onFailure {
                    _ledgerPerformance.value = LedgerPerformanceSummary.empty(
                        "خطا در دریافت کارنامه از سرور: ${it.message ?: "ارتباط برقرار نشد"}"
                    )
                }
        } else {
            _ledgerPerformance.value = repository.offlineLedger()
        }
    }

    fun refreshSystemHealth(
        liveOverride: Boolean? = null,
        urlOverride: String? = null
    ) {
        viewModelScope.launch {
            val current = repository.settingsFlow.first()
            val effective = current.copy(
                isLiveFastApiMode = liveOverride ?: current.isLiveFastApiMode,
                serverBaseUrl = urlOverride ?: current.serverBaseUrl
            )
            _systemHealth.update {
                it.copy(serverUrl = effective.serverBaseUrl, isLiveMode = effective.isLiveFastApiMode)
            }
            refreshSystemHealthInternal(effective)
        }
    }

    private suspend fun refreshSystemHealthInternal(current: AppSettings) {
        _isCheckingHealth.value = true
        _systemHealth.value = repository.checkSystemHealth(current)
        _isCheckingHealth.value = false
    }
}
