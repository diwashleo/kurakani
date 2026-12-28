package io.github.diwashleo.kurakani.ui

import android.content.Context
import android.text.format.DateFormat
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.diwashleo.kurakani.BuildConfig
import io.github.diwashleo.kurakani.KurakaniApp
import io.github.diwashleo.kurakani.R
import io.github.diwashleo.kurakani.bubble.Bubble
import io.github.diwashleo.kurakani.bubble.BubbleView
import io.github.diwashleo.kurakani.bubble.Levels
import io.github.diwashleo.kurakani.bubble.SoundBars
import io.github.diwashleo.kurakani.data.Language
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.Settings
import io.github.diwashleo.kurakani.data.Updates
import io.github.diwashleo.kurakani.speech.SpeechException
import io.github.diwashleo.kurakani.watch.Report
import io.github.diwashleo.kurakani.watch.safely
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Date

/** What is known about a newer version. */
sealed interface UpdateState {
    data object NotAsked : UpdateState
    data object Looking : UpdateState
    data object Newest : UpdateState
    data class Found(val version: String, val page: String) : UpdateState
    data class Failed(val why: String) : UpdateState
}

@Composable
fun SettingsPage(app: KurakaniApp, modifier: Modifier, toKeys: Boolean, onKeysShown: () -> Unit) {
    val keysAt = remember { BringIntoViewRequester() }
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val scroll = rememberScrollState()
    val settings by app.settings.all.collectAsStateWithLifecycle()
    val keys by app.keys.saved.collectAsStateWithLifecycle()
    var key by rememberSaveable { mutableStateOf<Service?>(null) }
    var dictionary by rememberSaveable { mutableStateOf(false) }
    var privacy by rememberSaveable { mutableStateOf(false) }
    var update by remember { mutableStateOf<UpdateState>(UpdateState.NotAsked) }

    // A message about a key leads to the keys.
    LaunchedEffect(toKeys) {
        if (!toKeys) return@LaunchedEffect
        dictionary = false
        withFrameNanos {} // until the page is there
        keysAt.bringIntoView()
        onKeysShown()
    }
    if (dictionary) {
        DictionaryPage(app, modifier) { dictionary = false }
        return
    }
    SettingsScreen(
        settings, Service.entries.associateWith { KeyState.of(it, keys, settings) }, pausedUntil(context, settings), update,
        BuildConfig.VERSION_NAME, modifier, scroll, keysAt,
        onChange = app.settings::change,
        onKey = { key = it },
        onDictionary = { dictionary = true },
        onPrivacy = { privacy = true },
        onReport = {
            scope.launch {
                val report = withContext(Dispatchers.IO) { Report.write(context) }
                safely("sending the report") { Report.share(context, report) }
            }
        },
        onUpdate = {
            val found = update
            if (found is UpdateState.Found) {
                Access.openWeb(context, found.page)
            } else if (found != UpdateState.Looking) {
                update = UpdateState.Looking
                scope.launch {
                    update = withContext(Dispatchers.IO) {
                        try {
                            Updates.look(BuildConfig.VERSION_NAME)?.let { UpdateState.Found(it.version, it.page) }
                                ?: UpdateState.Newest
                        } catch (error: SpeechException) {
                            UpdateState.Failed(error.message!!)
                        }
                    }
                }
            }
        },
    )
    key?.let { KeySheet(app, it) { key = null } }
    if (privacy) PrivacySheet { privacy = false }
}

/** The time of day when the bubble comes back, or null if it is not paused. */
@Composable
fun pausedUntil(context: Context, settings: Settings): String? {
    var left by remember(settings.pausedUntil) { mutableStateOf(settings.pauseLeft()) }
    LaunchedEffect(settings.pausedUntil) {
        while (left > 0) {
            delay(left.coerceAtMost(5000))
            left = settings.pauseLeft()
        }
    }
    return if (left > 0) DateFormat.getTimeFormat(context).format(Date(settings.pausedUntil)) else null
}

