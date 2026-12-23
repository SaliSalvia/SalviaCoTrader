package com.example.data.local

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import com.example.BuildConfig
import com.example.util.CurrencyUnit
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

private val Context.bourseDataStore: DataStore<Preferences> by preferencesDataStore(
    name = "bourse_intelligence_prefs"
)

data class AppSettings(
    val currencyUnit: CurrencyUnit = CurrencyUnit.TOMAN,
    val isLiveFastApiMode: Boolean = true,
    val serverBaseUrl: String = BuildConfig.API_BASE_URL,
    val onboardingSeen: Boolean = false
)

class AppPreferencesRepository(private val context: Context) {
    private object Keys {
        val CURRENCY_UNIT = stringPreferencesKey("currency_unit")
        val LIVE_FASTAPI_MODE = booleanPreferencesKey("live_fastapi_mode")
        val SERVER_BASE_URL = stringPreferencesKey("server_base_url")
        val ONBOARDING_SEEN = booleanPreferencesKey("onboarding_seen")
    }

    val settingsFlow: Flow<AppSettings> = context.bourseDataStore.data.map { prefs ->
        val unitStr = prefs[Keys.CURRENCY_UNIT] ?: CurrencyUnit.TOMAN.name
        val unit = runCatching { CurrencyUnit.valueOf(unitStr) }.getOrDefault(CurrencyUnit.TOMAN)
        AppSettings(
            currencyUnit = unit,
            // Release default is live API mode. Offline simulator exists only in debug builds.
            isLiveFastApiMode = prefs[Keys.LIVE_FASTAPI_MODE] ?: true,
            serverBaseUrl = prefs[Keys.SERVER_BASE_URL] ?: BuildConfig.API_BASE_URL,
            onboardingSeen = prefs[Keys.ONBOARDING_SEEN] ?: false
        )
    }

    suspend fun setCurrencyUnit(unit: CurrencyUnit) {
        context.bourseDataStore.edit { it[Keys.CURRENCY_UNIT] = unit.name }
    }

    suspend fun setLiveFastApiMode(enabled: Boolean) {
        context.bourseDataStore.edit { it[Keys.LIVE_FASTAPI_MODE] = enabled }
    }

    suspend fun setServerBaseUrl(url: String) {
        context.bourseDataStore.edit { it[Keys.SERVER_BASE_URL] = url.trim().trimEnd('/') }
    }

    suspend fun markOnboardingSeen() {
        context.bourseDataStore.edit { it[Keys.ONBOARDING_SEEN] = true }
    }
}
