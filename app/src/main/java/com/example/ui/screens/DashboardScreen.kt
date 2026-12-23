package com.example.ui.screens

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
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
import androidx.compose.foundation.layout.fillMaxHeight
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
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.rounded.AddCircleOutline
import androidx.compose.material.icons.rounded.Analytics
import androidx.compose.material.icons.rounded.LocalFireDepartment
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.automirrored.rounded.ReceiptLong
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.VerifiedUser
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.data.model.EvidenceBundle
import com.example.data.model.PortfolioHoldingView
import com.example.data.model.PortfolioSummary
import com.example.data.model.TrafficLight
import com.example.ui.components.EvidenceButton
import com.example.ui.components.Glass3DCard
import com.example.ui.components.LuminousBeacon
import com.example.ui.components.MetricKeyValueBox
import com.example.ui.components.StatusPillBadge
import com.example.ui.components.pnlColor
import com.example.ui.theme.CyanAccent
import com.example.ui.theme.CyanBright
import com.example.ui.theme.DeepNavyBg
import com.example.ui.theme.EmeraldAccent
import com.example.ui.theme.GoldAccent
import com.example.ui.theme.GoldBright
import com.example.ui.theme.GoldContainer
import com.example.ui.theme.RoseAccent
import com.example.ui.theme.RoseContainer
import com.example.ui.theme.TextMuted
import com.example.ui.theme.TextPrimary
import com.example.ui.theme.TextSecondary
import com.example.util.CurrencyFormatter
import com.example.util.CurrencyUnit
import com.example.util.JalaliCalendar
import com.example.util.PersianNormalizer

@Composable
fun DashboardScreen(
    summary: PortfolioSummary,
    unit: CurrencyUnit,
    showOnboarding: Boolean,
    onDismissOnboarding: () -> Unit,
    onQuickAddHolding: () -> Unit,
    onGoToSearch: () -> Unit,
    onDiscoverHotPicks: () -> Unit,
    onOpenSymbol: (String) -> Unit,
    onOpenEvidence: (EvidenceBundle) -> Unit,
    modifier: Modifier = Modifier
) {
    LazyColumn(
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)
    ) {
        if (showOnboarding) {
            item(key = "onboarding_banner") {
                OnboardingWelcomeCard(
                    onAddHolding = {
                        onDismissOnboarding()
                        onQuickAddHolding()
                    },
                    onSkipToSearch = {
                        onDismissOnboarding()
                        onGoToSearch()
                    }
                )
            }
        }

        // 1. Portfolio Summary Hero Card (with Segmented Risk Health Bar + 1.25% Commission + Weekly Fees)
        item(key = "portfolio_summary") {
            PortfolioSummaryHeroCard(summary = summary, unit = unit)
        }

        // 2. Hero 3D Glowing CTA Button: Live Hot Picks
        item(key = "hot_picks_cta") {
            GlowingHotPicksHeroButton(onClick = onDiscoverHotPicks)
        }

        // 3. Holdings Section Header
        item(key = "holdings_header") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "وضعیت لحظه‌ای سهم‌های سبد شما",
                        style = MaterialTheme.typography.titleLarge,
                        color = TextPrimary,
                        fontWeight = FontWeight.ExtraBold
                    )
                    Text(
                        text = "چراغ راهنمای ضدضرر + دکمه شواهد برای هر سهم",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextMuted
                    )
                    Text(
                        text = "منبع داده: سرور FastAPI" + (summary.generatedAtEpoch?.let {
                            " • آخرین به‌روزرسانی: ${JalaliCalendar.formatEpochToJalaliDateTime(it)}"
                        } ?: ""),
                        style = MaterialTheme.typography.labelSmall,
                        color = CyanBright
                    )
                    if (summary.dataNoteFa != null) {
                        Text(
                            text = summary.dataNoteFa,
                            style = MaterialTheme.typography.labelSmall,
                            color = if (summary.dataNoteFa.contains("خطا")) RoseAccent else GoldBright,
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                }
                OutlinedButton(
                    onClick = onQuickAddHolding,
                    modifier = Modifier
                        .height(48.dp)
                        .testTag("dashboard_add_lot_btn"),
                    shape = RoundedCornerShape(12.dp),
                    border = BorderStroke(1.dp, GoldAccent.copy(alpha = 0.55f)),
                    contentPadding = PaddingValues(horizontal = 12.dp)
                ) {
                    Icon(
                        imageVector = Icons.Rounded.AddCircleOutline,
                        contentDescription = "افزودن سهم به سبد",
                        tint = GoldAccent,
                        modifier = Modifier.size(18.dp)
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("افزودن سهم", color = GoldAccent, style = MaterialTheme.typography.labelLarge)
                }
            }
        }

        if (summary.holdings.isEmpty()) {
            item(key = "empty_holdings") {
                Glass3DCard(rimColor = CyanAccent.copy(alpha = 0.4f)) {
                    Text(
                        text = "هنوز داده‌ای ثبت نشده",
                        style = MaterialTheme.typography.titleMedium,
                        color = TextPrimary,
                        fontWeight = FontWeight.Bold
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = if (summary.dataNoteFa != null && summary.dataNoteFa.contains("خطا")) {
                            summary.dataNoteFa
                        } else {
                            "پله‌های خرید خود را اضافه کنید تا در سرور ذخیره شود و نقطه سربه‌سر (با ۱.۲۵٪ کارمزد) و حد ضرر آن محاسبه گردد."
                        },
                        style = MaterialTheme.typography.bodyMedium,
                        color = if (summary.dataNoteFa != null && summary.dataNoteFa.contains("خطا")) RoseAccent else TextSecondary
                    )
                }
            }
        } else {
            items(summary.holdings, key = { it.insCode }) { holding ->
                FatherHoldingActionCard(
                    holding = holding,
                    unit = unit,
                    onClickCard = { onOpenSymbol(holding.insCode) },
                    onOpenEvidence = { onOpenEvidence(holding.evidence) }
                )
            }
        }

        item { Spacer(modifier = Modifier.height(14.dp)) }
    }
}

