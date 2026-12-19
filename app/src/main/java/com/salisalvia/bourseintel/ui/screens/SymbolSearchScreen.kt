package com.salisalvia.bourseintel.ui.screens

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AddCircleOutline
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.ShoppingCart
import androidx.compose.material.icons.rounded.Wallet
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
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
import com.salisalvia.bourseintel.data.model.BuyerActionCode
import com.salisalvia.bourseintel.data.model.EvidenceBundle
import com.salisalvia.bourseintel.data.model.HolderActionCode
import com.salisalvia.bourseintel.data.model.InstrumentInfo
import com.salisalvia.bourseintel.data.model.RiskLevel
import com.salisalvia.bourseintel.data.model.SymbolAnalysisResult
import com.salisalvia.bourseintel.ui.components.CircularMetricGauge
import com.salisalvia.bourseintel.ui.components.EvidenceButton
import com.salisalvia.bourseintel.ui.components.Glass3DCard
import com.salisalvia.bourseintel.ui.components.InteractiveCandlestickChart
import com.salisalvia.bourseintel.ui.components.MetricKeyValueBox
import com.salisalvia.bourseintel.ui.components.RiskRewardRangeBar
import com.salisalvia.bourseintel.ui.components.StatusPillBadge
import com.salisalvia.bourseintel.ui.components.pnlColor
import com.salisalvia.bourseintel.ui.theme.CyanAccent
import com.salisalvia.bourseintel.ui.theme.CyanBright
import com.salisalvia.bourseintel.ui.theme.DeepNavyBg
import com.salisalvia.bourseintel.ui.theme.DividerSubtle
import com.salisalvia.bourseintel.ui.theme.ElevatedSlate
import com.salisalvia.bourseintel.ui.theme.EmeraldAccent
import com.salisalvia.bourseintel.ui.theme.GlassBorderSubtle
import com.salisalvia.bourseintel.ui.theme.GlassCardBg
import com.salisalvia.bourseintel.ui.theme.GoldAccent
import com.salisalvia.bourseintel.ui.theme.GoldBright
import com.salisalvia.bourseintel.ui.theme.GoldContainer
import com.salisalvia.bourseintel.ui.theme.RoseAccent
import com.salisalvia.bourseintel.ui.theme.RoseContainer
import com.salisalvia.bourseintel.ui.theme.TextMuted
import com.salisalvia.bourseintel.ui.theme.TextPrimary
import com.salisalvia.bourseintel.ui.theme.TextSecondary
import com.salisalvia.bourseintel.util.CurrencyFormatter
import com.salisalvia.bourseintel.util.CurrencyUnit
import com.salisalvia.bourseintel.util.PersianNormalizer

