package com.salisalvia.bourseintel.ui.components

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateIntAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.salisalvia.bourseintel.ui.theme.CyanAccent
import com.salisalvia.bourseintel.ui.theme.CyanBright
import com.salisalvia.bourseintel.ui.theme.EmeraldAccent
import com.salisalvia.bourseintel.ui.theme.GoldAccent
import com.salisalvia.bourseintel.ui.theme.GoldBright
import com.salisalvia.bourseintel.ui.theme.TextMuted
import com.salisalvia.bourseintel.ui.theme.TextPrimary
import com.salisalvia.bourseintel.util.PersianNormalizer
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * Lightweight 60fps 5-Ring Neon 3D Orbital Core for Live Hot Picks SSE Scanner.
 * Lights up each concentric ring as its analysis stage completes and displays animated %.
 */
@Composable
fun OrbitalScannerCore(
    progressPercent: Int,
    activeRingCount: Int,
    etaSeconds: Int,
    modifier: Modifier = Modifier
) {
    val animatedPercent by animateIntAsState(
        targetValue = progressPercent.coerceIn(0, 100),
        animationSpec = tween(durationMillis = 450, easing = FastOutSlowInEasing),
        label = "orbital_pct"
    )

    val infiniteTransition = rememberInfiniteTransition(label = "orbital_spin")
    val primaryAngle by infiniteTransition.animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 5200, easing = LinearEasing),
            repeatMode = RepeatMode.Restart
        ),
        label = "primary_angle"
    )
    val counterAngle by infiniteTransition.animateFloat(
        initialValue = 360f,
        targetValue = 0f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 7400, easing = LinearEasing),
            repeatMode = RepeatMode.Restart
        ),
        label = "counter_angle"
    )
    val pulse by infiniteTransition.animateFloat(
        initialValue = 0.88f,
        targetValue = 1.08f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 1500, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Reverse
        ),
        label = "core_pulse"
    )

    val ringColors = listOf(
        CyanAccent,
        CyanBright,
        GoldAccent,
        GoldBright,
        EmeraldAccent
    )

    Box(
        modifier = modifier.size(228.dp),
        contentAlignment = Alignment.Center
    ) {
        Canvas(modifier = Modifier.fillMaxSize()) {
            val center = Offset(size.width / 2f, size.height / 2f)
            val maxRadius = size.minDimension / 2f - 10.dp.toPx()

            // Central soft volumetric glow
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(
                        CyanAccent.copy(alpha = 0.24f * pulse),
                        GoldAccent.copy(alpha = 0.10f),
                        Color.Transparent
                    ),
                    center = center,
                    radius = maxRadius * 0.92f
                ),
                radius = maxRadius * 0.92f,
                center = center
            )

            // 5 concentric 3D-tilted orbital rings
            for (i in 0 until 5) {
                val radius = maxRadius * (0.48f + i * 0.125f)
                val isLit = i < activeRingCount
                val ringColor = ringColors[i]
                val baseAlpha = if (isLit) 0.90f else 0.18f
                val strokeW = if (isLit) 3.2.dp.toPx() else 1.6.dp.toPx()
                val tiltDeg = when (i) {
                    0 -> 24f
                    1 -> -32f
                    2 -> 14f
                    3 -> -18f
                    else -> 0f
                }
                val spin = if (i % 2 == 0) primaryAngle + i * 42f else counterAngle - i * 35f

                withTransform({
                    rotate(degrees = tiltDeg, pivot = center)
                    if (i < 4) {
                        scale(scaleX = 1f, scaleY = 0.72f + (i * 0.06f), pivot = center)
                    }
                }) {
                    // Track circle
                    drawCircle(
                        color = ringColor.copy(alpha = baseAlpha * 0.28f),
                        radius = radius,
                        center = center,
                        style = Stroke(width = strokeW * 0.65f)
                    )

                    // Active sweeping arc
                    val sweep = if (isLit) 250f else 75f
                    drawArc(
                        brush = Brush.sweepGradient(
                            colors = listOf(
                                Color.Transparent,
                                ringColor.copy(alpha = baseAlpha * 0.4f),
                                ringColor.copy(alpha = baseAlpha)
                            ),
                            center = center
                        ),
                        startAngle = spin,
                        sweepAngle = sweep,
                        useCenter = false,
                        topLeft = Offset(center.x - radius, center.y - radius),
                        size = Size(radius * 2f, radius * 2f),
                        style = Stroke(width = strokeW, cap = StrokeCap.Round)
                    )

                    // Orbiting bright energy node on lit rings
                    if (isLit) {
                        val nodeRad = ((spin + sweep) * PI / 180.0)
                        val nx = center.x + (radius * cos(nodeRad)).toFloat()
                        val ny = center.y + (radius * sin(nodeRad)).toFloat()
                        drawCircle(
                            color = ringColor.copy(alpha = 0.4f),
                            radius = 6.5.dp.toPx(),
                            center = Offset(nx, ny)
                        )
                        drawCircle(
                            color = Color.White,
                            radius = 2.8.dp.toPx(),
                            center = Offset(nx, ny)
                        )
                    }
                }
            }

            // Outer progress sweep ring
            drawArc(
                brush = Brush.sweepGradient(
                    colors = listOf(CyanAccent, GoldAccent, EmeraldAccent, CyanAccent),
                    center = center
                ),
                startAngle = -90f,
                sweepAngle = (animatedPercent / 100f) * 360f,
                useCenter = false,
                topLeft = Offset(center.x - maxRadius, center.y - maxRadius),
                size = Size(maxRadius * 2f, maxRadius * 2f),
                style = Stroke(width = 4.dp.toPx(), cap = StrokeCap.Round)
            )
        }

        // Center animated percentage readout
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                text = "${PersianNormalizer.toPersianDigits(animatedPercent.toString())}٪",
                style = MaterialTheme.typography.displaySmall,
                color = TextPrimary,
                fontWeight = FontWeight.ExtraBold
            )
            Text(
                text = if (etaSeconds > 0) {
                    "حدود ${PersianNormalizer.toPersianDigits(etaSeconds.toString())} ثانیه"
                } else {
                    "تکمیل شد"
                },
                style = MaterialTheme.typography.labelMedium,
                color = if (etaSeconds > 0) CyanBright else EmeraldAccent
            )
            Text(
                text = "اسکن موازی بازار",
                style = MaterialTheme.typography.labelSmall,
                color = TextMuted
            )
        }
    }
}
