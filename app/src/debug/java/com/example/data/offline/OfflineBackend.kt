package com.example.data.offline

import com.example.data.local.PortfolioLotEntity
import com.example.data.model.HotPicksSseEvent
import com.example.data.model.InstrumentInfo
import com.example.data.model.LedgerPerformanceSummary
import com.example.data.model.SymbolAnalysisResult
import com.example.data.model.SystemHealthSnapshot
import com.example.data.simulator.TseMarketSimulator
import kotlinx.coroutines.flow.Flow

/**
 * DEBUG-only offline data source. This object exists only in the debug source set;
 * release builds compile against the release implementation that returns no data.
 */
object OfflineBackend {
    fun isAvailable(): Boolean = true

    fun search(query: String): List<InstrumentInfo> = TseMarketSimulator.search(query)

    fun allInstruments(): List<InstrumentInfo> = TseMarketSimulator.instruments

    fun findByInsCode(insCode: String): InstrumentInfo? = TseMarketSimulator.findByInsCode(insCode)

    fun analyze(
        insCode: String,
        lots: List<PortfolioLotEntity>
    ): SymbolAnalysisResult? {
        val instrument = TseMarketSimulator.findByInsCode(insCode) ?: return null
        return TseMarketSimulator.analyzeSymbol(instrument, lots.filter { it.insCode == insCode })
    }

    fun streamHotPicks(): Flow<HotPicksSseEvent> = TseMarketSimulator.streamLiveHotPicks()

    // No fabricated ledger numbers anywhere: the ledger is always read from the real server.
    fun ledgerPerformance(): LedgerPerformanceSummary = LedgerPerformanceSummary.empty(
        note = "کارنامه واقعی فقط از سرور FastAPI خوانده می‌شود؛ در حالت آفلاین (دیباگ) داده‌ای برای نمایش نیست."
    )

    fun systemHealth(serverUrl: String, isLiveMode: Boolean): SystemHealthSnapshot =
        TseMarketSimulator.getSimulatedSystemHealth(serverUrl, isLiveMode = isLiveMode)
}