@Composable
fun SymbolSearchScreen(
    searchQuery: String,
    searchResults: List<InstrumentInfo>,
    analysis: SymbolAnalysisResult?,
    analysisErrorFa: String? = null,
    analysisLoading: Boolean = false,
    isLiveMode: Boolean = false,
    unit: CurrencyUnit,
    onQueryChange: (String) -> Unit,
    onSelectSymbol: (String) -> Unit,
    onAddToPortfolio: () -> Unit,
    onOpenEvidence: (EvidenceBundle) -> Unit,
    modifier: Modifier = Modifier
) {
    var advancedViewEnabled by remember { mutableStateOf(true) }

    LazyColumn(
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)
    ) {
        // 1. Fast Persian Search Bar (Normalizes Arabic/Persian ی/ک)
        item(key = "search_bar") {
            OutlinedTextField(
                value = searchQuery,
                onValueChange = onQueryChange,
                modifier = Modifier
                    .fillMaxWidth()
                    .testTag("symbol_search_input"),
                placeholder = {
                    Text(
                        "جستجوی نماد یا شرکت (فولاد، فملی، شپنا، اهرم، خساپا...)",
                        style = MaterialTheme.typography.bodyMedium,
                        color = TextMuted
                    )
                },
                leadingIcon = {
                    Icon(
                        imageVector = Icons.Rounded.Search,
                        contentDescription = null,
                        tint = CyanAccent
                    )
                },
                trailingIcon = {
                    if (searchQuery.isNotEmpty()) {
                        IconButton(onClick = { onQueryChange("") }) {
                            Icon(
                                imageVector = Icons.Rounded.Close,
                                contentDescription = "پاک کردن جستجو",
                                tint = TextMuted
                            )
                        }
                    }
                },
                singleLine = true,
                shape = RoundedCornerShape(16.dp),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedContainerColor = ElevatedSlate,
                    unfocusedContainerColor = ElevatedSlate,
                    focusedBorderColor = CyanAccent,
                    unfocusedBorderColor = GlassBorderSubtle,
                    focusedTextColor = TextPrimary,
                    unfocusedTextColor = TextPrimary
                )
            )
        }

        // Quick Symbol Picker Chips with Live Daily % Badge
        item(key = "symbol_chips") {
            LazyRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                items(searchResults, key = { it.insCode }) { item ->
                    val isSelected = item.insCode == analysis?.instrument?.insCode
                    Surface(
                        modifier = Modifier
                            .clip(RoundedCornerShape(14.dp))
                            .clickable { onSelectSymbol(item.insCode) }
                            .testTag("symbol_chip_${item.ticker}"),
                        color = if (isSelected) GoldContainer else GlassCardBg,
                        shape = RoundedCornerShape(14.dp),
                        border = BorderStroke(
                            width = if (isSelected) 1.5.dp else 1.dp,
                            color = if (isSelected) GoldAccent else GlassBorderSubtle
                        )
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp)
                        ) {
                            Text(
                                text = item.ticker,
                                style = MaterialTheme.typography.titleSmall,
                                color = if (isSelected) GoldBright else TextPrimary,
                                fontWeight = FontWeight.ExtraBold
                            )
                            Text(
                                text = CurrencyFormatter.formatPercent(item.dailyChangePct),
                                style = MaterialTheme.typography.labelSmall,
                                color = pnlColor(item.dailyChangePct),
                                fontWeight = FontWeight.Bold
                            )
                        }
                    }
                }
            }
            if (searchResults.isEmpty()) {
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = if (isLiveMode) {
                        "نمادی از سرور زنده دریافت نشد؛ عبارت دیگری را جستجو کنید یا اتصال سرور را در تب «کارنامه و سلامت» بررسی کنید."
                    } else {
                        "نمادی با این عبارت پیدا نشد."
                    },
                    style = MaterialTheme.typography.labelSmall,
                    color = if (isLiveMode) GoldBright else TextMuted
                )
            }
        }

        if (analysis == null) {
            item(key = "analysis_placeholder_card") {
                Glass3DCard(
                    rimColor = if (analysisLoading) CyanAccent else RoseAccent,
                    modifier = Modifier.testTag("analysis_placeholder_card")
                ) {
                    if (analysisLoading) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            CircularProgressIndicator(
                                modifier = Modifier.size(20.dp),
                                strokeWidth = 2.5.dp,
                                color = CyanAccent
                            )
                            Text(
                                text = if (isLiveMode) {
                                    "در حال دریافت تحلیل زنده از سرور FastAPI..."
                                } else {
                                    "در حال آماده‌سازی تحلیل..."
                                },
                                style = MaterialTheme.typography.titleSmall,
                                color = CyanBright,
                                fontWeight = FontWeight.Bold
                            )
                        }
                    } else {
                        Text(
                            text = "تحلیل زنده در دسترس نیست",
                            style = MaterialTheme.typography.titleMedium,
                            color = RoseAccent,
                            fontWeight = FontWeight.ExtraBold
                        )
                        Spacer(modifier = Modifier.height(6.dp))
                        Text(
                            text = analysisErrorFa ?: "دریافت تحلیل از سرور FastAPI ناموفق بود.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = TextPrimary
                        )
                        Spacer(modifier = Modifier.height(6.dp))
                        Text(
                            text = "در حالت زنده فقط داده واقعی سرور نمایش داده می‌شود. برای استفاده از شبیه‌ساز آفلاین، کلید «اتصال زنده به سرور FastAPI» را در تب «کارنامه و سلامت» خاموش کنید.",
                            style = MaterialTheme.typography.bodySmall,
                            color = TextSecondary
                        )
                    }
                }
            }
        } else {
            val inst = analysis.instrument
        // 2. Symbol Title + 3 Separate Circular Confidence Gauges (metrics_3d)
        item(key = "metrics_3d_card") {
            Glass3DCard(rimColor = CyanAccent) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Text(
                                text = inst.ticker,
                                style = MaterialTheme.typography.headlineMedium,
                                color = TextPrimary,
                                fontWeight = FontWeight.ExtraBold
                            )
                            StatusPillBadge(
                                text = inst.marketType.labelFa,
                                accentColor = CyanAccent
                            )
                        }
                        Text(
                            text = "${inst.companyName} • ${inst.sectorName}",
                            style = MaterialTheme.typography.bodySmall,
                            color = TextMuted
                        )
                    }
                    Column(horizontalAlignment = Alignment.End) {
                        Text(
                            text = CurrencyFormatter.formatPrice(inst.currentPriceRial, unit),
                            style = MaterialTheme.typography.titleLarge,
                            color = TextPrimary,
                            fontWeight = FontWeight.ExtraBold
                        )
                        Text(
                            text = CurrencyFormatter.formatPercent(inst.dailyChangePct),
                            style = MaterialTheme.typography.labelLarge,
                            color = pnlColor(inst.dailyChangePct),
                            fontWeight = FontWeight.Bold
                        )
                    }
                }

                Spacer(modifier = Modifier.height(14.dp))

                // 3 Circular Arc Gauges: Data Quality | Confluence Score | Risk Level
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    CircularMetricGauge(
                        label = "کیفیت داده",
                        valueText = "${PersianNormalizer.toPersianDigits(analysis.metrics3D.dataQualityPct.toString())}٪",
                        progress = analysis.metrics3D.dataQualityPct / 100f,
                        color = CyanAccent,
                        modifier = Modifier.weight(1f)
                    )
                    CircularMetricGauge(
                        label = "هم‌گرایی شواهد",
                        valueText = "${PersianNormalizer.toPersianDigits(analysis.metrics3D.confluenceScore.toString())}٪",
                        progress = analysis.metrics3D.confluenceScore / 100f,
                        color = if (analysis.metrics3D.confluenceScore >= 75) EmeraldAccent else GoldAccent,
                        modifier = Modifier.weight(1f)
                    )
                    val riskColor = when (analysis.metrics3D.riskLevel) {
                        RiskLevel.LOW -> EmeraldAccent
                        RiskLevel.MEDIUM -> GoldAccent
                        RiskLevel.HIGH -> RoseAccent
                    }
                    val riskProgress = when (analysis.metrics3D.riskLevel) {
                        RiskLevel.LOW -> 0.30f
                        RiskLevel.MEDIUM -> 0.62f
                        RiskLevel.HIGH -> 0.92f
                    }
                    CircularMetricGauge(
                        label = "سطح ریسک",
                        valueText = analysis.metrics3D.riskLevel.labelFa,
                        progress = riskProgress,
                        color = riskColor,
                        modifier = Modifier.weight(1f)
                    )
                }

                Spacer(modifier = Modifier.height(10.dp))

                OutlinedButton(
                    onClick = onAddToPortfolio,
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(48.dp)
                        .testTag("symbol_add_to_portfolio_btn"),
                    shape = RoundedCornerShape(12.dp),
                    border = BorderStroke(1.dp, GoldAccent.copy(alpha = 0.55f))
                ) {
                    Icon(
                        imageVector = Icons.Rounded.AddCircleOutline,
                        contentDescription = null,
                        tint = GoldBright,
                        modifier = Modifier.size(18.dp)
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text(
                        text = "ثبت یا ویرایش این سهم در سبد من",
                        style = MaterialTheme.typography.labelLarge,
                        color = GoldBright,
                        fontWeight = FontWeight.Bold
                    )
                }
            }
        }

        // 3. Dual-Role Card A: Buyer Role ("اگر قصد خرید داری")
        item(key = "buyer_role_card") {
            val buyer = analysis.buyerCard
            val buyerColor = when (buyer.actionCode) {
                BuyerActionCode.BUY_NOW, BuyerActionCode.SCALE_IN -> EmeraldAccent
                BuyerActionCode.BUY_PULLBACK, BuyerActionCode.WAIT -> GoldAccent
                BuyerActionCode.AVOID -> RoseAccent
            }
            Glass3DCard(
                rimColor = buyerColor,
                modifier = Modifier.testTag("buyer_role_card")
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.ShoppingCart,
                            contentDescription = null,
                            tint = buyerColor,
                            modifier = Modifier.size(22.dp)
                        )
                        Text(
                            text = "اگر قصد خرید داری",
                            style = MaterialTheme.typography.titleLarge,
                            color = TextPrimary,
                            fontWeight = FontWeight.ExtraBold
                        )
                    }
                    StatusPillBadge(text = buyer.actionCode.labelFa, accentColor = buyerColor)
                }

                Spacer(modifier = Modifier.height(10.dp))

                Text(
                    text = buyer.rationaleFa,
                    style = MaterialTheme.typography.bodyMedium,
                    color = TextSecondary
                )

                if (buyer.guardrailNoteFa != null) {
                    Spacer(modifier = Modifier.height(10.dp))
                    Surface(
                        color = RoseContainer,
                        shape = RoundedCornerShape(12.dp),
                        border = BorderStroke(1.dp, RoseAccent.copy(alpha = 0.6f))
                    ) {
                        Row(
                            modifier = Modifier.padding(10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.WarningAmber,
                                contentDescription = null,
                                tint = RoseAccent,
                                modifier = Modifier.size(20.dp)
                            )
                            Text(
                                text = buyer.guardrailNoteFa,
                                style = MaterialTheme.typography.labelLarge,
                                color = RoseAccent
                            )
                        }
                    }
                }

                Spacer(modifier = Modifier.height(12.dp))

                RiskRewardRangeBar(
                    stopLossRial = buyer.stopLossRial,
                    currentPriceRial = inst.currentPriceRial,
                    targetRial = buyer.targetRial,
                    unit = unit
                )

                Spacer(modifier = Modifier.height(8.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    MetricKeyValueBox(
                        label = "محدوده خرید",
                        value = "${CurrencyFormatter.formatPrice(buyer.entryLowRial, unit, false)} تا ${CurrencyFormatter.formatPrice(buyer.entryHighRial, unit, false)}",
                        valueColor = CyanBright,
                        modifier = Modifier.weight(1.1f)
                    )
                    MetricKeyValueBox(
                        label = "پله ۱ / پله ۲",
                        value = "${PersianNormalizer.toPersianDigits(buyer.step1Pct.toString())}٪ / ${PersianNormalizer.toPersianDigits(buyer.step2Pct.toString())}٪",
                        valueColor = TextPrimary,
                        modifier = Modifier.weight(0.9f)
                    )
                }
                Spacer(modifier = Modifier.height(8.dp))
                MetricKeyValueBox(
                    label = "هدف سود خالص (بعد کارمزد ۱.۲۵٪)",
                    value = "${CurrencyFormatter.formatPrice(buyer.targetRial, unit)}  (${CurrencyFormatter.formatPercent(buyer.netExpectedProfitPct)})",
                    valueColor = EmeraldAccent,
                    modifier = Modifier.fillMaxWidth()
                )

                Spacer(modifier = Modifier.height(12.dp))
                EvidenceButton(
                    onClick = { onOpenEvidence(buyer.evidence) },
                    modifier = Modifier.fillMaxWidth(),
                    tag = "buyer_card_evidence_btn"
                )
            }
        }

        // 4. Dual-Role Card B: Holder/Seller Role ("اگر الان این سهم رو داری")
        item(key = "holder_role_card") {
            val holder = analysis.holderCard
            val holderColor = when (holder.actionCode) {
                HolderActionCode.HOLD_MEDIUM, HolderActionCode.HOLD_SHORT, HolderActionCode.SCALE_IN_SAFE -> EmeraldAccent
                HolderActionCode.PARTIAL_SELL -> GoldAccent
                HolderActionCode.EXIT_FAST -> RoseAccent
            }

            Glass3DCard(
                rimColor = if (holder.averagingDownLocked) RoseAccent else holderColor,
                modifier = Modifier.testTag("holder_role_card")
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.Wallet,
                            contentDescription = null,
                            tint = holderColor,
                            modifier = Modifier.size(22.dp)
                        )
                        Text(
                            text = "اگر الان این سهم رو داری",
                            style = MaterialTheme.typography.titleLarge,
                            color = TextPrimary,
                            fontWeight = FontWeight.ExtraBold
                        )
                    }
                    StatusPillBadge(text = holder.actionCode.labelFa, accentColor = holderColor)
                }

                Spacer(modifier = Modifier.height(10.dp))

                Text(
                    text = holder.rationaleFa,
                    style = MaterialTheme.typography.bodyMedium,
                    color = TextSecondary
                )

                // Hard Guardrail #3: Anti-averaging-down lock banner
                if (holder.averagingDownLocked && holder.averagingDownWarningFa != null) {
                    Spacer(modifier = Modifier.height(10.dp))
                    Surface(
                        color = RoseContainer,
                        shape = RoundedCornerShape(14.dp),
                        border = BorderStroke(1.5.dp, RoseAccent),
                        modifier = Modifier.testTag("anti_averaging_down_lock")
                    ) {
                        Row(
                            modifier = Modifier.padding(12.dp),
                            verticalAlignment = Alignment.Top,
                            horizontalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.Lock,
                                contentDescription = null,
                                tint = RoseAccent,
                                modifier = Modifier.size(22.dp)
                            )
                            Text(
                                text = holder.averagingDownWarningFa,
                                style = MaterialTheme.typography.bodyMedium,
                                color = TextPrimary,
                                fontWeight = FontWeight.Bold
                            )
                        }
                    }
                }

                Spacer(modifier = Modifier.height(12.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    MetricKeyValueBox(
                        label = "نقطه سربه‌سر (×۱.۰۱۲۵)",
                        value = CurrencyFormatter.formatPrice(holder.breakEvenPriceRial, unit),
                        valueColor = GoldBright,
                        modifier = Modifier.weight(1f)
                    )
                    MetricKeyValueBox(
                        label = "حد ضرر متحرک",
                        value = CurrencyFormatter.formatPrice(holder.trailingStopRial, unit),
                        valueColor = RoseAccent,
                        modifier = Modifier.weight(1f)
                    )
                }

                if (holder.isOwned) {
                    Spacer(modifier = Modifier.height(8.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        MetricKeyValueBox(
                            label = "تعداد در سبد شما",
                            value = "${CurrencyFormatter.formatInteger(holder.quantity)} سهم",
                            modifier = Modifier.weight(1f)
                        )
                        MetricKeyValueBox(
                            label = "سود / زیان خالص شما",
                            value = "${CurrencyFormatter.formatCompactMoney(holder.netPnlRial, unit)} (${CurrencyFormatter.formatPercent(holder.netPnlPct)})",
                            valueColor = pnlColor(holder.netPnlPct),
                            modifier = Modifier.weight(1f)
                        )
                    }
                } else {
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = "این سهم در سبد ثبت‌شده شما نیست؛ نقطه سربه‌سر بر مبنای قیمت روز محاسبه شده است.",
                        style = MaterialTheme.typography.labelSmall,
                        color = TextMuted
                    )
                }

                Spacer(modifier = Modifier.height(12.dp))
                EvidenceButton(
                    onClick = { onOpenEvidence(holder.evidence) },
                    modifier = Modifier.fillMaxWidth(),
                    tag = "holder_card_evidence_btn"
                )
            }
        }

        // 5. Expandable Advanced View Switch (Candlestick Chart + Codal Table)
        item(key = "advanced_view_section") {
            Glass3DCard(rimColor = GlassBorderSubtle) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "نمای پیشرفته (نمودار شمعی و جداول کدال)",
                            style = MaterialTheme.typography.titleMedium,
                            color = TextPrimary,
                            fontWeight = FontWeight.Bold
                        )
                        Text(
                            text = "نمایش سطوح حمایت، مقاومت، حد ضرر ATR و گزارش‌های فروش ماهانه",
                            style = MaterialTheme.typography.labelSmall,
                            color = TextMuted
                        )
                    }
                    Switch(
                        checked = advancedViewEnabled,
                        onCheckedChange = { advancedViewEnabled = it },
                        modifier = Modifier.testTag("advanced_view_switch"),
                        colors = SwitchDefaults.colors(
                            checkedThumbColor = DeepNavyBg,
                            checkedTrackColor = CyanAccent
                        )
                    )
                }

                AnimatedVisibility(visible = advancedViewEnabled) {
                    Column(
                        modifier = Modifier.padding(top = 12.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        if (inst.candles.isNotEmpty()) {
                            InteractiveCandlestickChart(
                                candles = inst.candles,
                                supportRial = inst.supportRial,
                                resistanceRial = inst.resistanceRial,
                                stopLossRial = inst.atrStopLossRial,
                                unit = unit
                            )
                        } else {
                            Text(
                                text = if (isLiveMode) {
                                    "نمودار شمعی از سرور دریافت نشد."
                                } else {
                                    "کندلی برای نمایش موجود نیست."
                                },
                                style = MaterialTheme.typography.bodySmall,
                                color = TextMuted
                            )
                        }

                        // Codal Monthly Sales Table
                        Text(
                            text = "جدول خلاصه گزارش‌های کدال",
                            style = MaterialTheme.typography.titleSmall,
                            color = GoldBright,
                            fontWeight = FontWeight.Bold
                        )
                        if (inst.codalReports.isEmpty()) {
                            Text(
                                text = if (isLiveMode) {
                                    "گزارش کدالی از سرور دریافت نشد."
                                } else {
                                    "گزارش کدالی موجود نیست."
                                },
                                style = MaterialTheme.typography.bodySmall,
                                color = TextMuted
                            )
                        }
                        inst.codalReports.forEach { report ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(12.dp))
                                    .background(DeepNavyBg.copy(alpha = 0.65f))
                                    .border(1.dp, DividerSubtle, RoundedCornerShape(12.dp))
                                    .padding(horizontal = 12.dp, vertical = 10.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(
                                        text = report.title,
                                        style = MaterialTheme.typography.bodyMedium,
                                        color = TextPrimary,
                                        fontWeight = FontWeight.SemiBold
                                    )
                                    Text(
                                        text = "${report.period} • تاریخ: ${report.dateJalali}",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = TextMuted
                                    )
                                }
                                Text(
                                    text = CurrencyFormatter.formatPercent(report.salesGrowthPct),
                                    style = MaterialTheme.typography.titleSmall,
                                    color = pnlColor(report.salesGrowthPct),
                                    fontWeight = FontWeight.ExtraBold
                                )
                            }
                        }
                    }
                }
            }
        }
        }

        item { Spacer(modifier = Modifier.height(14.dp)) }
    }
}
