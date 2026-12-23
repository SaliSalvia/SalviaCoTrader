package com.example.ui.screens

import androidx.compose.animation.AnimatedVisibility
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
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.RadioButtonUnchecked
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.data.model.EvidenceBundle
import com.example.data.model.HotPickCard
import com.example.data.model.HotPickHorizon
import com.example.data.model.SafetyBadge
import com.example.data.model.StageStatus
import com.example.ui.components.EvidenceButton
import com.example.ui.components.Glass3DCard
import com.example.ui.components.MetricKeyValueBox
import com.example.ui.components.OrbitalScannerCore
import com.example.ui.components.RiskRewardRangeBar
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
import com.example.viewmodel.HotPicksUiState

@Composable
fun HotPicksScreen(
    state: HotPicksUiState,
    unit: CurrencyUnit,
    onRescan: () -> Unit,
    onSelectHorizon: (HotPickHorizon) -> Unit,
    onOpenEvidence: (EvidenceBundle) -> Unit,
    onOpenFullAnalysis: (String) -> Unit,
    modifier: Modifier = Modifier
) {
    var thoughtDrawerExpanded by remember { mutableStateOf(true) }

    // Auto-expand during live scanning; auto-collapse neatly once results arrive so cards show immediately
    LaunchedEffect(state.isScanning, state.result != null, state.errorMessage != null) {
        thoughtDrawerExpanded = state.isScanning || (state.result == null && state.errorMessage == null)
    }

    LazyColumn(
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)
    ) {
        // Header + Rescan action
        item(key = "hot_picks_header") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "پیشنهادات داغ زنده (۳ افقی)",
                        style = MaterialTheme.typography.headlineSmall,
                        color = TextPrimary,
                        fontWeight = FontWeight.ExtraBold
                    )
                    Text(
                        text = "خروجی اسکن زنده سرور با کسر کارمزد ۱.۲۵٪ و بدون ادعای سود قطعی",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextMuted
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    Surface(
                        color = GoldContainer,
                        shape = RoundedCornerShape(8.dp),
                        border = BorderStroke(1.dp, GoldAccent.copy(alpha = 0.6f))
                    ) {
                        Text(
                            text = "آزمایشی — تا اتمام اعتبارسنجی آماری",
                            style = MaterialTheme.typography.labelSmall,
                            color = GoldBright,
                            fontWeight = FontWeight.ExtraBold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp)
                        )
                    }
                }
                OutlinedButton(
                    onClick = onRescan,
                    enabled = !state.isScanning,
                    modifier = Modifier
                        .height(48.dp)
                        .testTag("hot_picks_rescan_btn"),
                    shape = RoundedCornerShape(12.dp),
                    border = BorderStroke(1.dp, GoldAccent.copy(alpha = 0.65f)),
                    contentPadding = PaddingValues(horizontal = 12.dp)
                ) {
                    Icon(
                        imageVector = Icons.Rounded.Refresh,
                        contentDescription = "اسکن مجدد زنده",
                        tint = GoldAccent,
                        modifier = Modifier.size(18.dp)
                    )
                    Spacer(modifier = Modifier.width(4.dp))
                    Text("اسکن مجدد", color = GoldAccent, style = MaterialTheme.typography.labelLarge)
                }
            }
        }

        // Honest error state: message + retry only (no simulated fallback data)
        if (state.errorMessage != null && !state.isScanning) {
            item(key = "hot_picks_error_card") {
                Glass3DCard(
                    rimColor = RoseAccent,
                    modifier = Modifier.testTag("hot_picks_error_card")
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.WarningAmber,
                            contentDescription = null,
                            tint = RoseAccent,
                            modifier = Modifier.size(22.dp)
                        )
                        Text(
                            text = "اسکن زنده ناموفق بود",
                            style = MaterialTheme.typography.titleMedium,
                            color = RoseAccent,
                            fontWeight = FontWeight.ExtraBold
                        )
                    }
                    Spacer(modifier = Modifier.height(8.dp))
                    Text(
                        text = state.errorMessage,
                        style = MaterialTheme.typography.bodyMedium,
                        color = TextPrimary
                    )
                    Spacer(modifier = Modifier.height(10.dp))
                    Text(
                        text = "این برنامه در نسخه انتشار هیچ داده جایگزین یا شبیه‌سازی‌شده‌ای نمایش نمی‌دهد.",
                        style = MaterialTheme.typography.labelSmall,
                        color = TextMuted
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    Button(
                        onClick = onRescan,
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(48.dp)
                            .testTag("hot_picks_retry_btn"),
                        shape = RoundedCornerShape(12.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = GoldAccent,
                            contentColor = DeepNavyBg
                        )
                    ) {
                        Text("تلاش مجدد", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.ExtraBold)
                    }
                }
            }
        }

        // Live 3D Orbital Core + Checklist (during scan / before first scan)
        if (state.isScanning || (state.result == null && state.errorMessage == null)) {
            item(key = "orbital_scanner_block") {
                Glass3DCard(
                    rimColor = CyanAccent,
                    modifier = Modifier.testTag("live_orbital_scanner_card")
                ) {
                    Column(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalAlignment = Alignment.CenterHorizontally
                    ) {
                        OrbitalScannerCore(
                            progressPercent = state.progressPercent,
                            activeRingCount = state.activeRingCount,
                            etaSeconds = state.etaSeconds
                        )
                        Spacer(modifier = Modifier.height(10.dp))
                        Text(
                            text = state.currentStageMessageFa,
                            style = MaterialTheme.typography.titleSmall,
                            color = CyanBright,
                            fontWeight = FontWeight.Bold
                        )
                    }

                    Spacer(modifier = Modifier.height(16.dp))

                    // Live 5-Step Checklist
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        state.stages.forEach { stage ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(12.dp))
                                    .background(DeepNavyBg.copy(alpha = 0.55f))
                                    .padding(horizontal = 12.dp, vertical = 9.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(10.dp)
                            ) {
                                when (stage.status) {
                                    StageStatus.DONE -> Icon(
                                        imageVector = Icons.Rounded.CheckCircle,
                                        contentDescription = null,
                                        tint = EmeraldAccent,
                                        modifier = Modifier.size(20.dp)
                                    )
                                    StageStatus.RUNNING -> CircularProgressIndicator(
                                        modifier = Modifier.size(18.dp),
                                        strokeWidth = 2.5.dp,
                                        color = GoldAccent
                                    )
                                    StageStatus.PENDING -> Icon(
                                        imageVector = Icons.Rounded.RadioButtonUnchecked,
                                        contentDescription = null,
                                        tint = TextMuted,
                                        modifier = Modifier.size(20.dp)
                                    )
                                }
                                Text(
                                    text = stage.stageId.titleFa,
                                    style = MaterialTheme.typography.titleSmall,
                                    color = when (stage.status) {
                                        StageStatus.DONE -> EmeraldAccent
                                        StageStatus.RUNNING -> GoldBright
                                        StageStatus.PENDING -> TextMuted
                                    },
                                    fontWeight = FontWeight.Bold,
                                    modifier = Modifier.weight(1f)
                                )
                            }
                        }
                    }
                }
            }
        }

        // Expandable Live AI Thought Drawer
        if (state.aiThoughtLog.isNotBlank() || state.isScanning) {
            item(key = "ai_thought_drawer") {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(18.dp))
                        .background(CyanContainer)
                        .border(1.dp, CyanAccent.copy(alpha = 0.55f), RoundedCornerShape(18.dp))
                        .testTag("ai_thought_drawer")
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { thoughtDrawerExpanded = !thoughtDrawerExpanded }
                            .padding(horizontal = 14.dp, vertical = 12.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.AutoAwesome,
                                contentDescription = null,
                                tint = CyanBright,
                                modifier = Modifier.size(20.dp)
                            )
                            Text(
                                text = if (state.isScanning) {
                                    "گزارش تفکر زنده هوش مصنوعی"
                                } else {
                                    "مشاهده استدلال هوش مصنوعی در این اسکن"
                                },
                                style = MaterialTheme.typography.titleSmall,
                                color = CyanBright,
                                fontWeight = FontWeight.Bold
                            )
                        }
                        Icon(
                            imageVector = if (thoughtDrawerExpanded) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore,
                            contentDescription = "باز و بسته کردن گزارش تفکر هوش مصنوعی",
                            tint = CyanBright
                        )
                    }
                    AnimatedVisibility(visible = thoughtDrawerExpanded) {
                        Text(
                            text = state.aiThoughtLog.ifBlank { "در حال دریافت جریان استدلال موازی..." },
                            style = MaterialTheme.typography.bodyMedium,
                            color = TextPrimary,
                            modifier = Modifier
                                .padding(horizontal = 14.dp)
                                .padding(bottom = 14.dp)
                        )
                    }
                }
            }
        }

        // Results Section
        val result = state.result
        if (result != null) {
            // Market Regime Banner
            item(key = "market_regime_banner") {
                Glass3DCard(
                    rimColor = if (result.marketRegime.isNegative) RoseAccent else GoldAccent,
                    modifier = Modifier.testTag("market_regime_banner")
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.Shield,
                            contentDescription = null,
                            tint = if (result.marketRegime.isNegative) RoseAccent else GoldBright,
                            modifier = Modifier.size(22.dp)
                        )
                        Text(
                            text = result.marketRegime.titleFa,
                            style = MaterialTheme.typography.titleMedium,
                            color = if (result.marketRegime.isNegative) RoseAccent else GoldBright,
                            fontWeight = FontWeight.ExtraBold
                        )
                    }
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = result.marketRegime.summaryFa,
                        style = MaterialTheme.typography.bodyMedium,
                        color = TextSecondary
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = "منبع داده: ${result.dataSourceLabelFa} • زمان نتیجه: ${JalaliCalendar.formatEpochToJalaliDateTime(result.generatedAtEpoch)}",
                        style = MaterialTheme.typography.labelSmall,
                        color = CyanBright
                    )
                    Text(
                        text = "آزمایشی — تا اتمام اعتبارسنجی آماری",
                        style = MaterialTheme.typography.labelSmall,
                        color = GoldBright,
                        fontWeight = FontWeight.Bold
                    )
                }
            }

            // Phase 2: only two real horizons (SHORT 3-10 days, MEDIUM 15-45 days)
            item(key = "horizon_tabs") {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    HotPickHorizon.entries.forEach { horizon ->
                        val selected = state.selectedHorizon == horizon
                        val borderColor = if (selected) GoldAccent else GlassBorderSubtle
                        val bgColor = if (selected) GoldContainer else DeepNavyBg.copy(alpha = 0.72f)
                        Column(
                            modifier = Modifier
                                .weight(1f)
                                .clip(RoundedCornerShape(14.dp))
                                .background(bgColor)
                                .border(if (selected) 1.5.dp else 1.dp, borderColor, RoundedCornerShape(14.dp))
                                .clickable { onSelectHorizon(horizon) }
                                .padding(horizontal = 8.dp, vertical = 12.dp)
                                .testTag("horizon_tab_${horizon.name}"),
                            horizontalAlignment = Alignment.CenterHorizontally
                        ) {
                            Text(
                                text = when (horizon) {
                                    HotPickHorizon.SHORT_TERM_DAYS -> "📅 کوتاه‌مدت"
                                    HotPickHorizon.MEDIUM_TERM_45D -> "📈 میان‌مدت"
                                },
                                style = MaterialTheme.typography.labelLarge,
                                color = if (selected) GoldBright else TextPrimary,
                                fontWeight = FontWeight.ExtraBold
                            )
                            Spacer(modifier = Modifier.height(2.dp))
                            Text(
                                text = horizon.subtitleFa,
                                style = MaterialTheme.typography.labelSmall,
                                color = if (selected) TextPrimary else TextMuted
                            )
                        }
                    }
                }
            }

            val cards = when (state.selectedHorizon) {
                HotPickHorizon.SHORT_TERM_DAYS -> result.shortTermDays
                HotPickHorizon.MEDIUM_TERM_45D -> result.mediumTerm45d
            }

            if (cards.isEmpty()) {
                item(key = "empty_horizon_cards") {
                    Glass3DCard(rimColor = GoldAccent.copy(alpha = 0.6f)) {
                        Text(
                            text = if (result.marketRegime.isNegative) {
                                "رژیم بازار تدافعی است؛ پیش‌فرض سیستم صبر است."
                            } else {
                                "هیچ کاندیدایی در این افق از فیلترهای سرور عبور نکرد"
                            },
                            style = MaterialTheme.typography.titleMedium,
                            color = TextPrimary,
                            fontWeight = FontWeight.Bold
                        )
                        Spacer(modifier = Modifier.height(6.dp))
                        Text(
                            text = if (result.marketRegime.isNegative) {
                                result.marketRegime.summaryFa
                            } else {
                                "لیست به‌زور پر نمی‌شود؛ پیش‌فرض سیستم «صبر» است. این خروجی خالی یک نتیجه معتبر است."
                            },
                            style = MaterialTheme.typography.bodyMedium,
                            color = TextSecondary
                        )
                    }
                }
            }

            items(cards, key = { "${state.selectedHorizon.name}_${it.insCode}_${it.rank}" }) { pick ->
                HotPickRankedCard(
                    pick = pick,
                    unit = unit,
                    onOpenEvidence = { onOpenEvidence(pick.evidence) },
                    onOpenFullAnalysis = { onOpenFullAnalysis(pick.insCode) }
                )
            }
        }

        item { Spacer(modifier = Modifier.height(14.dp)) }
    }
}

