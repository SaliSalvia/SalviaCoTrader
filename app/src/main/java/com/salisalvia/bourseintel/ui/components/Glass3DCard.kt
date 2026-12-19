package com.salisalvia.bourseintel.ui.components

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.ripple
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.salisalvia.bourseintel.ui.theme.CyanAccent
import com.salisalvia.bourseintel.ui.theme.CyanContainer
import com.salisalvia.bourseintel.ui.theme.DeepNavyBg
import com.salisalvia.bourseintel.ui.theme.DividerSubtle
import com.salisalvia.bourseintel.ui.theme.ElevatedSlate
import com.salisalvia.bourseintel.ui.theme.EmeraldAccent
import com.salisalvia.bourseintel.ui.theme.GlassBorderSubtle
import com.salisalvia.bourseintel.ui.theme.GlassCardBg
import com.salisalvia.bourseintel.ui.theme.GlassCardHighlight
import com.salisalvia.bourseintel.ui.theme.GoldAccent
import com.salisalvia.bourseintel.ui.theme.RoseAccent
import com.salisalvia.bourseintel.ui.theme.SpecularWhiteTop
import com.salisalvia.bourseintel.ui.theme.TextMuted
import com.salisalvia.bourseintel.ui.theme.TextPrimary
import com.salisalvia.bourseintel.ui.theme.TextSecondary
import com.salisalvia.bourseintel.util.CurrencyFormatter
import com.salisalvia.bourseintel.util.CurrencyUnit

/**
 * Zero-lag GPU-composited 3D Glassmorphic Card with specular rim-light and subtle press tilt.
 */
@Composable
fun Glass3DCard(
    modifier: Modifier = Modifier,
    rimColor: Color = GlassBorderSubtle,
    cornerRadius: Dp = 20.dp,
    contentPadding: PaddingValues = PaddingValues(16.dp),
    onClick: (() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit
) {
    val interactionSource = remember { MutableInteractionSource() }
    val isPressed by interactionSource.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (isPressed && onClick != null) 0.985f else 1f,
        animationSpec = spring(dampingRatio = 0.65f, stiffness = 450f),
        label = "card_scale"
    )
    val tiltX by animateFloatAsState(
        targetValue = if (isPressed && onClick != null) 2.5f else 0f,
        animationSpec = spring(dampingRatio = 0.65f, stiffness = 400f),
        label = "card_tilt"
    )

    val shape = RoundedCornerShape(cornerRadius)
    val surfaceGradient = Brush.verticalGradient(
        colors = listOf(GlassCardHighlight, GlassCardBg, ElevatedSlate)
    )
    val borderGradient = Brush.verticalGradient(
        colors = listOf(
            rimColor.copy(alpha = 0.78f),
            SpecularWhiteTop,
            rimColor.copy(alpha = 0.18f)
        )
    )

    val baseModifier = modifier
        .graphicsLayer {
            scaleX = scale
            scaleY = scale
            rotationX = tiltX
            cameraDistance = 14f * density
        }
        .shadow(
            elevation = 12.dp,
            shape = shape,
            ambientColor = Color.Black,
            spotColor = rimColor.copy(alpha = 0.32f)
        )
        .clip(shape)
        .background(surfaceGradient)
        .border(width = 1.dp, brush = borderGradient, shape = shape)

    val clickableModifier = if (onClick != null) {
        baseModifier.clickable(
            interactionSource = interactionSource,
            indication = ripple(color = rimColor.copy(alpha = 0.35f)),
            onClick = onClick
        )
    } else {
        baseModifier
    }

    Column(
        modifier = clickableModifier.padding(contentPadding),
        content = content
    )
}

/**
 * Atmospheric fintech background gradient with subtle ambient specular glow.
 */
