package com.salisalvia.bourseintel.viewmodel

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.salisalvia.bourseintel.data.local.AppPreferencesRepository
import com.salisalvia.bourseintel.data.local.AppSettings
import com.salisalvia.bourseintel.data.local.BourseDatabase
import com.salisalvia.bourseintel.data.local.PortfolioLotEntity
import com.salisalvia.bourseintel.data.model.EvidenceBundle
import com.salisalvia.bourseintel.data.model.HotPickHorizon
import com.salisalvia.bourseintel.data.model.HotPicksResult
import com.salisalvia.bourseintel.data.model.HotPicksSseEvent
import com.salisalvia.bourseintel.data.model.InstrumentInfo
import com.salisalvia.bourseintel.data.model.LedgerPerformanceSummary
import com.salisalvia.bourseintel.data.model.PortfolioSummary
import com.salisalvia.bourseintel.data.model.ScanStageId
import com.salisalvia.bourseintel.data.model.ScanStageState
import com.salisalvia.bourseintel.data.model.StageStatus
import com.salisalvia.bourseintel.data.model.SymbolAnalysisResult
import com.salisalvia.bourseintel.data.model.SystemHealthSnapshot
import com.salisalvia.bourseintel.data.repository.BourseRepository
import com.salisalvia.bourseintel.util.CurrencyUnit
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.mapLatest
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
    val currentStageMessageFa: String = "آماده شروع اسکن موازی ۸۰۰ نماد بازار...",
    val stages: List<ScanStageState> = defaultStages(),
    val aiThoughtLog: String = "",
    val selectedHorizon: HotPickHorizon = HotPickHorizon.INTRADAY_HOURS,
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

/** UI state for live/offline single-symbol analysis. In live mode [analysis] stays null on error. */
data class SymbolAnalysisUiState(
    val analysis: SymbolAnalysisResult? = null,
    val isLoading: Boolean = false,
    val errorMessageFa: String? = null
)

@OptIn(ExperimentalCoroutinesApi::class)
class BourseViewModel(application: Application) : AndroidViewModel(application) {
    private val database = BourseDatabase.getInstance(application)
    private val prefsRepo = AppPreferencesRepository(application)
    private val repository = BourseRepository(database.portfolioLotDao(), prefsRepo)

    val settings: StateFlow<AppSettings> = repository.settingsFlow.stateIn(
        scope = viewModelScope,
        started = SharingStarted.Eagerly,
        initialValue = AppSettings()
    )

    val activeLots: StateFlow<List<PortfolioLotEntity>> = repository.activeLotsFlow.stateIn(
        scope = viewModelScope,
        started = SharingStarted.Eagerly,
        initialValue = emptyList()
    )

    // Only instruments that came from the live server (search/analysis). Never simulator symbols.
    private val liveInstruments = MutableStateFlow<Map<String, InstrumentInfo>>(emptyMap())

