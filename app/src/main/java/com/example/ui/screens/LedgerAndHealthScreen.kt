package com.example.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CloudDone
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Save
import androidx.compose.material.icons.rounded.Storage
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.BuildConfig
import com.example.data.local.AppSettings
import com.example.data.model.LedgerPerformanceSummary
import com.example.data.model.ProviderStatus
import com.example.data.model.SystemHealthSnapshot
import com.example.ui.components.Glass3DCard
import com.example.ui.components.MetricKeyValueBox
import com.example.ui.components.StatusPillBadge
import com.example.ui.components.pnlColor
import com.example.ui.theme.CyanAccent
import com.example.ui.theme.CyanBright
import com.example.ui.theme.CyanContainer
import com.example.ui.theme.DeepNavyBg
import com.example.ui.theme.EmeraldAccent
import com.example.ui.theme.GlassBorderSubtle
import com.example.ui.theme.GoldAccent
import com.example.ui.theme.GoldBright
import com.example.ui.theme.GoldContainer
import com.example.ui.theme.RoseAccent
import com.example.ui.theme.TextMuted
import com.example.ui.theme.TextPrimary
import com.example.ui.theme.TextSecondary
import com.example.util.CurrencyFormatter
import com.example.util.CurrencyUnit
import com.example.util.JalaliCalendar
import com.example.util.PersianNormalizer