@Composable
private fun OnboardingWelcomeCard(
    onAddHolding: () -> Unit,
    onSkipToSearch: () -> Unit
) {
    Glass3DCard(
        rimColor = CyanAccent,
        modifier = Modifier.testTag("onboarding_welcome_card")
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Icon(
                imageVector = Icons.Rounded.VerifiedUser,
                contentDescription = null,
                tint = CyanAccent,
                modifier = Modifier.size(26.dp)
            )
            Column {
                Text(
                    text = "اینیکی واسه باباعه - تحلیلگر شخصی",
                    style = MaterialTheme.typography.titleMedium,
                    color = TextPrimary,
                    fontWeight = FontWeight.ExtraBold
                )
                Text(
                    text = "«ی تیم تحلیلگر ، واسه خودت»",
                    style = MaterialTheme.typography.bodySmall,
                    color = GoldBright,
                    fontWeight = FontWeight.Medium
                )
            }
        }
        Spacer(modifier = Modifier.height(8.dp))
        Text(
            text = "دستیار ضدضرر شما آماده است. برای محاسبه دقیق نقطه سربه‌سر (با کارمزد ۱.۲۵٪) و هشدار خروج، سهم‌هایی که الان دارید را ثبت کنید یا مستقیماً یک سهم را جستجو نمایید.",
            style = MaterialTheme.typography.bodyMedium,
            color = TextSecondary
        )
        Spacer(modifier = Modifier.height(14.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Button(
                onClick = onAddHolding,
                modifier = Modifier
                    .weight(1f)
                    .height(48.dp)
                    .testTag("onboarding_add_holding_btn"),
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = GoldAccent,
                    contentColor = DeepNavyBg
                )
            ) {
                Text("ثبت سهم فعلی من", fontWeight = FontWeight.Bold)
            }
            OutlinedButton(
                onClick = onSkipToSearch,
                modifier = Modifier
                    .weight(1f)
                    .height(48.dp)
                    .testTag("onboarding_skip_search_btn"),
                shape = RoundedCornerShape(12.dp),
                border = BorderStroke(1.dp, CyanAccent.copy(alpha = 0.6f))
            ) {
                Icon(
                    imageVector = Icons.Rounded.Search,
                    contentDescription = null,
                    tint = CyanAccent,
                    modifier = Modifier.size(18.dp)
                )
                Spacer(modifier = Modifier.width(4.dp))
                Text("جستجوی سهم", color = CyanAccent, fontWeight = FontWeight.Bold)
            }
        }
    }
}