@Composable
private fun HotPickRankedCard(
    pick: HotPickCard,
    unit: CurrencyUnit,
    onOpenEvidence: () -> Unit,
    onOpenFullAnalysis: () -> Unit
) {
    val isStrong = pick.safetyBadge == SafetyBadge.STRONG_CONVERGENCE
    val isTopPick = pick.rank == 1 && isStrong
    val accent = when {
        isTopPick -> GoldBright
        isStrong -> EmeraldAccent
        else -> GoldAccent
    }
    val badgeColor = if (isStrong) EmeraldAccent else GoldBright

    Glass3DCard(
        rimColor = accent,
        modifier = Modifier.testTag("hot_pick_card_${pick.ticker}_${pick.rank}")
    ) {
        // Top Row: Rank + Symbol + Confluence Score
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
                        .size(40.dp)
                        .clip(CircleShape)
                        .background(accent.copy(alpha = 0.2f))
                        .border(1.5.dp, accent, CircleShape),
                    contentAlignment = Alignment.Center
                ) {
                    if (isTopPick) {
                        Icon(
                            imageVector = Icons.Rounded.Star,
                            contentDescription = "رتبه یک",
                            tint = GoldBright,
                            modifier = Modifier.size(22.dp)
                        )
                    } else {
                        Text(
                            text = "#${PersianNormalizer.toPersianDigits(pick.rank.toString())}",
                            style = MaterialTheme.typography.titleMedium,
                            color = accent,
                            fontWeight = FontWeight.ExtraBold
                        )
                    }
                }
                Column {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        Text(
                            text = pick.ticker,
                            style = MaterialTheme.typography.titleLarge,
                            color = TextPrimary,
                            fontWeight = FontWeight.ExtraBold
                        )
                        if (isTopPick) {
                            Text(
                                text = "برترین رتبه",
                                style = MaterialTheme.typography.labelSmall,
                                color = GoldBright,
                                fontWeight = FontWeight.Bold
                            )
                        }
                    }
                    Text(
                        text = pick.companyName,
                        style = MaterialTheme.typography.bodySmall,
                        color = TextMuted
                    )
                }
            }

            Column(horizontalAlignment = Alignment.End) {
                Text(
                    text = "هم‌گرایی شواهد: ${PersianNormalizer.toPersianDigits(pick.confluenceScore.toString())}٪",
                    style = MaterialTheme.typography.titleSmall,
                    color = badgeColor,
                    fontWeight = FontWeight.ExtraBold
                )
                Text(
                    text = CurrencyFormatter.formatPrice(pick.currentPriceRial, unit),
                    style = MaterialTheme.typography.bodySmall,
                    color = TextSecondary
                )
            }
        }

        Spacer(modifier = Modifier.height(4.dp))
        Text(
            text = "آزمایشی — تا اتمام اعتبارسنجی آماری • آخرین روز معاملاتی: ${JalaliCalendar.formatJalaliInt(pick.dataDateInt)}" +
                if (pick.dataDateInt != null && !JalaliCalendar.isSameAsToday(pick.dataDateInt)) " • بازار بسته است" else "",
            style = MaterialTheme.typography.labelSmall,
            color = GoldBright,
            fontWeight = FontWeight.Bold
        )

        Spacer(modifier = Modifier.height(10.dp))

        // Safety Badge (Green Strong OR Amber Caution Best Available if < 75)
        Surface(
            color = badgeColor.copy(alpha = 0.16f),
            shape = RoundedCornerShape(10.dp),
            border = BorderStroke(1.dp, badgeColor.copy(alpha = 0.55f))
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                if (!isStrong) {
                    Icon(
                        imageVector = Icons.Rounded.WarningAmber,
                        contentDescription = null,
                        tint = GoldBright,
                        modifier = Modifier.size(16.dp)
                    )
                }
                Text(
                    text = "${pick.safetyBadge.labelFa} • ${pick.actionLabelFa}",
                    style = MaterialTheme.typography.labelMedium,
                    color = badgeColor,
                    fontWeight = FontWeight.Bold
                )
            }
        }

        Spacer(modifier = Modifier.height(10.dp))

        Text(
            text = pick.shortReasonFa,
            style = MaterialTheme.typography.bodyMedium,
            color = TextPrimary
        )

        val signalReasons = pick.signal?.reasons.orEmpty()
        if (signalReasons.isNotEmpty()) {
            Spacer(modifier = Modifier.height(6.dp))
            Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                signalReasons.forEach { reason ->
                    Text(
                        text = "• $reason",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextSecondary
                    )
                }
            }
        }

        val rr = pick.signal?.rrAfterFees ?: pick.riskRewardRatio
        if (rr > 0.0) {
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = "نسبت ریوارد به ریسک پس از کارمزد: ${PersianNormalizer.toPersianDigits("%.2f".format(java.util.Locale.US, rr))}",
                style = MaterialTheme.typography.labelMedium,
                color = CyanBright,
                fontWeight = FontWeight.Bold
            )
        }

        Spacer(modifier = Modifier.height(12.dp))

        // Visual Risk-to-Reward Range Bar (Target <-> Current <-> Stop Loss)
        RiskRewardRangeBar(
            stopLossRial = pick.stopLossRial,
            currentPriceRial = pick.currentPriceRial,
            targetRial = pick.targetRial,
            unit = unit
        )

        Spacer(modifier = Modifier.height(8.dp))

        // Entry Zone + Net Expected Profit (after 1.25% fee)
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            MetricKeyValueBox(
                label = "محدوده خرید امن",
                value = "${CurrencyFormatter.formatPrice(pick.entryLowRial, unit, false)} تا ${CurrencyFormatter.formatPrice(pick.entryHighRial, unit, false)}",
                valueColor = CyanBright,
                modifier = Modifier.weight(1.2f)
            )
            MetricKeyValueBox(
                label = "سود خالص (بعد کارمزد ۱.۲۵٪)",
                value = CurrencyFormatter.formatPercent(pick.netExpectedProfitPct),
                valueColor = EmeraldAccent,
                modifier = Modifier.weight(1f)
            )
        }

        Spacer(modifier = Modifier.height(12.dp))

        // Two mandatory prominent buttons: [🔍 شواهد] & [تحلیل کامل]
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            EvidenceButton(
                onClick = onOpenEvidence,
                modifier = Modifier.weight(1f),
                tag = "hot_pick_evidence_${pick.ticker}"
            )
            Button(
                onClick = onOpenFullAnalysis,
                modifier = Modifier
                    .weight(1.2f)
                    .height(48.dp)
                    .testTag("hot_pick_analysis_${pick.ticker}"),
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = GoldAccent,
                    contentColor = DeepNavyBg
                )
            ) {
                Text(
                    text = "تحلیل کامل سهم",
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = FontWeight.ExtraBold
                )
            }
        }
    }
}