@Composable
fun LedgerAndHealthScreen(
    ledger: LedgerPerformanceSummary,
    health: SystemHealthSnapshot,
    settings: AppSettings,
    isCheckingHealth: Boolean,
    onToggleCurrencyUnit: () -> Unit,
    onToggleLiveFastApi: (Boolean) -> Unit,
    onSaveServerUrl: (String) -> Unit,
    onRefreshHealth: () -> Unit,
    modifier: Modifier = Modifier
) {
    var selectedSection by remember { mutableIntStateOf(0) } // 0 = Ledger, 1 = Health & Settings
    var urlInput by remember(settings.serverBaseUrl) { mutableStateOf(settings.serverBaseUrl) }
    var urlError by remember { mutableStateOf<String?>(null) }

    LazyColumn(
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)
    ) {
        // Two-Segment Switcher
        item(key = "section_switcher") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                SectionTabChip(
                    title = "کارنامه واقعی لجر",
                    selected = selectedSection == 0,
                    onClick = { selectedSection = 0 },
                    modifier = Modifier
                        .weight(1f)
                        .testTag("tab_ledger_section")
                )
                SectionTabChip(
                    title = "سلامت API و سرور",
                    selected = selectedSection == 1,
                    onClick = { selectedSection = 1 },
                    modifier = Modifier
                        .weight(1f)
                        .testTag("tab_health_section")
                )
            }
        }

        if (selectedSection == 0) {
            // Ledger Overview Card (5/20/60-day vs TEDPIX)
            item(key = "ledger_summary_card") {
                Glass3DCard(
                    rimColor = EmeraldAccent,
                    modifier = Modifier.testTag("ledger_summary_card")
                ) {
                    val hasEval = ledger.evaluatedCount > 0
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            text = "سنجش اعتبار واقعی پیشنهادات",
                            style = MaterialTheme.typography.titleLarge,
                            color = TextPrimary,
                            fontWeight = FontWeight.ExtraBold
                        )
                        StatusPillBadge(
                            text = if (hasEval) {
                                "نرخ موفقیت: ${CurrencyFormatter.formatPercent(ledger.winRatePct, false)}"
                            } else {
                                "نرخ موفقیت: —"
                            },
                            accentColor = if (hasEval) EmeraldAccent else TextMuted
                        )
                    }
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = "مقایسه عملکرد پیشنهادات ثبت‌شده سیستم در بازه‌های ۵، ۲۰ و ۶۰ روزه در برابر بازدهی شاخص کل (TEDPIX).",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextSecondary
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    StatusPillBadge(
                        text = if (ledger.experimentalLabel) {
                            "آزمایشی — تا اتمام اعتبارسنجی آماری"
                        } else {
                            "اعتبارسنجی آماری تأییدشده — طبق تأیید مالک"
                        },
                        accentColor = if (ledger.experimentalLabel) GoldAccent else EmeraldAccent
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = "منبع داده: سرور FastAPI (رکوردهای واقعی recommendation_ledger) • توصیه‌های خرید: ${PersianNormalizer.toPersianDigits(ledger.totalRecommendations.toString())} • ارزیابی‌شده: ${PersianNormalizer.toPersianDigits(ledger.evaluatedCount.toString())} • کل رکوردها: ${PersianNormalizer.toPersianDigits(ledger.allRecordsCount.toString())}",
                        style = MaterialTheme.typography.labelSmall,
                        color = CyanBright
                    )
                    if (ledger.dataNoteFa != null) {
                        Spacer(modifier = Modifier.height(4.dp))
                        Text(
                            text = ledger.dataNoteFa,
                            style = MaterialTheme.typography.labelSmall,
                            color = if (ledger.dataNoteFa.contains("خطا")) RoseAccent else GoldBright,
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                    Spacer(modifier = Modifier.height(12.dp))
                    Text(
                        text = "میانگین بازده (پس از ارزیابی روزهای معاملاتی)",
                        style = MaterialTheme.typography.labelSmall,
                        color = TextMuted
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        MetricKeyValueBox(
                            label = "میانگین ۵ روزه",
                            value = if (hasEval) CurrencyFormatter.formatPercent(ledger.avg5dReturnPct) else "—",
                            valueColor = pnlColor(ledger.avg5dReturnPct),
                            modifier = Modifier.weight(1f)
                        )
                        MetricKeyValueBox(
                            label = "میانگین ۲۰ روزه",
                            value = if (hasEval) CurrencyFormatter.formatPercent(ledger.avg20dReturnPct) else "—",
                            valueColor = pnlColor(ledger.avg20dReturnPct),
                            modifier = Modifier.weight(1f)
                        )
                        MetricKeyValueBox(
                            label = "میانگین ۶۰ روزه",
                            value = if (hasEval) CurrencyFormatter.formatPercent(ledger.avg60dReturnPct) else "—",
                            valueColor = pnlColor(ledger.avg60dReturnPct),
                            modifier = Modifier.weight(1f)
                        )
                    }
                    Spacer(modifier = Modifier.height(8.dp))
                    Text(
                        text = "میانه بازده (مقاوم به داده پرت)",
                        style = MaterialTheme.typography.labelSmall,
                        color = TextMuted
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        MetricKeyValueBox(
                            label = "میانه ۵ روزه",
                            value = CurrencyFormatter.formatPercentOrDash(ledger.median5dReturnPct),
                            valueColor = pnlColor(ledger.median5dReturnPct ?: 0.0),
                            modifier = Modifier.weight(1f)
                        )
                        MetricKeyValueBox(
                            label = "میانه ۲۰ روزه",
                            value = CurrencyFormatter.formatPercentOrDash(ledger.median20dReturnPct),
                            valueColor = pnlColor(ledger.median20dReturnPct ?: 0.0),
                            modifier = Modifier.weight(1f)
                        )
                        MetricKeyValueBox(
                            label = "میانه ۶۰ روزه",
                            value = CurrencyFormatter.formatPercentOrDash(ledger.median60dReturnPct),
                            valueColor = pnlColor(ledger.median60dReturnPct ?: 0.0),
                            modifier = Modifier.weight(1f)
                        )
                    }
                    Spacer(modifier = Modifier.height(8.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        MetricKeyValueBox(
                            label = "شاخص کل (۲۰ روزه)",
                            value = if (hasEval) CurrencyFormatter.formatPercent(ledger.tedpix20dBenchmarkPct) else "—",
                            valueColor = CyanBright,
                            modifier = Modifier.weight(1f)
                        )
                        MetricKeyValueBox(
                            label = "آلفای سیستم نسبت به شاخص",
                            value = if (hasEval) CurrencyFormatter.formatPercent(ledger.alphaVsIndexPct) else "—",
                            valueColor = pnlColor(ledger.alphaVsIndexPct),
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
            }

            if (ledger.byAction.isNotEmpty()) {
                item(key = "ledger_by_action_card") {
                    Glass3DCard(rimColor = CyanBright.copy(alpha = 0.5f)) {
                        Text(
                            text = "تفکیک کارنامه بر اساس نوع توصیه",
                            style = MaterialTheme.typography.titleMedium,
                            color = TextPrimary,
                            fontWeight = FontWeight.Bold
                        )
                        Spacer(modifier = Modifier.height(4.dp))
                        Text(
                            text = "نرخ موفقیت و میانگین بازده بالا فقط از پیشنهادهای خرید (BUY_CANDIDATE) ساخته می‌شود؛ صبر و «داده کافی نیست» جداگانه گزارش می‌شوند.",
                            style = MaterialTheme.typography.labelSmall,
                            color = TextMuted
                        )
                        Spacer(modifier = Modifier.height(8.dp))
                        ledger.byAction.forEach { item ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = 4.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(
                                        text = item.labelFa,
                                        style = MaterialTheme.typography.labelMedium,
                                        color = TextPrimary,
                                        fontWeight = FontWeight.SemiBold
                                    )
                                    Text(
                                        text = "کل ${PersianNormalizer.toPersianDigits(item.total.toString())} • ارزیابی‌شده ${PersianNormalizer.toPersianDigits(item.evaluated.toString())} • لمس هدف ${CurrencyFormatter.formatPercent(item.targetHitPct, false)} • لمس حد ضرر ${CurrencyFormatter.formatPercent(item.stopHitPct, false)}",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = TextMuted
                                    )
                                }
                                Column(horizontalAlignment = Alignment.End) {
                                    Text(
                                        text = if (item.evaluated > 0) {
                                            "برد ${CurrencyFormatter.formatPercent(item.winRatePct, false)}"
                                        } else {
                                            "برد —"
                                        },
                                        style = MaterialTheme.typography.labelMedium,
                                        color = if (item.evaluated > 0) EmeraldAccent else TextMuted,
                                        fontWeight = FontWeight.Bold
                                    )
                                    Text(
                                        text = "میانگین ۲۰ روزه ${CurrencyFormatter.formatPercent(item.avg20dReturnPct)}",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = pnlColor(item.avg20dReturnPct)
                                    )
                                }
                            }
                        }
                    }
                }
            }

            if (ledger.records.isEmpty()) {
                item(key = "ledger_empty_card") {
                    Glass3DCard(rimColor = GoldAccent.copy(alpha = 0.5f)) {
                        Text(
                            text = "هنوز داده‌ای ثبت نشده",
                            style = MaterialTheme.typography.titleMedium,
                            color = TextPrimary,
                            fontWeight = FontWeight.Bold
                        )
                        Spacer(modifier = Modifier.height(6.dp))
                        Text(
                            text = ledger.dataNoteFa ?: "کارنامه فقط از توصیه‌های واقعی ثبت‌شده در سرور ساخته می‌شود؛ هیچ رکورد ساختگی نمایش داده نمی‌شود.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = if (ledger.dataNoteFa?.contains("خطا") == true) RoseAccent else TextSecondary
                        )
                    }
                }
            }

            items(ledger.records, key = { it.id }) { rec ->
                Glass3DCard(rimColor = pnlColor(rec.eval20dPct ?: 0.0).copy(alpha = 0.45f)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column {
                            Text(
                                text = "${rec.ticker} • ${rec.actionLabelFa}",
                                style = MaterialTheme.typography.titleMedium,
                                color = TextPrimary,
                                fontWeight = FontWeight.Bold
                            )
                            Text(
                                text = "${rec.sourceLabelFa}${rec.horizonLabelFa?.let { " • افق $it" } ?: ""} • ثبت در ${rec.dateJalali}" +
                                    (rec.engineVersion?.let { " • موتور $it" } ?: ""),
                                style = MaterialTheme.typography.labelSmall,
                                color = TextMuted
                            )
                        }
                        StatusPillBadge(
                            text = "امتیاز ${PersianNormalizer.toPersianDigits(rec.confluenceScore.toString())}",
                            accentColor = if (rec.confluenceScore >= 75) EmeraldAccent else GoldAccent
                        )
                    }
                    Spacer(modifier = Modifier.height(10.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        MetricKeyValueBox(
                            label = "۵ روزه",
                            value = CurrencyFormatter.formatPercentOrDash(rec.eval5dPct),
                            valueColor = pnlColor(rec.eval5dPct ?: 0.0),
                            modifier = Modifier.weight(1f)
                        )
                        MetricKeyValueBox(
                            label = "۲۰ روزه",
                            value = CurrencyFormatter.formatPercentOrDash(rec.eval20dPct),
                            valueColor = pnlColor(rec.eval20dPct ?: 0.0),
                            modifier = Modifier.weight(1f)
                        )
                        MetricKeyValueBox(
                            label = "۶۰ روزه",
                            value = CurrencyFormatter.formatPercentOrDash(rec.eval60dPct),
                            valueColor = pnlColor(rec.eval60dPct ?: 0.0),
                            modifier = Modifier.weight(1f)
                        )
                    }
                    if (rec.targetHit == true || rec.stopHit == true) {
                        Spacer(modifier = Modifier.height(8.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (rec.targetHit == true) {
                                StatusPillBadge(
                                    text = "هدف لمس شد",
                                    accentColor = EmeraldAccent
                                )
                            }
                            if (rec.stopHit == true) {
                                StatusPillBadge(
                                    text = "حد ضرر لمس شد",
                                    accentColor = RoseAccent
                                )
                            }
                        }
                    }
                    if (!rec.evaluated) {
                        Spacer(modifier = Modifier.height(6.dp))
                        Text(
                            text = "این توصیه هنوز ارزیابی نشده است (دوره ۵/۲۰/۶۰ روز معاملاتی کامل نشده).",
                            style = MaterialTheme.typography.labelSmall,
                            color = TextMuted
                        )
                    }
                }
            }
        } else {
            // Settings & Backend Mode Card
            item(key = "connection_settings_card") {
                Glass3DCard(
                    rimColor = if (settings.isLiveFastApiMode) EmeraldAccent else GoldAccent,
                    modifier = Modifier.testTag("connection_settings_card")
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            modifier = Modifier.weight(1f)
                        ) {
                            Icon(
                                imageVector = if (settings.isLiveFastApiMode) Icons.Rounded.CloudDone else Icons.Rounded.CloudOff,
                                contentDescription = null,
                                tint = if (settings.isLiveFastApiMode) EmeraldAccent else GoldBright,
                                modifier = Modifier.size(24.dp)
                            )
                            Column {
                                Text(
                                    text = "حالت اتصال بک‌اند",
                                    style = MaterialTheme.typography.titleMedium,
                                    color = TextPrimary,
                                    fontWeight = FontWeight.ExtraBold
                                )
                                Text(
                                    text = when {
                                        settings.isLiveFastApiMode -> "اتصال زنده به سرور FastAPI"
                                        BuildConfig.DEBUG -> "حالت آفلاین آزمایشی (فقط دیباگ)"
                                        else -> "اتصال زنده به سرور FastAPI (ثابت در نسخه انتشار)"
                                    },
                                    style = MaterialTheme.typography.labelSmall,
                                    color = if (settings.isLiveFastApiMode) EmeraldAccent else GoldBright
                                )
                            }
                        }
                        if (BuildConfig.DEBUG) {
                            Switch(
                                checked = settings.isLiveFastApiMode,
                                onCheckedChange = onToggleLiveFastApi,
                                modifier = Modifier.testTag("live_fastapi_toggle"),
                                colors = SwitchDefaults.colors(
                                    checkedThumbColor = DeepNavyBg,
                                    checkedTrackColor = EmeraldAccent
                                )
                            )
                        } else {
                            Text(
                                text = "Live",
                                style = MaterialTheme.typography.labelLarge,
                                color = EmeraldAccent,
                                fontWeight = FontWeight.Bold
                            )
                        }
                    }

                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = "توکن دسترسی (API_TOKEN) هنگام ساخت برنامه از GitHub Secrets داخل آن قرار می‌گیرد و فقط به آدرس سرور https ثبت‌شده در همین بخش، به‌صورت هدر Authorization ارسال می‌شود.",
                        style = MaterialTheme.typography.labelSmall,
                        color = TextMuted
                    )

                    Spacer(modifier = Modifier.height(12.dp))

                    OutlinedTextField(
                        value = urlInput,
                        onValueChange = {
                            urlInput = it
                            urlError = null
                        },
                        isError = urlError != null,
                        supportingText = urlError?.let { msg -> { Text(msg, color = RoseAccent) } },
                        label = { Text("آدرس سرور FastAPI (دامنه .ir روی رانفلر)") },
                        placeholder = { Text("https://api.yourdomain.ir") },
                        singleLine = true,
                        modifier = Modifier
                            .fillMaxWidth()
                            .testTag("server_url_input"),
                        shape = RoundedCornerShape(12.dp),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = CyanAccent,
                            unfocusedBorderColor = GlassBorderSubtle,
                            focusedContainerColor = DeepNavyBg,
                            unfocusedContainerColor = DeepNavyBg,
                            focusedTextColor = TextPrimary,
                            unfocusedTextColor = TextPrimary
                        )
                    )

                    Spacer(modifier = Modifier.height(10.dp))

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        Button(
                            onClick = {
                                val cleaned = urlInput.trim()
                                val normalized = if (cleaned.startsWith("http://") || cleaned.startsWith("https://")) {
                                    cleaned
                                } else {
                                    "https://$cleaned"
                                }
                                if (cleaned.isEmpty() || !cleaned.contains('.') || (!BuildConfig.DEBUG && !normalized.startsWith("https://"))) {
                                    urlError = "برای امنیت توکن، آدرس سرور باید با https:// شروع شود (مثلاً https://api.yourdomain.ir)."
                                } else {
                                    val finalUrl = normalized.trimEnd('/')
                                    urlInput = finalUrl
                                    urlError = null
                                    onSaveServerUrl(finalUrl)
                                }
                            },
                            modifier = Modifier
                                .weight(1f)
                                .height(48.dp)
                                .testTag("save_server_url_btn"),
                            shape = RoundedCornerShape(12.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = CyanAccent,
                                contentColor = DeepNavyBg
                            )
                        ) {
                            Icon(Icons.Rounded.Save, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(modifier = Modifier.width(6.dp))
                            Text("ذخیره و تست", fontWeight = FontWeight.Bold)
                        }

                        OutlinedButton(
                            onClick = onToggleCurrencyUnit,
                            modifier = Modifier
                                .weight(1f)
                                .height(48.dp)
                                .testTag("settings_unit_toggle_btn"),
                            shape = RoundedCornerShape(12.dp),
                            border = BorderStroke(1.dp, GoldAccent.copy(alpha = 0.6f))
                        ) {
                            Text(
                                text = "واحد: ${if (settings.currencyUnit == CurrencyUnit.TOMAN) "تومان" else "ریال"}",
                                color = GoldBright,
                                fontWeight = FontWeight.Bold
                            )
                        }
                    }
                }
            }

            // System Health Diagnostics Header
            item(key = "health_overview_card") {
                Glass3DCard(rimColor = CyanAccent) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = "سلامت سرویس‌های داده و هوش مصنوعی",
                                style = MaterialTheme.typography.titleMedium,
                                color = TextPrimary,
                                fontWeight = FontWeight.ExtraBold
                            )
                            Text(
                                text = health.overallMessageFa,
                                style = MaterialTheme.typography.bodySmall,
                                color = TextSecondary
                            )
                        }
                        OutlinedButton(
                            onClick = onRefreshHealth,
                            enabled = !isCheckingHealth,
                            modifier = Modifier
                                .height(48.dp)
                                .testTag("test_health_btn"),
                            shape = RoundedCornerShape(12.dp),
                            border = BorderStroke(1.dp, CyanAccent.copy(alpha = 0.6f))
                        ) {
                            if (isCheckingHealth) {
                                CircularProgressIndicator(
                                    modifier = Modifier.size(18.dp),
                                    strokeWidth = 2.dp,
                                    color = CyanAccent
                                )
                            } else {
                                Icon(
                                    imageVector = Icons.Rounded.Refresh,
                                    contentDescription = "تست سلامت سرویس‌ها",
                                    tint = CyanAccent,
                                    modifier = Modifier.size(18.dp)
                                )
                                Spacer(modifier = Modifier.width(4.dp))
                                Text("تست سلامت", color = CyanAccent, fontWeight = FontWeight.Bold)
                            }
                        }
                    }

                    Spacer(modifier = Modifier.height(10.dp))

                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = "منبع داده: سرور FastAPI" +
                            (if (health.backendVersion.isNotBlank()) " • نسخه بک‌اند ${PersianNormalizer.toPersianDigits(health.backendVersion)}" else "") +
                            " • آخرین بررسی: ${JalaliCalendar.formatEpochToJalaliDateTime(health.checkedAtEpoch)}",
                        style = MaterialTheme.typography.labelSmall,
                        color = CyanBright
                    )
                    if (!health.detailVisible) {
                        Spacer(modifier = Modifier.height(4.dp))
                        Text(
                            text = "جزئیات سلامت پنهان است؛ توکن API برنامه باید با توکن سرور هم‌خوان باشد.",
                            style = MaterialTheme.typography.labelSmall,
                            color = GoldBright,
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                    if (!health.stopLossMessageFa.isNullOrBlank()) {
                        Spacer(modifier = Modifier.height(6.dp))
                        Text(
                            text = "وضعیت حد ضرر لات‌ها: ${health.stopLossMessageFa}",
                            style = MaterialTheme.typography.labelMedium,
                            color = if (health.stopLossUncoveredCount > 0) GoldBright else EmeraldAccent,
                            fontWeight = FontWeight.SemiBold
                        )
                    }

                    Spacer(modifier = Modifier.height(10.dp))

                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.Storage,
                            contentDescription = null,
                            tint = EmeraldAccent,
                            modifier = Modifier.size(18.dp)
                        )
                        Text(
                            text = if (health.diskFreeGb > 0.0) {
                                "فضای آزاد دیسک کانتینر (SQLite WAL): ${PersianNormalizer.toPersianDigits(String.format("%.2f", health.diskFreeGb))} گیگابایت"
                            } else {
                                "فضای آزاد دیسک کانتینر: نامشخص"
                            },
                            style = MaterialTheme.typography.labelMedium,
                            color = EmeraldAccent
                        )
                    }
                    if (health.detailVisible && (health.dbSizeMb > 0.0 || health.marketHistoryRows > 0 || health.localBackupCount > 0)) {
                        Spacer(modifier = Modifier.height(4.dp))
                        Text(
                            text = "دیتابیس: ${PersianNormalizer.toPersianDigits(String.format("%.2f", health.dbSizeMb))} مگابایت • تاریخچه: ${PersianNormalizer.toPersianDigits(health.symbolsWithHistory.toString())} نماد / ${PersianNormalizer.toPersianDigits(health.marketHistoryRows.toString())} ردیف • پشتیبان محلی: ${PersianNormalizer.toPersianDigits(health.localBackupCount.toString())} فایل (${PersianNormalizer.toPersianDigits(String.format("%.2f", health.backupsSizeMb))} مگابایت)",
                            style = MaterialTheme.typography.labelSmall,
                            color = TextSecondary
                        )
                    }
                }
            }

            items(health.providers, key = { it.id }) { provider ->
                val statusColor = when (provider.status) {
                    ProviderStatus.CONNECTED -> EmeraldAccent
                    ProviderStatus.DELAYED -> GoldAccent
                    ProviderStatus.RATE_LIMITED -> GoldAccent
                    ProviderStatus.FAILED -> RoseAccent
                }
                Glass3DCard(rimColor = statusColor.copy(alpha = 0.5f)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                            modifier = Modifier.weight(1f)
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(12.dp)
                                    .clip(CircleShape)
                                    .background(statusColor)
                            )
                            Column {
                                Text(
                                    text = provider.nameFa,
                                    style = MaterialTheme.typography.titleSmall,
                                    color = TextPrimary,
                                    fontWeight = FontWeight.Bold
                                )
                                Text(
                                    text = provider.roleFa,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = TextMuted
                                )
                            }
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            Text(
                                text = provider.status.labelFa,
                                style = MaterialTheme.typography.labelMedium,
                                color = statusColor,
                                fontWeight = FontWeight.Bold
                            )
                            Text(
                                text = if (provider.latencyMs > 0) {
                                    "${PersianNormalizer.toPersianDigits(provider.latencyMs.toString())} ms"
                                } else {
                                    "در انتظار تست"
                                },
                                style = MaterialTheme.typography.labelSmall,
                                color = TextSecondary
                            )
                        }
                    }
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = provider.quotaInfoFa,
                        style = MaterialTheme.typography.labelSmall,
                        color = CyanBright
                    )
                }
            }
        }

        item { Spacer(modifier = Modifier.height(12.dp)) }
    }
}

@Composable
private fun SectionTabChip(
    title: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Box(
        modifier = modifier
            .height(48.dp)
            .clip(RoundedCornerShape(14.dp))
            .background(if (selected) CyanContainer else DeepNavyBg.copy(alpha = 0.7f))
            .border(
                width = if (selected) 1.5.dp else 1.dp,
                color = if (selected) CyanAccent else GlassBorderSubtle,
                shape = RoundedCornerShape(14.dp)
            )
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center
    ) {
        Text(
            text = title,
            style = MaterialTheme.typography.titleSmall,
            color = if (selected) CyanBright else TextSecondary,
            fontWeight = FontWeight.ExtraBold
        )
    }
}