@Composable
private fun PortfolioSummaryHeroCard(
    summary: PortfolioSummary,
    unit: CurrencyUnit
) {
    val netColor = pnlColor(summary.totalNetPnlPct)
    val safeVal = summary.holdings.filter { it.trafficLight == TrafficLight.GREEN }.sumOf { it.currentValueRial }
    val warnVal = summary.holdings.filter { it.trafficLight == TrafficLight.AMBER }.sumOf { it.currentValueRial }
    val dangerVal = summary.holdings.filter { it.trafficLight == TrafficLight.RED }.sumOf { it.currentValueRial }
    val totalVal = (safeVal + warnVal + dangerVal).coerceAtLeast(1L)

    val safeCount = summary.holdings.count { it.trafficLight == TrafficLight.GREEN }
    val warnCount = summary.holdings.count { it.trafficLight == TrafficLight.AMBER }
    val dangerCount = summary.holdings.count { it.trafficLight == TrafficLight.RED }

    Glass3DCard(
        rimColor = if (summary.totalNetPnlRial >= 0) EmeraldAccent else RoseAccent,
        modifier = Modifier.testTag("portfolio_summary_card")
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                text = "ارزش کل سبد دارایی",
                style = MaterialTheme.typography.titleSmall,
                color = TextMuted
            )
            StatusPillBadge(
                text = "لحاظ کارمزد ۱.۲۵٪",
                accentColor = CyanAccent
            )
        }

        Spacer(modifier = Modifier.height(6.dp))

        Text(
            text = CurrencyFormatter.formatCompactMoney(summary.totalValueRial, unit),
            style = MaterialTheme.typography.displaySmall,
            color = TextPrimary,
            fontWeight = FontWeight.ExtraBold
        )

        Spacer(modifier = Modifier.height(12.dp))

        MetricKeyValueBox(
            label = "سود / زیان خالص واقعی (پس از کارمزد خرید و فروش)",
            value = "${CurrencyFormatter.formatCompactMoney(summary.totalNetPnlRial, unit)}  (${CurrencyFormatter.formatPercent(summary.totalNetPnlPct)})",
            valueColor = netColor,
            modifier = Modifier.fillMaxWidth()
        )

        // Visual Segmented Portfolio Risk Health Bar
        if (summary.holdings.isNotEmpty()) {
            Spacer(modifier = Modifier.height(12.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = "توزیع ایمنی سبد:",
                    style = MaterialTheme.typography.labelSmall,
                    color = TextMuted
                )
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (safeCount > 0) {
                        Text(
                            text = "● ${PersianNormalizer.toPersianDigits(safeCount.toString())} سالم",
                            style = MaterialTheme.typography.labelSmall,
                            color = EmeraldAccent,
                            fontWeight = FontWeight.Bold
                        )
                    }
                    if (warnCount > 0) {
                        Text(
                            text = "● ${PersianNormalizer.toPersianDigits(warnCount.toString())} احتیاط",
                            style = MaterialTheme.typography.labelSmall,
                            color = GoldBright,
                            fontWeight = FontWeight.Bold
                        )
                    }
                    if (dangerCount > 0) {
                        Text(
                            text = "● ${PersianNormalizer.toPersianDigits(dangerCount.toString())} هشدار",
                            style = MaterialTheme.typography.labelSmall,
                            color = RoseAccent,
                            fontWeight = FontWeight.Bold
                        )
                    }
                }
            }
            Spacer(modifier = Modifier.height(6.dp))
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(8.dp)
                    .clip(RoundedCornerShape(50))
                    .background(DeepNavyBg),
                horizontalArrangement = Arrangement.spacedBy(2.dp)
            ) {
                if (safeVal > 0L) {
                    Box(
                        modifier = Modifier
                            .weight(safeVal.toFloat() / totalVal.toFloat())
                            .fillMaxHeight()
                            .background(EmeraldAccent)
                    )
                }
                if (warnVal > 0L) {
                    Box(
                        modifier = Modifier
                            .weight(warnVal.toFloat() / totalVal.toFloat())
                            .fillMaxHeight()
                            .background(GoldAccent)
                    )
                }
                if (dangerVal > 0L) {
                    Box(
                        modifier = Modifier
                            .weight(dangerVal.toFloat() / totalVal.toFloat())
                            .fillMaxHeight()
                            .background(RoseAccent)
                    )
                }
            }
        }

        Spacer(modifier = Modifier.height(12.dp))

        // Prominent Weekly Commissions Paid Warning Badge
        Surface(
            modifier = Modifier
                .fillMaxWidth()
                .testTag("weekly_commission_warning"),
            color = GoldContainer,
            shape = RoundedCornerShape(14.dp),
            border = BorderStroke(1.dp, GoldAccent.copy(alpha = 0.55f))
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.weight(1f)
                ) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Rounded.ReceiptLong,
                        contentDescription = null,
                        tint = GoldBright,
                        modifier = Modifier.size(22.dp)
                    )
                    Column {
                        Text(
                            text = "کارمزد پرداختی این هفته",
                            style = MaterialTheme.typography.labelMedium,
                            color = GoldBright,
                            fontWeight = FontWeight.Bold
                        )
                        Text(
                            text = "معاملات پیاپی سود را می‌خورد؛ پیش‌فرض سیستم «صبر» است.",
                            style = MaterialTheme.typography.labelSmall,
                            color = TextSecondary
                        )
                    }
                }
                Spacer(modifier = Modifier.width(8.dp))
                Text(
                    text = CurrencyFormatter.formatPrice(summary.weeklyCommissionsPaidRial, unit),
                    style = MaterialTheme.typography.titleSmall,
                    color = GoldBright,
                    fontWeight = FontWeight.ExtraBold
                )
            }
        }
    }
}

