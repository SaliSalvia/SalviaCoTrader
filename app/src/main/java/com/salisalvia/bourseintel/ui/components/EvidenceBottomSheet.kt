package com.salisalvia.bourseintel.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.rounded.AccountBalance
import androidx.compose.material.icons.rounded.CandlestickChart
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Newspaper
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material.icons.rounded.WaterDrop
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.salisalvia.bourseintel.data.model.EvidenceBundle
import com.salisalvia.bourseintel.data.model.NewsSourceTier
import com.salisalvia.bourseintel.ui.theme.CyanAccent
import com.salisalvia.bourseintel.ui.theme.DeepNavyBg
import com.salisalvia.bourseintel.ui.theme.DividerSubtle
import com.salisalvia.bourseintel.ui.theme.ElevatedSlate
import com.salisalvia.bourseintel.ui.theme.EmeraldAccent
import com.salisalvia.bourseintel.ui.theme.GlassCardBg
import com.salisalvia.bourseintel.ui.theme.GoldAccent
import com.salisalvia.bourseintel.ui.theme.RoseAccent
import com.salisalvia.bourseintel.ui.theme.RoseContainer
import com.salisalvia.bourseintel.ui.theme.TextMuted
import com.salisalvia.bourseintel.ui.theme.TextPrimary
import com.salisalvia.bourseintel.ui.theme.TextSecondary
import com.salisalvia.bourseintel.util.PersianNormalizer