fun Modifier.fintechAmbientBackground(): Modifier = this
    .background(DeepNavyBg)
    .drawBehind {
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(CyanAccent.copy(alpha = 0.11f), Color.Transparent),
                center = Offset(size.width * 0.16f, size.height * 0.05f),
                radius = size.width * 0.78f
            )
        )
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(GoldAccent.copy(alpha = 0.09f), Color.Transparent),
                center = Offset(size.width * 0.86f, size.height * 0.14f),
                radius = size.width * 0.68f
            )
        )
    }

@Composable
fun StatusPillBadge(
    text: String,
    accentColor: Color,
    modifier: Modifier = Modifier
) {
    Surface(
        modifier = modifier,
        color = accentColor.copy(alpha = 0.16f),
        shape = RoundedCornerShape(50),
        border = BorderStroke(1.dp, accentColor.copy(alpha = 0.45f))
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            Box(
                modifier = Modifier
                    .size(7.dp)
                    .clip(CircleShape)
                    .background(accentColor)
            )
            Text(
                text = text,
                style = MaterialTheme.typography.labelMedium,
                color = accentColor,
                fontWeight = FontWeight.Bold
            )
        }
    }
}

/**
 * Luminous Traffic-Light Beacon with soft outer halo for instant visual scanning.
 */
@Composable
fun LuminousBeacon(
    color: Color,
    size: Dp = 18.dp,
    modifier: Modifier = Modifier
) {
    Box(
        modifier = modifier.size(size),
        contentAlignment = Alignment.Center
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .clip(CircleShape)
                .background(color.copy(alpha = 0.26f))
        )
        Box(
            modifier = Modifier
                .size(size * 0.56f)
                .clip(CircleShape)
                .background(color)
        )
    }
}

/**
 * Circular Arc Gauge for 3D Confidence Metrics (Data Quality, Confluence, Risk).
 */
@Composable
fun CircularMetricGauge(
    label: String,
    valueText: String,
    progress: Float,
    color: Color,
    modifier: Modifier = Modifier
) {
    val animatedProgress by animateFloatAsState(
        targetValue = progress.coerceIn(0f, 1f),
        animationSpec = tween(durationMillis = 650),
        label = "gauge_progress"
    )

    Column(
        modifier = modifier
            .clip(RoundedCornerShape(16.dp))
            .background(DeepNavyBg.copy(alpha = 0.72f))
            .border(1.dp, color.copy(alpha = 0.35f), RoundedCornerShape(16.dp))
            .padding(vertical = 12.dp, horizontal = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        Box(
            modifier = Modifier.size(66.dp),
            contentAlignment = Alignment.Center
        ) {
            Canvas(modifier = Modifier.fillMaxSize()) {
                val strokeWidth = 6.dp.toPx()
                val pad = strokeWidth / 2f
                val arcSize = Size(size.width - strokeWidth, size.height - strokeWidth)
                drawArc(
                    color = DividerSubtle,
                    startAngle = 135f,
                    sweepAngle = 270f,
                    useCenter = false,
                    topLeft = Offset(pad, pad),
                    size = arcSize,
                    style = Stroke(width = strokeWidth, cap = StrokeCap.Round)
                )
                drawArc(
                    color = color,
                    startAngle = 135f,
                    sweepAngle = 270f * animatedProgress,
                    useCenter = false,
                    topLeft = Offset(pad, pad),
                    size = arcSize,
                    style = Stroke(width = strokeWidth, cap = StrokeCap.Round)
                )
            }
            Text(
                text = valueText,
                style = MaterialTheme.typography.labelLarge,
                color = color,
                fontWeight = FontWeight.ExtraBold
            )
        }
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            color = TextSecondary,
            fontWeight = FontWeight.SemiBold
        )
    }
}

/**
 * Visual Risk-to-Reward Range Bar showing Stop Loss (Rose) -> Current Price (Cyan) -> Target (Emerald).
 */