@Composable
private fun GlowingHotPicksHeroButton(onClick: () -> Unit) {
    val infiniteTransition = rememberInfiniteTransition(label = "cta_pulse")
    val glowAlpha by infiniteTransition.animateFloat(
        initialValue = 0.42f,
        targetValue = 0.72f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 1600, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Reverse
        ),
        label = "cta_glow"
    )

    val shape = RoundedCornerShape(22.dp)
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .shadow(
                elevation = 16.dp,
                shape = shape,
                spotColor = GoldAccent.copy(alpha = glowAlpha),
                ambientColor = CyanAccent.copy(alpha = glowAlpha * 0.6f)
            )
            .clip(shape)
            .background(
                Brush.horizontalGradient(
                    colors = listOf(
                        Color(0xFFD97706),
                        GoldAccent,
                        Color(0xFF0EA5E9)
                    )
                )
            )
            .border(1.5.dp, Color.White.copy(alpha = 0.45f), shape)
            .clickable(onClick = onClick)
            .padding(horizontal = 18.dp, vertical = 18.dp)
            .testTag("hero_hot_picks_cta")
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                modifier = Modifier.weight(1f)
            ) {
                Box(
                    modifier = Modifier
                        .size(50.dp)
                        .clip(CircleShape)
                        .background(DeepNavyBg.copy(alpha = 0.25f)),
                    contentAlignment = Alignment.Center
                ) {
                    Icon(
                        imageVector = Icons.Rounded.LocalFireDepartment,
                        contentDescription = null,
                        tint = Color.White,
                        modifier = Modifier.size(30.dp)
                    )
                }
                Column {
                    Text(
                        text = "کشف پیشنهادات داغ روز",
                        style = MaterialTheme.typography.titleLarge,
                        color = DeepNavyBg,
                        fontWeight = FontWeight.ExtraBold
                    )
                    Text(
                        text = "اسکن زنده ۸۰۰ نماد در ۳ افق (چند ساعته، کوتاه‌مدت، ۴۵ روزه)",
                        style = MaterialTheme.typography.labelMedium,
                        color = DeepNavyBg.copy(alpha = 0.88f),
                        fontWeight = FontWeight.SemiBold
                    )
                }
            }
            Icon(
                imageVector = Icons.AutoMirrored.Rounded.ArrowForward,
                contentDescription = "شروع اسکن زنده پیشنهادات داغ",
                tint = DeepNavyBg,
                modifier = Modifier.size(26.dp)
            )
        }
    }
}

