package io.github.diwashleo.kurakani.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val Ink = Color(0xFF17181C)
private val Paper = Color(0xFFF5F3EF)
private val Coral = Color(0xFFFF5A4F)

private val light = lightColorScheme(
    primary = Color(0xFFB3372E), onPrimary = Color.White,
    primaryContainer = Color(0xFFFFDAD6), onPrimaryContainer = Color(0xFF410002),
    secondary = Color(0xFF55524C), onSecondary = Color.White,
    secondaryContainer = Color(0xFFE4E0D8), onSecondaryContainer = Ink,
    tertiary = Color(0xFF1B7A3D), onTertiary = Color.White,
    background = Paper, onBackground = Ink, surface = Paper, onSurface = Ink,
    surfaceVariant = Color(0xFFE8E4DC), onSurfaceVariant = Color(0xFF55524C),
    surfaceContainerLowest = Color.White, surfaceContainerLow = Color(0xFFFBFAF7),
    surfaceContainer = Color(0xFFEDEAE4), surfaceContainerHigh = Color(0xFFE8E4DC),
    surfaceContainerHighest = Color(0xFFE2DED5),
    outline = Color(0xFF87837B), outlineVariant = Color(0xFFD3CFC6),
)

private val dark = darkColorScheme(
    primary = Coral, onPrimary = Ink,
    primaryContainer = Color(0xFF6B1F1A), onPrimaryContainer = Color(0xFFFFDAD6),
    secondary = Color(0xFFCBC7BF), onSecondary = Ink,
    secondaryContainer = Color(0xFF3A3B41), onSecondaryContainer = Paper,
    tertiary = Color(0xFF7BD598), onTertiary = Ink,
    background = Ink, onBackground = Paper, surface = Ink, onSurface = Paper,
    surfaceVariant = Color(0xFF2C2D33), onSurfaceVariant = Color(0xFFBDB9B1),
    surfaceContainerLowest = Color(0xFF101114), surfaceContainerLow = Color(0xFF212227),
    surfaceContainer = Color(0xFF25262B), surfaceContainerHigh = Color(0xFF2C2D33),
    surfaceContainerHighest = Color(0xFF36373E),
    outline = Color(0xFF8C8A86), outlineVariant = Color(0xFF45464D),
)

@Composable
fun KurakaniTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (isSystemInDarkTheme()) dark else light, content = content)
}
