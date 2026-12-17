package com.example.viewmodel

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.data.local.AppPreferencesRepository
import com.example.data.local.AppSettings
import com.example.data.local.BourseDatabase
import com.example.data.local.PortfolioLotEntity
import com.example.data.model.EvidenceBundle
import com.example.data.model.HotPickHorizon
import com.example.data.model.HotPicksResult
import com.example.data.model.HotPicksSseEvent
import com.example.data.model.InstrumentInfo
import com.example.data.model.LedgerPerformanceSummary
import com.example.data.model.PortfolioSummary
import com.example.data.model.ScanStageId
import com.example.data.model.ScanStageState
import com.example.data.model.StageStatus
import com.example.data.model.SymbolAnalysisResult
import com.example.data.model.SystemHealthSnapshot
import com.example.data.repository.BourseRepository
import com.example.util.CurrencyUnit
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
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

class BourseViewModel(application: Application) : AndroidViewModel(application) {
    private val database = BourseDatabase.getInstance(application)
    private val prefsRepo = AppPreferencesRepository(application)
    private val repository = BourseRepository(database.portfolioLotDao(), prefsRepo)

    val settings: StateFlow<AppSettings> = repository.settingsFlow.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5_000),
        initialValue = AppSettings()
    )

    val activeLots: StateFlow<List<PortfolioLotEntity>> = repository.activeLotsFlow.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5_000),
        initialValue = emptyList()
    )

    val portfolioSummary: StateFlow<PortfolioSummary> = repository.portfolioSummaryFlow.stateIn(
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

    val searchResults: StateFlow<List<InstrumentInfo>> = _searchQuery
        .combine(activeLots) { query, _ -> repository.searchInstruments(query) }
        .stateIn(
            scope = viewModelScope,
            started = SharingStarted.WhileSubscribed(5_000),
            initialValue = repository.allInstruments()
        )

    val selectedSymbolAnalysis: StateFlow<SymbolAnalysisResult> = combine(
        _selectedSymbolInsCode,
        activeLots
    ) { insCode, lots ->
        repository.analyzeSymbol(insCode, lots)
    }.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5_000),
        initialValue = repository.analyzeSymbol("46348559193224090", emptyList())
    )

    private val _hotPicksState = MutableStateFlow(HotPicksUiState())
    val hotPicksState: StateFlow<HotPicksUiState> = _hotPicksState.asStateFlow()

    private val _ledgerPerformance = MutableStateFlow(repository.getLedgerPerformance())
    val ledgerPerformance: StateFlow<LedgerPerformanceSummary> = _ledgerPerformance.asStateFlow()

    private val _systemHealth = MutableStateFlow(
        SystemHealthSnapshot(
            checkedAtEpoch = System.currentTimeMillis(),
            isLiveMode = false,
            serverUrl = "https://api.hooshyar-sarmayeh.ir",
            diskFreeGb = 1.82,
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
            repository.ensureSeedPortfolioIfEmpty()
            refreshSystemHealth()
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
            currentStageMessageFa = "اتصال به قیف زنده غربالگری ۸۰۰ نماد بازار...",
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
                                result = event.result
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
        val instrument = repository.allInstruments().firstOrNull { it.insCode == insCode } ?: return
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
            refreshSystemHealth(liveOverride = enabled)
        }
    }

    fun updateServerBaseUrl(url: String) {
        viewModelScope.launch {
            repository.setServerBaseUrl(url)
            refreshSystemHealth(urlOverride = url)
        }
    }

    fun dismissOnboarding() {
        viewModelScope.launch { repository.markOnboardingSeen() }
    }

    fun refreshSystemHealth(
        liveOverride: Boolean? = null,
        urlOverride: String? = null
    ) {
        viewModelScope.launch {
            _isCheckingHealth.value = true
            val current = settings.value
            val effective = current.copy(
                isLiveFastApiMode = liveOverride ?: current.isLiveFastApiMode,
                serverBaseUrl = urlOverride ?: current.serverBaseUrl
            )
            _systemHealth.value = repository.checkSystemHealth(effective)
            _isCheckingHealth.value = false
        }
    }
}
