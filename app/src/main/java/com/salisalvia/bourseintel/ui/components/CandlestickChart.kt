package com.salisalvia.bourseintel.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.salisalvia.bourseintel.data.model.CandlePoint
import com.salisalvia.bourseintel.ui.theme.CyanAccent
import com.salisalvia.bourseintel.ui.theme.DeepNavyBg
import com.salisalvia.bourseintel.ui.theme.DividerSubtle
import com.salisalvia.bourseintel.ui.theme.EmeraldAccent
import com.salisalvia.bourseintel.ui.theme.GlassBorderSubtle
import com.salisalvia.bourseintel.ui.theme.GoldAccent
import com.salisalvia.bourseintel.ui.theme.RoseAccent
import com.salisalvia.bourseintel.ui.theme.TextMuted
import com.salisalvia.bourseintel.ui.theme.TextPrimary
import com.salisalvia.bourseintel.util.CurrencyFormatter
import com.salisalvia.bourseintel.util.CurrencyUnit
import kotlin.math.max
import kotlin.math.min

/**
 * Interactive Candlestick Chart with Support, Resistance/Target, and ATR Stop-Loss lines.
 * Supports touch/drag crosshair inspection to read exact OHLC candles in Toman or Rial.
 */
@Composable
fun InteractiveCandlestickChart(
    candles: List<CandlePoint>,
    supportRial: Long,
    resistanceRial: Long,
    stopLossRial: Long,
    unit: CurrencyUnit,
    modifier: Modifier = Modifier
) {
    if (candles.isEmpty()) return

    var selectedIndex by remember(candles) { mutableIntStateOf(candles.lastIndex) }
    val selected = candles[selectedIndex.coerceIn(0, candles.lastIndex)]

    val minPrice = remember(candles, stopLossRial, supportRial) {
        val cMin = candles.minOf { it.low }
        min(cMin, min(stopLossRial, supportRial)) * 0.985
    }
    val maxPrice = remember(candles, resistanceRial) {
        val cMax = candles.maxOf { it.high }
        max(cMax, resistanceRial) * 1.015
    }
    val maxVol = remember(candles) { candles.maxOf { it.volumeMillion }.coerceAtLeast(1.0) }

    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(DeepNavyBg.copy(alpha = 0.85f))
            .border(1.dp, GlassBorderSubtle, RoundedCornerShape(16.dp))
            .padding(12.dp)
    ) {
        // Selected candle inspection readout
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                text = "کندل #${selected.label} (لمس/کشیدن برای بررسی)",
                style = MaterialTheme.typography.labelSmall,
                color = TextMuted
            )
            Text(
                text = "پایانی: ${CurrencyFormatter.formatPrice(selected.close, unit)}",
                style = MaterialTheme.typography.labelMedium,
                color = if (selected.close >= selected.open) EmeraldAccent else RoseAccent,
                fontWeight = FontWeight.Bold
            )
        }
        Spacer(modifier = Modifier.height(6.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Text(
                text = "باز: ${CurrencyFormatter.formatPrice(selected.open, unit, showUnit = false)}",
                style = MaterialTheme.typography.labelSmall,
                color = TextPrimary
            )
            Text(
                text = "بیشترین: ${CurrencyFormatter.formatPrice(selected.high, unit, showUnit = false)}",
                style = MaterialTheme.typography.labelSmall,
                color = EmeraldAccent
            )
            Text(
                text = "کمترین: ${CurrencyFormatter.formatPrice(selected.low, unit, showUnit = false)}",
                style = MaterialTheme.typography.labelSmall,
                color = RoseAccent
            )
        }

        Spacer(modifier = Modifier.height(10.dp))

        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(210.dp)
                .pointerInput(candles) {
                    detectTapGestures { offset ->
                        val step = size.width.toFloat() / candles.size
                        selectedIndex = (offset.x / step).toInt().coerceIn(0, candles.lastIndex)
                    }
                }
                .pointerInput(candles) {
                    detectHorizontalDragGestures { change, _ ->
                        change.consume()
                        val step = size.width.toFloat() / candles.size
                        selectedIndex = (change.position.x / step).toInt().coerceIn(0, candles.lastIndex)
                    }
                }
        ) {
            Canvas(modifier = Modifier.matchParentSize()) {
                val chartHeight = size.height * 0.78f
                val volTop = size.height * 0.82f
                val volHeight = size.height * 0.18f
                val range = (maxPrice - minPrice).coerceAtLeast(1.0)

                fun priceToY(price: Double): Float {
                    return ((maxPrice - price) / range * chartHeight).toFloat()
                        .coerceIn(4f, chartHeight - 4f)
                }

                // Subtle horizontal grid lines
                for (g in 0..3) {
                    val y = chartHeight * (g / 3f)
                    drawLine(
                        color = DividerSubtle.copy(alpha = 0.7f),
                        start = Offset(0f, y),
                        end = Offset(size.width, y),
                        strokeWidth = 1.dp.toPx()
                    )
                }

                val dashEffect = PathEffect.dashPathEffect(floatArrayOf(12f, 8f), 0f)

                // Resistance / Target line
                val resY = priceToY(resistanceRial.toDouble())
                drawLine(
                    color = GoldAccent.copy(alpha = 0.85f),
                    start = Offset(0f, resY),
                    end = Offset(size.width, resY),
                    strokeWidth = 1.4.dp.toPx(),
                    pathEffect = dashEffect
                )

                // Support line
                val supY = priceToY(supportRial.toDouble())
                drawLine(
                    color = CyanAccent.copy(alpha = 0.85f),
                    start = Offset(0f, supY),
                    end = Offset(size.width, supY),
                    strokeWidth = 1.4.dp.toPx(),
                    pathEffect = dashEffect
                )

                // ATR Stop Loss line
                val slY = priceToY(stopLossRial.toDouble())
                drawLine(
                    color = RoseAccent.copy(alpha = 0.90f),
                    start = Offset(0f, slY),
                    end = Offset(size.width, slY),
                    strokeWidth = 1.6.dp.toPx(),
                    pathEffect = dashEffect
                )

                val stepWidth = size.width / candles.size
                val bodyWidth = (stepWidth * 0.62f).coerceAtLeast(3.dp.toPx())

                candles.forEachIndexed { idx, c ->
                    val cx = idx * stepWidth + stepWidth / 2f
                    val bullish = c.close >= c.open
                    val color = if (bullish) EmeraldAccent else RoseAccent

                    // Crosshair highlight for selected candle
                    if (idx == selectedIndex) {
                        drawLine(
                            color = Color.White.copy(alpha = 0.35f),
                            start = Offset(cx, 0f),
                            end = Offset(cx, size.height),
                            strokeWidth = 1.dp.toPx()
                        )
                    }

                    // High-Low Wick
                    drawLine(
                        color = color,
                        start = Offset(cx, priceToY(c.high.toDouble())),
                        end = Offset(cx, priceToY(c.low.toDouble())),
                        strokeWidth = 1.6.dp.toPx()
                    )

                    // Open-Close Body
                    val topY = priceToY(max(c.open, c.close).toDouble())
                    val botY = priceToY(min(c.open, c.close).toDouble())
                    drawRect(
                        color = color,
                        topLeft = Offset(cx - bodyWidth / 2f, topY),
                        size = Size(bodyWidth, max(botY - topY, 2.dp.toPx()))
                    )

                    // Volume bar
                    val barH = ((c.volumeMillion / maxVol) * volHeight).toFloat().coerceAtLeast(2f)
                    drawRect(
                        color = color.copy(alpha = 0.35f),
                        topLeft = Offset(cx - bodyWidth / 2f, volTop + volHeight - barH),
                        size = Size(bodyWidth, barH)
                    )
                }
            }
        }

        Spacer(modifier = Modifier.height(8.dp))

        // Price Line Legend
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            ChartLegendItem(
                label = "مقاومت: ${CurrencyFormatter.formatPrice(resistanceRial, unit, false)}",
                color = GoldAccent
            )
            ChartLegendItem(
                label = "حمایت: ${CurrencyFormatter.formatPrice(supportRial, unit, false)}",
                color = CyanAccent
            )
            ChartLegendItem(
                label = "حد ضرر: ${CurrencyFormatter.formatPrice(stopLossRial, unit, false)}",
                color = RoseAccent
            )
        }
    }
}

@Composable
private fun ChartLegendItem(label: String, color: Color) {
    Text(
        text = "● $label",
        style = MaterialTheme.typography.labelSmall,
        color = color,
        fontWeight = FontWeight.SemiBold
    )
}