/**
 * Global Evidence Drawer / Bottom Sheet (🔍 شواهد).
 * Accessible from every card across the entire app with high-contrast large Persian typography.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EvidenceBottomSheet(
    evidence: EvidenceBundle,
    onDismiss: () -> Unit
) {
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val uriHandler = LocalUriHandler.current

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = ElevatedSlate,
        contentColor = TextPrimary,
        shape = RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp),
        modifier = Modifier.testTag("evidence_bottom_sheet")
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 18.dp)
                .padding(bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            // Header
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column {
                    Text(
                        text = "پرونده شواهد سهم ${evidence.symbolTicker}",
                        style = MaterialTheme.typography.headlineSmall,
                        color = TextPrimary,
                        fontWeight = FontWeight.ExtraBold
                    )
                    Text(
                        text = "جمع‌بندی ۴ لایه قطعی و اعتبارسنجی اخبار پیش از تصمیم",
                        style = MaterialTheme.typography.bodySmall,
                        color = TextMuted
                    )
                }
                IconButton(
                    onClick = onDismiss,
                    modifier = Modifier.testTag("close_evidence_sheet")
                ) {
                    Icon(
                        imageVector = Icons.Rounded.Close,
                        contentDescription = "بستن کشوی شواهد",
                        tint = TextSecondary
                    )
                }
            }

            HorizontalDivider(color = DividerSubtle)

            // Block 1: Technical
            EvidenceSectionBlock(
                icon = Icons.Rounded.CandlestickChart,
                title = "۱. نمودار و تکنیکال",
                accent = CyanAccent,
                body = evidence.technicalSummary
            )

            // Block 2: Orderbook & Money Flow
            EvidenceSectionBlock(
                icon = Icons.Rounded.WaterDrop,
                title = "۲. تابلو و جریان پول حقیقی / حقوقی",
                accent = EmeraldAccent,
                body = evidence.orderbookFlowSummary
            )

            // Block 3: Fundamental & Codal with clickable link
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(16.dp))
                    .background(GlassCardBg)
                    .border(1.dp, GoldAccent.copy(alpha = 0.35f), RoundedCornerShape(16.dp))
                    .padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Icon(
                        imageVector = Icons.Rounded.AccountBalance,
                        contentDescription = null,
                        tint = GoldAccent,
                        modifier = Modifier.size(22.dp)
                    )
                    Text(
                        text = "۳. بنیادی و گزارش کدال",
                        style = MaterialTheme.typography.titleMedium,
                        color = GoldAccent,
                        fontWeight = FontWeight.Bold
                    )
                }
                Text(
                    text = evidence.fundamentalCodal.summary,
                    style = MaterialTheme.typography.bodyLarge,
                    color = TextPrimary
                )
                Surface(
                    modifier = Modifier
                        .clip(RoundedCornerShape(10.dp))
                        .clickable {
                            runCatching { uriHandler.openUri(evidence.fundamentalCodal.codalUrl) }
                        }
                        .testTag("codal_evidence_link"),
                    color = GoldAccent.copy(alpha = 0.16f),
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, GoldAccent.copy(alpha = 0.5f))
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Rounded.OpenInNew,
                            contentDescription = "باز کردن گزارش کدال",
                            tint = GoldAccent,
                            modifier = Modifier.size(16.dp)
                        )
                        Text(
                            text = "مشاهده اصل گزارش در سامانه کدال (Codal.ir)",
                            style = MaterialTheme.typography.labelLarge,
                            color = GoldAccent
                        )
                    }
                }
            }

            // Block 4: News & Rumors verification
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(16.dp))
                    .background(GlassCardBg)
                    .border(1.dp, CyanAccent.copy(alpha = 0.28f), RoundedCornerShape(16.dp))
                    .padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Icon(
                        imageVector = Icons.Rounded.Newspaper,
                        contentDescription = null,
                        tint = CyanAccent,
                        modifier = Modifier.size(22.dp)
                    )
                    Text(
                        text = "۴. اخبار و راستی‌آزمایی شایعات",
                        style = MaterialTheme.typography.titleMedium,
                        color = CyanAccent,
                        fontWeight = FontWeight.Bold
                    )
                }

                evidence.newsAndRumors.forEach { item ->
                    val tierColor = when (item.tier) {
                        NewsSourceTier.OFFICIAL_CODAL -> EmeraldAccent
                        NewsSourceTier.CREDIBLE_MEDIA -> CyanAccent
                        NewsSourceTier.UNVERIFIED_RUMOR -> GoldAccent
                        NewsSourceTier.CONTRADICTED -> RoseAccent
                    }
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(12.dp))
                            .background(DeepNavyBg.copy(alpha = 0.65f))
                            .border(1.dp, tierColor.copy(alpha = 0.35f), RoundedCornerShape(12.dp))
                            .padding(10.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            StatusPillBadge(text = item.tier.labelFa, accentColor = tierColor)
                            if (item.corroborationCount > 1) {
                                Text(
                                    text = "${PersianNormalizer.toPersianDigits(item.corroborationCount.toString())} بازنشر (۱ امتیاز)",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = TextMuted
                                )
                            }
                        }
                        Text(
                            text = item.title,
                            style = MaterialTheme.typography.bodyMedium,
                            color = TextPrimary,
                            fontWeight = FontWeight.Medium
                        )
                    }
                }
            }

            // Red/Amber Highlighted Box: Invalidation & Opposite Risk
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(16.dp))
                    .background(RoseContainer)
                    .border(1.5.dp, RoseAccent.copy(alpha = 0.75f), RoundedCornerShape(16.dp))
                    .padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Icon(
                        imageVector = Icons.Rounded.Shield,
                        contentDescription = null,
                        tint = RoseAccent,
                        modifier = Modifier.size(22.dp)
                    )
                    Text(
                        text = "شرط ابطال و ریسک مخالف (خط قرمز ضدضرر)",
                        style = MaterialTheme.typography.titleMedium,
                        color = RoseAccent,
                        fontWeight = FontWeight.ExtraBold
                    )
                }
                Text(
                    text = evidence.invalidationAndRisk,
                    style = MaterialTheme.typography.bodyLarge,
                    color = TextPrimary,
                    fontWeight = FontWeight.Medium
                )
            }
        }
    }
}

@Composable
private fun EvidenceSectionBlock(
    icon: ImageVector,
    title: String,
    accent: Color,
    body: String
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(GlassCardBg)
            .border(1.dp, accent.copy(alpha = 0.30f), RoundedCornerShape(16.dp))
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Icon(
                imageVector = icon,
                contentDescription = null,
                tint = accent,
                modifier = Modifier.size(22.dp)
            )
            Text(
                text = title,
                style = MaterialTheme.typography.titleMedium,
                color = accent,
                fontWeight = FontWeight.Bold
            )
        }
        Text(
            text = body,
            style = MaterialTheme.typography.bodyLarge,
            color = TextPrimary
        )
    }
}