@Composable
private fun FatherHoldingActionCard(
    holding: PortfolioHoldingView,
    unit: CurrencyUnit,
    onClickCard: () -> Unit,
    onOpenEvidence: () -> Unit
) {
    val lightColor = when (holding.trafficLight) {
        TrafficLight.GREEN -> EmeraldAccent
        TrafficLight.AMBER -> GoldAccent
        TrafficLight.RED -> RoseAccent
    }
    val pnlClr = pnlColor(holding.netPnlPct)

    Glass3DCard(
        rimColor = lightColor.copy(alpha = 0.7f),
        onClick = onClickCard,
        modifier = Modifier.testTag("holding_card_${holding.ticker}")
    ) {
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
                LuminousBeacon(color = lightColor, size = 20.dp)
                Column {
                    Text(
                        text = holding.ticker,
                        style = MaterialTheme.typography.titleLarge,
                        color = TextPrimary,
                        fontWeight = FontWeight.ExtraBold
                    )
                    Text(
                        text = holding.companyName,
                        style = MaterialTheme.typography.bodySmall,
                        color = TextMuted
                    )
                }
            }

            Column(horizontalAlignment = Alignment.End) {
                if (holding.priceAvailable) {
                    Text(
                        text = CurrencyFormatter.formatPrice(holding.currentPriceRial, unit),
                        style = MaterialTheme.typography.titleMedium,
                        color = TextPrimary,
                        fontWeight = FontWeight.Bold
                    )
                    Spacer(modifier = Modifier.height(3.dp))
                    Surface(
                        color = pnlClr.copy(alpha = 0.16f),
                        shape = RoundedCornerShape(8.dp)
                    ) {
                        Text(
                            text = "خالص: ${CurrencyFormatter.formatPercent(holding.netPnlPct)}",
                            style = MaterialTheme.typography.labelMedium,
                            color = pnlClr,
                            fontWeight = FontWeight.ExtraBold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
                        )
                    }
                } else {
                    Text(
                        text = "قیمت در دسترس نیست",
                        style = MaterialTheme.typography.labelLarge,
                        color = GoldBright,
                        fontWeight = FontWeight.Bold
                    )
                    Spacer(modifier = Modifier.height(3.dp))
                    Surface(
                        color = GoldAccent.copy(alpha = 0.16f),
                        shape = RoundedCornerShape(8.dp)
                    ) {
                        Text(
                            text = "بازده: —",
                            style = MaterialTheme.typography.labelMedium,
                            color = GoldBright,
                            fontWeight = FontWeight.ExtraBold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
                        )
                    }
                }
            }
        }

        Spacer(modifier = Modifier.height(10.dp))

        if (!holding.priceAvailable) {
            Surface(
                color = GoldContainer,
                shape = RoundedCornerShape(12.dp),
                border = BorderStroke(1.dp, GoldAccent.copy(alpha = 0.65f)),
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(
                    text = holding.priceUnavailableReasonFa
                        ?: "قیمت لحظه‌ای این نماد از سرور در دسترس نیست؛ این سهم در جمع کل لحاظ نشد.",
                    style = MaterialTheme.typography.labelMedium,
                    color = GoldBright,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp)
                )
            }
        } else if (holding.averagingDownLocked) {
            Surface(
                color = RoseContainer,
                shape = RoundedCornerShape(12.dp),
                border = BorderStroke(1.dp, RoseAccent.copy(alpha = 0.65f)),
                modifier = Modifier.fillMaxWidth()
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Icon(
                        imageVector = Icons.Rounded.Lock,
                        contentDescription = null,
                        tint = RoseAccent,
                        modifier = Modifier.size(18.dp)
                    )
                    Text(
                        text = holding.shortAdviceFa,
                        style = MaterialTheme.typography.labelLarge,
                        color = RoseAccent,
                        fontWeight = FontWeight.Bold
                    )
                }
            }
        } else {
            StatusPillBadge(
                text = "توصیه سیستم: ${holding.shortAdviceFa}",
                accentColor = lightColor
            )
        }

        Spacer(modifier = Modifier.height(10.dp))

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            MetricKeyValueBox(
                label = "سربه‌سر واقعی (×۱.۰۱۲۵)",
                value = CurrencyFormatter.formatPrice(holding.breakEvenPriceRial, unit),
                valueColor = GoldBright,
                modifier = Modifier.weight(1f)
            )
            MetricKeyValueBox(
                label = "ارزش فعلی دارایی",
                value = if (holding.priceAvailable) CurrencyFormatter.formatCompactMoney(holding.currentValueRial, unit) else "—",
                valueColor = TextPrimary,
                modifier = Modifier.weight(1f)
            )
        }

        Spacer(modifier = Modifier.height(12.dp))

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            EvidenceButton(
                onClick = onOpenEvidence,
                modifier = Modifier.weight(1f),
                tag = "holding_evidence_${holding.ticker}"
            )
            OutlinedButton(
                onClick = onClickCard,
                modifier = Modifier
                    .weight(1f)
                    .height(48.dp)
                    .testTag("holding_analyze_${holding.ticker}"),
                shape = RoundedCornerShape(12.dp),
                border = BorderStroke(1.dp, GoldAccent.copy(alpha = 0.55f))
            ) {
                Icon(
                    imageVector = Icons.Rounded.Analytics,
                    contentDescription = "تحلیل کامل سهم",
                    tint = GoldBright,
                    modifier = Modifier.size(18.dp)
                )
                Spacer(modifier = Modifier.width(6.dp))
                Text(
                    text = "تحلیل کامل",
                    style = MaterialTheme.typography.labelLarge,
                    color = GoldBright,
                    fontWeight = FontWeight.Bold
                )
            }
        }
    }
}