@Composable
fun RiskRewardRangeBar(
    stopLossRial: Long,
    currentPriceRial: Long,
    targetRial: Long,
    unit: CurrencyUnit,
    modifier: Modifier = Modifier
) {
    val span = (targetRial - stopLossRial).coerceAtLeast(1L)
    val currentFraction = ((currentPriceRial - stopLossRial).toFloat() / span.toFloat()).coerceIn(0.08f, 0.92f)

    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(DeepNavyBg.copy(alpha = 0.65f))
            .border(1.dp, GlassBorderSubtle, RoundedCornerShape(12.dp))
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Text(
                text = "هدف: ${CurrencyFormatter.formatPrice(targetRial, unit, false)}",
                style = MaterialTheme.typography.labelSmall,
                color = EmeraldAccent,
                fontWeight = FontWeight.Bold
            )
            Text(
                text = "قیمت روز: ${CurrencyFormatter.formatPrice(currentPriceRial, unit, false)}",
                style = MaterialTheme.typography.labelSmall,
                color = CyanAccent,
                fontWeight = FontWeight.Bold
            )
            Text(
                text = "حد ضرر: ${CurrencyFormatter.formatPrice(stopLossRial, unit, false)}",
                style = MaterialTheme.typography.labelSmall,
                color = RoseAccent,
                fontWeight = FontWeight.Bold
            )
        }
        Canvas(
            modifier = Modifier
                .fillMaxWidth()
                .height(14.dp)
        ) {
            val trackH = 6.dp.toPx()
            val cy = size.height / 2f
            val corner = CornerRadius(trackH / 2f, trackH / 2f)

            // Full gradient track (Emerald on right/target in RTL -> Rose on left/stop loss, mapped visually)
            drawRoundRect(
                brush = Brush.horizontalGradient(
                    colors = listOf(EmeraldAccent, CyanAccent, RoseAccent)
                ),
                topLeft = Offset(0f, cy - trackH / 2f),
                size = Size(size.width, trackH),
                cornerRadius = corner
            )

            // Current position marker (closer to target = left in RTL visual layout)
            val markerX = size.width * (1f - currentFraction)
            drawCircle(
                color = Color.White,
                radius = 6.dp.toPx(),
                center = Offset(markerX, cy)
            )
            drawCircle(
                color = DeepNavyBg,
                radius = 3.dp.toPx(),
                center = Offset(markerX, cy)
            )
        }
    }
}

@Composable
fun EvidenceButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    tag: String = "evidence_button"
) {
    OutlinedButton(
        onClick = onClick,
        modifier = modifier
            .height(48.dp)
            .testTag(tag),
        shape = RoundedCornerShape(12.dp),
        border = BorderStroke(1.dp, CyanAccent.copy(alpha = 0.65f)),
        colors = ButtonDefaults.outlinedButtonColors(
            containerColor = CyanContainer,
            contentColor = CyanAccent
        ),
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp)
    ) {
        Icon(
            imageVector = Icons.Rounded.Search,
            contentDescription = "مشاهده شواهد سهم",
            modifier = Modifier.size(18.dp)
        )
        Spacer(modifier = Modifier.width(6.dp))
        Text(
            text = "شواهد",
            style = MaterialTheme.typography.labelLarge,
            fontWeight = FontWeight.Bold
        )
    }
}

@Composable
fun MetricKeyValueBox(
    label: String,
    value: String,
    valueColor: Color = TextPrimary,
    modifier: Modifier = Modifier
) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(12.dp))
            .background(DeepNavyBg.copy(alpha = 0.62f))
            .border(1.dp, GlassBorderSubtle, RoundedCornerShape(12.dp))
            .padding(horizontal = 10.dp, vertical = 8.dp)
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            color = TextMuted
        )
        Spacer(modifier = Modifier.height(2.dp))
        Text(
            text = value,
            style = MaterialTheme.typography.titleSmall,
            color = valueColor,
            fontWeight = FontWeight.Bold
        )
    }
}

fun pnlColor(value: Double): Color = when {
    value > 0.05 -> EmeraldAccent
    value < -0.05 -> RoseAccent
    else -> TextSecondary
}
