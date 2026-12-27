package io.github.diwashleo.kurakani.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

private val Ink = Color(0xFF17181C)
private val Paper = Color(0xFFF5F3EF)

/** What the colours of Material have no place for. Red is only for the main action of a page
 * and while Kurakani listens, so "primary", which Material uses everywhere, is neutral. */
@Immutable
class Accents(
    val red: Color, val onRed: Color, val good: Color, val onGood: Color, val problem: Color,
    /** Behind the sound bars. */
    val bars: Color,
)

private val lightAccents = Accents(
    red = Color(0xFFB3372E), onRed = Color.White, good = Color(0xFF1B7A3D), onGood = Color.White,
    problem = Color(0xFF8A5100), bars = Ink,
)
private val darkAccents = Accents(
    red = Color(0xFFFF5A4F), onRed = Ink, good = Color(0xFF7BD598), onGood = Ink,
    problem = Color(0xFFFFB95C), bars = Color(0xFF2C2D33),
)

private val light = lightColorScheme(
    primary = Color(0xFF34353B), onPrimary = Color.White,
    primaryContainer = Color(0xFFE4E0D8), onPrimaryContainer = Ink,
    secondary = Color(0xFF55524C), onSecondary = Color.White,
    secondaryContainer = Color(0xFFE4E0D8), onSecondaryContainer = Ink,
    tertiary = lightAccents.good, onTertiary = lightAccents.onGood,
    error = lightAccents.problem, onError = Color.White,
    background = Paper, onBackground = Ink, surface = Paper, onSurface = Ink,
    surfaceVariant = Color(0xFFE8E4DC), onSurfaceVariant = Color(0xFF55524C), surfaceTint = Color.Transparent,
    surfaceContainerLowest = Color.White, surfaceContainerLow = Color.White,
    surfaceContainer = Color(0xFFEDEAE4), surfaceContainerHigh = Color(0xFFE8E4DC),
    surfaceContainerHighest = Color(0xFFE2DED5),
    inverseSurface = Ink, inverseOnSurface = Paper, inversePrimary = Paper,
    outline = Color(0xFF87837B), outlineVariant = Color(0xFFE2DED5),
)

private val dark = darkColorScheme(
    primary = Color(0xFFE4E0D8), onPrimary = Ink,
    primaryContainer = Color(0xFF3A3B41), onPrimaryContainer = Paper,
    secondary = Color(0xFFCBC7BF), onSecondary = Ink,
    secondaryContainer = Color(0xFF3A3B41), onSecondaryContainer = Paper,
    tertiary = darkAccents.good, onTertiary = darkAccents.onGood,
    error = darkAccents.problem, onError = Ink,
    background = Ink, onBackground = Paper, surface = Ink, onSurface = Paper,
    surfaceVariant = Color(0xFF2C2D33), onSurfaceVariant = Color(0xFFBDB9B1), surfaceTint = Color.Transparent,
    surfaceContainerLowest = Color(0xFF101114), surfaceContainerLow = Color(0xFF232429),
    surfaceContainer = Color(0xFF202126), surfaceContainerHigh = Color(0xFF2C2D33),
    surfaceContainerHighest = Color(0xFF36373E),
    inverseSurface = Paper, inverseOnSurface = Ink, inversePrimary = Ink,
    outline = Color(0xFF8C8A86), outlineVariant = Color(0xFF36373E),
)

private val shapes = Shapes(
    medium = RoundedCornerShape(16.dp), large = RoundedCornerShape(20.dp), extraLarge = RoundedCornerShape(28.dp),
)

private val LocalAccents = staticCompositionLocalOf { lightAccents }

val accents: Accents
    @Composable get() = LocalAccents.current

@Composable
fun KurakaniTheme(inTheDark: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    CompositionLocalProvider(LocalAccents provides if (inTheDark) darkAccents else lightAccents) {
        MaterialTheme(colorScheme = if (inTheDark) dark else light, shapes = shapes, content = content)
    }
}