    val portfolioSummary: StateFlow<PortfolioSummary> = combine(
        activeLots,
        repository.settingsFlow
    ) { lots, current ->
        repository.getPortfolioSummary(lots, current)
    }.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5_000),
        initialValue = PortfolioSummary(0, 0, 0, 0.0, 0, emptyList())
    )

    private val _selectedTab = MutableStateFlow(MainTab.HOME)
    val selectedTab: StateFlow<MainTab> = _selectedTab.asStateFlow()

    private val _activeEvidence = MutableStateFlow<EvidenceBundle?>(null)
    val activeEvidence: StateFlow<EvidenceBundle?> = _activeEvidence.asStateFlow()

    private val _searchQuery = MutableStateFlow("")
    val searchQuery: StateFlow<String> = _searchQuery.asStateFlow()

    private val _selectedSymbolInsCode = MutableStateFlow("46348559193224090")
    val selectedSymbolInsCode: StateFlow<String> = _selectedSymbolInsCode.asStateFlow()

    private val _pendingPortfolioInsCode = MutableStateFlow<String?>(null)
    val pendingPortfolioInsCode: StateFlow<String?> = _pendingPortfolioInsCode.asStateFlow()

    val searchResults: StateFlow<List<InstrumentInfo>> = combine(
        _searchQuery,
        repository.settingsFlow
    ) { query, current ->
        query to current
    }.mapLatest { (query, current) ->
        val results = repository.searchInstruments(query, current)
        if (current.isLiveFastApiMode) {
            liveInstruments.update { existing -> existing + results.associateBy { it.insCode } }
        }
        results
    }.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5_000),
        initialValue = emptyList()
    )

    val selectedSymbolAnalysis: StateFlow<SymbolAnalysisUiState> = combine(
        _selectedSymbolInsCode,
        activeLots,
        repository.settingsFlow
    ) { insCode, lots, current ->
        Triple(insCode, lots, current)
    }.mapLatest { (insCode, lots, current) ->
        if (!current.isLiveFastApiMode) {
            SymbolAnalysisUiState(analysis = repository.analyzeSymbolLocal(insCode, lots))
        } else {
            repository.analyzeSymbol(insCode, lots, current).fold(
                onSuccess = { result ->
                    liveInstruments.update { it + (result.instrument.insCode to result.instrument) }
                    SymbolAnalysisUiState(analysis = result)
                },
                onFailure = { error ->
                    SymbolAnalysisUiState(
                        errorMessageFa = error.localizedMessage
                            ?: "دریافت تحلیل زنده از سرور FastAPI ناموفق بود."
                    )
                }
            )
        }
    }.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5_000),
        initialValue = SymbolAnalysisUiState(isLoading = true)
    )

    private val _hotPicksState = MutableStateFlow(HotPicksUiState())
    val hotPicksState: StateFlow<HotPicksUiState> = _hotPicksState.asStateFlow()

    private val _ledgerPerformance = MutableStateFlow(
        LedgerPerformanceSummary(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, emptyList())
    )
    val ledgerPerformance: StateFlow<LedgerPerformanceSummary> = _ledgerPerformance.asStateFlow()

    private val _systemHealth = MutableStateFlow(
        SystemHealthSnapshot(
            checkedAtEpoch = System.currentTimeMillis(),
            isLiveMode = false,
            serverUrl = "",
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
            // React to settings changes (unit, live mode, server URL): refresh health and ledger.
            repository.settingsFlow.collect { current ->
                _systemHealth.value = repository.checkSystemHealth(current)
                _ledgerPerformance.value = repository.getLedgerPerformance(current)
            }
        }
    }

    fun selectTab(tab: MainTab) {
        _selectedTab.value = tab
        if (tab == MainTab.HOT_PICKS &&
            !_hotPicksState.value.isScanning &&
            !_hotPicksState.value.hasCompletedOnce
        ) {
            startLiveHotPicksScan(force = false)
        }
    }

    fun openHotPicksAndScan(force: Boolean = true) {
        _selectedTab.value = MainTab.HOT_PICKS
        startLiveHotPicksScan(force = force)
    }

    fun openSymbolAnalysis(insCode: String) {
        _selectedSymbolInsCode.value = insCode
        _selectedTab.value = MainTab.SEARCH
    }

    fun prepareAddToPortfolio(insCode: String) {
        _pendingPortfolioInsCode.value = insCode
        _selectedTab.value = MainTab.PORTFOLIO
    }

    fun consumePendingPortfolioInsCode() {
        _pendingPortfolioInsCode.value = null
    }

    fun openEvidence(bundle: EvidenceBundle) {
        _activeEvidence.value = bundle
    }

    fun dismissEvidence() {
        _activeEvidence.value = null
    }

    fun updateSearchQuery(query: String) {
        _searchQuery.value = query
    }

    fun selectHorizon(horizon: HotPickHorizon) {
        _hotPicksState.update { it.copy(selectedHorizon = horizon) }
    }

    fun startLiveHotPicksScan(force: Boolean = true) {
        scanJob?.cancel()
        _hotPicksState.value = HotPicksUiState(
            isScanning = true,
            hasCompletedOnce = _hotPicksState.value.hasCompletedOnce,
            progressPercent = 4,
            etaSeconds = 10,
            activeRingCount = 1,
            currentStageMessageFa = if (settings.value.isLiveFastApiMode) {
                "اتصال به قیف زنده سرور FastAPI..."
            } else {
                "اتصال به قیف زنده غربالگری ۸۰۰ نماد بازار..."
            },
            stages = HotPicksUiState.defaultStages(),
            aiThoughtLog = "",
            selectedHorizon = _hotPicksState.value.selectedHorizon,
            result = if (force) null else _hotPicksState.value.result
        )

        scanJob = viewModelScope.launch {
            repository.streamHotPicks(settings.value, force = force).collect { event ->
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
                                currentStageMessageFa = "۱۲ پیشنهاد اولویت‌بندی‌شده در ۳ افق آماده شد.",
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
                                errorMessage = event.messageFa
                            )
                        }
                    }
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
        val instrument = portfolioInstruments().firstOrNull { it.insCode == insCode } ?: return
        val priceRial = if (settings.value.currencyUnit == CurrencyUnit.TOMAN) {
            priceInputInSelectedUnit * 10L
        } else {
            priceInputInSelectedUnit
        }
        viewModelScope.launch {
            repository.addPortfolioLot(instrument, quantity, priceRial, notes)
        }
    }

    fun deleteLot(lotId: Long) {
        viewModelScope.launch {
            repository.deleteLot(lotId)
        }
    }

    fun allInstruments(): List<InstrumentInfo> = repository.allInstruments()

    /**
     * In offline mode: built-in catalog plus the currently analyzed symbol.
     * In live mode: ONLY real server instruments (live search/analysis results) are offered.
     */
    fun portfolioInstruments(): List<InstrumentInfo> {
        if (settings.value.isLiveFastApiMode) {
            val live = liveInstruments.value.values.toList()
            val analyzed = selectedSymbolAnalysis.value.analysis?.instrument
            return if (analyzed != null && live.none { it.insCode == analyzed.insCode }) {
                listOf(analyzed) + live
            } else {
                live
            }
        }
        val base = repository.allInstruments()
        val analyzed = selectedSymbolAnalysis.value.analysis?.instrument
        return if (analyzed != null && base.none { it.insCode == analyzed.insCode }) {
            listOf(analyzed) + base
        } else {
            base
        }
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
        }
    }

    fun updateServerBaseUrl(url: String) {
        viewModelScope.launch {
            repository.setServerBaseUrl(url)
        }
    }

    fun dismissOnboarding() {
        viewModelScope.launch { repository.markOnboardingSeen() }
    }

    fun refreshSystemHealth() {
        viewModelScope.launch {
            _isCheckingHealth.value = true
            _systemHealth.value = repository.checkSystemHealth(settings.value)
            _ledgerPerformance.value = repository.getLedgerPerformance(settings.value)
            _isCheckingHealth.value = false
        }
    }
}
