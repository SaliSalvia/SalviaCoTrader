package com.example.data.offline

import com.example.data.local.PortfolioLotEntity
import com.example.data.model.HotPicksSseEvent
import com.example.data.model.InstrumentInfo
import com.example.data.model.LedgerPerformanceSummary
import com.example.data.model.ProviderHealthItem
import com.example.data.model.ProviderStatus
import com.example.data.model.SymbolAnalysisResult
import com.example.data.model.SystemHealthSnapshot
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flowOf

/**
 * RELEASE offline backend: intentionally returns NO data.
 * Release builds must never show simulated prices, fake picks, fake ledger numbers
 * or a fake portfolio. When the server is unreachable the UI shows an error message only.
 */
object OfflineBackend {
    fun isAvailable(): Boolean = false

    fun search(query: String): List<InstrumentInfo> = emptyList()

    fun allInstruments(): List<InstrumentInfo> = emptyList()

    fun findByInsCode(insCode: String): InstrumentInfo? = null

    fun analyze(
        insCode: String,
        lots: List<PortfolioLotEntity>
    ): SymbolAnalysisResult? = null

    fun streamHotPicks(): Flow<HotPicksSseEvent> = flowOf(
        HotPicksSseEvent.Error(
            "اتصال به سرور برقرار نیست. این نسخه داده جایگزین نمایش نمی‌دهد؛ دکمه «تلاش مجدد» را بزنید."
        )
    )

    fun ledgerPerformance(): LedgerPerformanceSummary = LedgerPerformanceSummary.empty(
        note = "برای مشاهده کارنامه واقعی، اتصال به سرور FastAPI برقرار نیست."
    )

    fun systemHealth(serverUrl: String, isLiveMode: Boolean): SystemHealthSnapshot =
        SystemHealthSnapshot(
            checkedAtEpoch = System.currentTimeMillis(),
            isLiveMode = true,
            serverUrl = serverUrl,
            diskFreeGb = 0.0,
            overallMessageFa = "سرور در دسترس نیست. نسخه انتشار هیچ داده جایگزینی نمایش نمی‌دهد.",
            providers = listOf(
                ProviderHealthItem(
                    id = "fastapi_gateway",
                    nameFa = "درگاه سرور FastAPI",
                    roleFa = serverUrl,
                    status = ProviderStatus.FAILED,
                    latencyMs = 0,
                    quotaInfoFa = "بررسی دامنه، SSL و فعال بودن سرویس"
                )
            ),
            dataNoteFa = "منبع: تلاش اتصال به سرور FastAPI"
        )
}
