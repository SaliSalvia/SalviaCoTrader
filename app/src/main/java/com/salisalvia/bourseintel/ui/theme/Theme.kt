package com.salisalvia.bourseintel.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.shape.RoundedCornerShape

private val BourseDarkColorScheme = darkColorScheme(
    primary = GoldAccent,
    onPrimary = DeepNavyBg,
    primaryContainer = GoldContainer,
    onPrimaryContainer = GoldBright,
    secondary = CyanAccent,
    onSecondary = DeepNavyBg,
    secondaryContainer = CyanContainer,
    onSecondaryContainer = CyanBright,
    tertiary = EmeraldAccent,
    onTertiary = DeepNavyBg,
    tertiaryContainer = EmeraldContainer,
    onTertiaryContainer = EmeraldBright,
    error = RoseAccent,
    onError = TextPrimary,
    errorContainer = RoseContainer,
    onErrorContainer = RoseBright,
    background = DeepNavyBg,
    onBackground = TextPrimary,
    surface = ElevatedSlate,
    onSurface = TextPrimary,
    surfaceVariant = GlassCardBg,
    onSurfaceVariant = TextSecondary,
    outline = GlassBorderSubtle,
    outlineVariant = DividerSubtle
)

val BourseShapes = Shapes(
    small = RoundedCornerShape(10.dp),
    medium = RoundedCornerShape(16.dp),
    large = RoundedCornerShape(22.dp),
    extraLarge = RoundedCornerShape(28.dp)
)

@Composable
fun BourseIntelligenceTheme(
    content: @Composable () -> Unit
) {
    CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl) {
        MaterialTheme(
            colorScheme = BourseDarkColorScheme,
            typography = BourseTypography,
            shapes = BourseShapes,
            content = content
        )
    }
}
