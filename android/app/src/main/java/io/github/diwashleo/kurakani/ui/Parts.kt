package io.github.diwashleo.kurakani.ui

import androidx.annotation.DrawableRes
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import io.github.diwashleo.kurakani.R

/** The distance between things, and from the edges. */
val SPACE = 16.dp

/** How far rows stay away from the edges of what they are in. A sheet has its own margin. */
private val LocalRowInset = staticCompositionLocalOf { SPACE }

/** Whether the user has chosen letters so large that not much fits next to each other. */
val largeLetters: Boolean
    @Composable get() = LocalDensity.current.fontScale > 1.2f

/** For a control next to its title, or as wide as the row if it is below it. */
@Composable
fun Modifier.controlWidth(normal: Dp): Modifier = if (largeLetters) fillMaxWidth() else width(normal)

@Composable
fun Page(
    title: String, modifier: Modifier = Modifier, scroll: ScrollState = rememberScrollState(),
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        modifier.fillMaxSize().verticalScroll(scroll).padding(horizontal = SPACE).padding(bottom = 32.dp),
        verticalArrangement = Arrangement.spacedBy(SPACE),
    ) {
        PageTitle(title)
        content()
    }
}

@Composable
fun PageTitle(title: String, modifier: Modifier = Modifier, top: Int = 24) {
    Text(
        title, modifier.padding(top = top.dp).semantics { heading() },
        style = MaterialTheme.typography.headlineMedium,
    )
}

/** Rows that belong together, on a rounded card with a small heading above it. */
@Composable
fun Section(heading: String?, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (heading != null) {
            Text(
                heading, Modifier.padding(start = SPACE, top = 8.dp).semantics { heading() },
                color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.titleSmall,
            )
        }
        Panel(content = content)
    }
}

@Composable
fun Panel(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Surface(modifier.fillMaxWidth(), MaterialTheme.shapes.large, MaterialTheme.colorScheme.surfaceContainerLow) {
        Column(content = content)
    }
}

/** What every row looks like: a title, one plain line under it, and the control on the right.
 * A wide control goes below if the user has chosen large letters. */
@Composable
fun SettingRow(
    title: String, line: String?, modifier: Modifier = Modifier, onClick: (() -> Unit)? = null,
    before: @Composable (() -> Unit)? = null, wide: Boolean = false, control: @Composable RowScope.() -> Unit = {},
) {
    val below = wide && largeLetters
    Row(
        modifier.fillMaxWidth()
            .then(if (onClick != null) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier)
            .heightIn(min = 64.dp).padding(horizontal = LocalRowInset.current, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(SPACE),
    ) {
        before?.invoke()
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (line != null) Dim(line)
            if (below) Row(Modifier.padding(top = 8.dp), content = control)
        }
        if (!below) control()
    }
}

@Composable
fun SwitchRow(title: String, line: String, on: Boolean, onChange: (Boolean) -> Unit) {
    SettingRow(title, line, Modifier.toggleable(on, role = Role.Switch, onValueChange = onChange)) {
        Switch(on, onCheckedChange = null)
    }
}

@Composable
fun RowDivider() = HorizontalDivider(
    Modifier.padding(horizontal = LocalRowInset.current), color = MaterialTheme.colorScheme.outlineVariant,
)

@Composable
fun Dim(text: String, modifier: Modifier = Modifier, textAlign: TextAlign? = null) {
    Text(
        text, modifier, color = MaterialTheme.colorScheme.onSurfaceVariant,
        style = MaterialTheme.typography.bodyMedium, textAlign = textAlign,
    )
}

/** On the right of a row that opens something. */
@Composable
fun Arrow() = SmallIcon(R.drawable.ic_next, MaterialTheme.colorScheme.onSurfaceVariant)

@Composable
fun SmallIcon(@DrawableRes icon: Int, color: Color, modifier: Modifier = Modifier) =
    Icon(painterResource(icon), contentDescription = null, modifier.size(20.dp), tint = color)

/** The most important thing to do on a page. Only one of them is there at a time. */
@Composable
fun MainButton(text: String, modifier: Modifier = Modifier, enabled: Boolean = true, onClick: () -> Unit) {
    Button(
        onClick, modifier.heightIn(min = 48.dp), enabled,
        colors = ButtonDefaults.buttonColors(containerColor = accents.red, contentColor = accents.onRed),
    ) { Text(text) }
}

@Composable
fun QuietButton(text: String, modifier: Modifier = Modifier, enabled: Boolean = true, onClick: () -> Unit) {
    FilledTonalButton(onClick, modifier.heightIn(min = 48.dp), enabled) { Text(text) }
}

/** Text with a good or a bad message, and the sign for it. */
@Composable
fun Result(text: String, good: Boolean) {
    val color = if (good) accents.good else accents.problem
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        SmallIcon(if (good) R.drawable.ic_setup else R.drawable.ic_problem, color)
        Text(text, color = color, style = MaterialTheme.typography.bodyMedium)
    }
}

/** Comes up from the bottom, to change one thing without leaving the page. */
@OptIn(ExperimentalMaterial3Api::class)
@Suppress("DEPRECATION") // of rememberModalBottomSheetState, whose successor is still changing
@Composable
fun Sheet(title: String, onClose: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    ModalBottomSheet(
        onClose, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = MaterialTheme.colorScheme.surfaceContainerLow,
    ) {
        Column(
            Modifier.fillMaxWidth().verticalScroll(rememberScrollState())
                .padding(horizontal = 24.dp).padding(bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(SPACE),
        ) {
            Text(title, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
            CompositionLocalProvider(LocalRowInset provides 0.dp) { content() }
        }
    }
}