@Composable
fun SettingsScreen(
    settings: Settings, keys: Map<Service, KeyState>, pausedUntil: String?, update: UpdateState, version: String,
    modifier: Modifier = Modifier, scroll: ScrollState = rememberScrollState(),
    keysAt: BringIntoViewRequester = remember { BringIntoViewRequester() },
    onChange: ((Settings) -> Settings) -> Unit = {}, onKey: (Service) -> Unit = {}, onDictionary: () -> Unit = {},
    onPrivacy: () -> Unit = {}, onReport: () -> Unit = {}, onUpdate: () -> Unit = {},
) {
    Page("Settings", modifier, scroll) {
        Section("Writing") {
            SettingRow("Nepali text", "How it is written", wide = true) {
                Styles(settings.romanized) { romanized -> onChange { it.copy(romanized = romanized) } }
            }
            Example {
                Dim("You will get")
                Text(
                    if (settings.romanized) "bholi office ma meeting cha" else "भोलि office मा meeting छ",
                    style = MaterialTheme.typography.titleMedium,
                )
            }
            RowDivider()
            SwitchRow("Clean up my text", "Fixes commas and removes \"um\"", settings.cleanUp) { on ->
                onChange { it.copy(cleanUp = on) }
            }
            RowDivider()
            SwitchRow("I only speak English", "Turn it on if you never speak Nepali", settings.language == Language.ENGLISH) { on ->
                onChange { it.copy(language = if (on) Language.ENGLISH else Language.AUTOMATIC) }
            }
        }
        Section("Bubble") {
            SettingRow("Size", "Drag to change it", wide = true) {
                Slider(
                    settings.bubbleSize, { size -> onChange { it.copy(bubbleSize = size) } },
                    Modifier.controlWidth(168.dp).semantics { contentDescription = "Size of the bubble" },
                    valueRange = SMALLEST..LARGEST, steps = 7,
                )
            }
            Example { BubblePreview(settings.bubbleSize) }
            RowDivider()
            SwitchRow(
                "Pause bubble for 1 hour",
                if (pausedUntil == null) "Hides it, and brings it back by itself" else "It comes back at $pausedUntil",
                pausedUntil != null,
            ) { on -> onChange { it.copy(pausedUntil = if (on) System.currentTimeMillis() + Settings.PAUSE_MS else 0) } }
        }
        Section("Keys", Modifier.bringIntoViewRequester(keysAt)) {
            KeyRow(Service.ELEVENLABS, "Needed for Nepali", keys, onKey)
            RowDivider()
            KeyRow(Service.GROQ, "Optional: faster English and cleanup", keys, onKey)
        }
        Section("Dictionary") {
            SettingRow("Your words", "Names that come out wrong", onClick = onDictionary) {
                val count = settings.dictionary.size
                Status(if (count == 1) "1 word" else "$count words", null, MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Section("About") {
            SettingRow("Version", version)
            RowDivider()
            UpdateRow(update, onUpdate)
            RowDivider()
            SettingRow("Privacy", "Where your voice and your words go", onClick = onPrivacy) { Arrow() }
            RowDivider()
            SettingRow("Send diagnostic report", "Shows why the bubble stops. Has none of your words or keys.", onClick = onReport) { Arrow() }
        }
    }
}

@Composable
private fun Styles(romanized: Boolean, onChoose: (Boolean) -> Unit) {
    SingleChoiceSegmentedButtonRow(Modifier.controlWidth(204.dp)) {
        listOf("Romanized" to true, "नेपाली" to false).forEachIndexed { i, (name, value) ->
            SegmentedButton(
                romanized == value, { onChoose(value) }, SegmentedButtonDefaults.itemShape(i, 2),
                Modifier.height(48.dp), icon = {},
                colors = SegmentedButtonDefaults.colors(
                    activeContainerColor = MaterialTheme.colorScheme.primary,
                    activeContentColor = MaterialTheme.colorScheme.onPrimary,
                ),
            ) { Text(name, maxLines = 1, softWrap = false) }
        }
    }
}

/** Shows what a setting does, below its row. */
@Composable
private fun Example(content: @Composable () -> Unit) {
    Box(
        Modifier.padding(horizontal = SPACE).padding(bottom = SPACE).fillMaxWidth()
            .background(MaterialTheme.colorScheme.surfaceContainerHigh, MaterialTheme.shapes.medium).padding(SPACE),
    ) {
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(2.dp)) { content() }
    }
}

private const val SMALLEST = 0.8f
private const val LARGEST = 1.6f

/** The bubble itself, in the size it will have. */
@Composable
private fun BubblePreview(size: Float) {
    val density = LocalDensity.current.density
    fun height(size: Float) = (SoundBars.HEIGHT * Bubble.SCALE * size).dp
    Box(Modifier.fillMaxWidth().height(height(LARGEST)), contentAlignment = Alignment.Center) {
        AndroidView(
            factory = { context ->
                BubbleView(context, Levels()).apply {
                    isClickable = false
                    importantForAccessibility = android.view.View.IMPORTANT_FOR_ACCESSIBILITY_NO
                }
            },
            modifier = Modifier.size(height(size)),
            update = {
                it.unit = density * Bubble.SCALE * size
                it.invalidate()
            },
        )
    }
}

@Composable
private fun KeyRow(service: Service, line: String, keys: Map<Service, KeyState>, onKey: (Service) -> Unit) {
    SettingRow(service.title, line, onClick = { onKey(service) }, wide = true) { KeyStatus(keys.getValue(service)) }
}

/** On the right of a row that opens something, with what there is now. */
@Composable
fun Status(text: String, icon: Int?, color: androidx.compose.ui.graphics.Color) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        if (icon != null) SmallIcon(icon, color)
        Text(text, color = color, style = MaterialTheme.typography.labelLarge)
        Arrow()
    }
}

@Composable
private fun UpdateRow(update: UpdateState, onClick: () -> Unit) {
    val found = update as? UpdateState.Found
    SettingRow(
        if (found == null) "Check for updates" else "Get the new version",
        when (update) {
            UpdateState.NotAsked -> "See if there is a newer version"
            UpdateState.Looking -> "Looking..."
            UpdateState.Newest -> "You have the newest version"
            is UpdateState.Found -> "${update.version} is ready to download"
            is UpdateState.Failed -> update.why
        },
        onClick = onClick,
    ) {
        when (update) {
            UpdateState.Looking -> CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
            UpdateState.Newest -> SmallIcon(R.drawable.ic_setup, accents.good)
            else -> Arrow()
        }
    }
}

@Composable
fun PrivacySheet(onClose: () -> Unit) {
    Sheet("Privacy", onClose) {
        for ((title, text) in listOf(
            "Your voice" to "It goes straight from your phone to ElevenLabs or Groq, with your own key. Kurakani has no server, and never saves your voice.",
            "Your words" to "English text goes to Groq to be cleaned up, if you have a Groq key. Nepali text is never sent there.",
            "Your screen" to "Kurakani does not collect what is on your screen or what you type. The bubble stays away from password fields, and from the banking and payment apps that it knows.",
            "Your keys" to "They are encrypted and stay on this phone.",
            "Diagnostic report" to "Kurakani notes on this phone when it starts, stops or fails, but never what you say or type, or which apps you use. The notes only leave your phone if you send the report.",
            "Updates" to "When you check for updates, Kurakani asks GitHub for the list of versions. Nothing about you is sent.",
        )) {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(title, style = MaterialTheme.typography.titleSmall)
                Dim(text)
            }
        }
    }
}
