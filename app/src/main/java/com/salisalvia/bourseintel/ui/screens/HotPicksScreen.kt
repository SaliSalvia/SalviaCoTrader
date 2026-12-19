package com.salisalvia.bourseintel.ui.screens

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
import com.salisalvia.bourseintel.data.model.EvidenceBundle
import com.salisalvia.bourseintel.data.model.HotPickCard
import com.salisalvia.bourseintel.data.model.HotPickHorizon
import com.salisalvia.bourseintel.data.model.SafetyBadge
import com.salisalvia.bourseintel.data.model.StageStatus
import com.salisalvia.bourseintel.ui.components.EvidenceButton
import com.salisalvia.bourseintel.ui.components.Glass3DCard
import com.salisalvia.bourseintel.ui.components.MetricKeyValueBox
import com.salisalvia.bourseintel.ui.components.OrbitalScannerCore
import com.salisalvia.bourseintel.ui.components.RiskRewardRangeBar
import com.salisalvia.bourseintel.ui.theme.CyanAccent
import com.salisalvia.bourseintel.ui.theme.CyanBright
import com.salisalvia.bourseintel.ui.theme.CyanContainer
import com.salisalvia.bourseintel.ui.theme.DeepNavyBg
import com.salisalvia.bourseintel.ui.theme.EmeraldAccent
import com.salisalvia.bourseintel.ui.theme.GlassBorderSubtle
import com.salisalvia.bourseintel.ui.theme.GoldAccent
import com.salisalvia.bourseintel.ui.theme.GoldBright
import com.salisalvia.bourseintel.ui.theme.GoldContainer
import com.salisalvia.bourseintel.ui.theme.RoseAccent
import com.salisalvia.bourseintel.ui.theme.TextMuted
import com.salisalvia.bourseintel.ui.theme.TextPrimary
import com.salisalvia.bourseintel.ui.theme.TextSecondary
import com.salisalvia.bourseintel.util.CurrencyFormatter
import com.salisalvia.bourseintel.util.CurrencyUnit
import com.salisalvia.bourseintel.util.PersianNormalizer
import com.salisalvia.bourseintel.viewmodel.HotPicksUiState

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
    LaunchedEffect(state.isScanning, state.result != null) {
        thoughtDrawerExpanded = state.isScanning || state.result == null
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
                        text = "۱۲ سهم اولویت‌بندی‌شده با کسر کارمزد ۱.۲۵٪ و بدون ادعای سود قطعی",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextMuted
                    )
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

        // Live 3D Orbital Core + Checklist (during scan)
        if ((state.isScanning || state.result == null) && state.errorMessage == null) {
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

        // Live connection error (live mode never falls back to simulator data)
        if (state.errorMessage != null) {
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
                            text = "دریافت پیشنهادهای زنده ناموفق بود",
                            style = MaterialTheme.typography.titleMedium,
                            color = RoseAccent,
                            fontWeight = FontWeight.ExtraBold
                        )
                    }
                    Spacer(modifier = Modifier.height(8.dp))
                    Text(
                        text = state.errorMessage ?: "",
                        style = MaterialTheme.typography.bodyMedium,
                        color = TextPrimary
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = "در حالت زنده فقط داده واقعی سرور نمایش داده می‌شود؛ داده‌ای از شبیه‌ساز آفلاین جایگزین نمی‌شود. برای شبیه‌ساز آفلاین، اتصال زنده را در تب «کارنامه و سلامت» خاموش کنید.",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextSecondary
                    )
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
                }
            }

            // 3 Big Horizon Tabs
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
                                    HotPickHorizon.INTRADAY_HOURS -> "⚡ چند ساعته"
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
                HotPickHorizon.INTRADAY_HOURS -> result.intradayHours
                HotPickHorizon.SHORT_TERM_DAYS -> result.shortTermDays
                HotPickHorizon.MEDIUM_TERM_45D -> result.mediumTerm45d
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
