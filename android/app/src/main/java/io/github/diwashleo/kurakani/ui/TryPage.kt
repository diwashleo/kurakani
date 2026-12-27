package io.github.diwashleo.kurakani.ui

import android.content.ClipData
import android.content.ClipboardManager
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameMillis
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.diwashleo.kurakani.KurakaniApp
import io.github.diwashleo.kurakani.R
import io.github.diwashleo.kurakani.audio.Dictation
import io.github.diwashleo.kurakani.audio.Message
import io.github.diwashleo.kurakani.bubble.Inserter
import io.github.diwashleo.kurakani.bubble.SoundBars
import kotlinx.coroutines.delay

/** The dictation of this page. It needs only the microphone, not the bubble. */
object TryClient : Dictation.Client {
    var field by mutableStateOf(TextFieldValue())
    var message by mutableStateOf<Message?>(null)

    fun toggle(app: KurakaniApp) {
        if (app.dictation.owner !== this) {
            message = null
            app.dictation.start(this)
        } else if (app.dictation.state.value == Dictation.State.LISTENING) {
            app.dictation.finish()
        }
    }

    fun stop(app: KurakaniApp) {
        if (app.dictation.owner === this) app.dictation.cancel()
    }

    override fun onText(text: String) {
        val at = field.selection.max
        val added = Inserter.spaced(field.text.substring(0, at), text)
        field = TextFieldValue(field.text.replaceRange(at, at, added), TextRange(at + added.length))
    }

    override fun onMessage(message: Message) {
        this.message = message
    }
}

@Composable
fun TryPage(app: KurakaniApp, modifier: Modifier, onPage: (Message.Page) -> Unit) {
    val context = LocalContext.current
    val state by app.dictation.state.collectAsStateWithLifecycle()
    // Read in any case, or Compose does not notice when it changes.
    val now = state
    val mine = if (app.dictation.owner === TryClient) now else Dictation.State.IDLE
    TryScreen(
        mine, TryClient.field, TryClient.message, modifier,
        onField = { TryClient.field = it },
        onSpeak = { TryClient.toggle(app) },
        onCopy = {
            context.getSystemService(ClipboardManager::class.java)
                .setPrimaryClip(ClipData.newPlainText("Kurakani", TryClient.field.text))
        },
        onClear = {
            TryClient.field = TextFieldValue()
            TryClient.message = null
        },
        onPage = onPage,
    ) { MovingBars(app, mine) }
}

@Composable
fun TryScreen(
    state: Dictation.State, field: TextFieldValue, message: Message?, modifier: Modifier = Modifier,
    onField: (TextFieldValue) -> Unit = {}, onSpeak: () -> Unit = {}, onCopy: () -> Unit = {}, onClear: () -> Unit = {},
    onPage: (Message.Page) -> Unit = {}, bars: @Composable () -> Unit,
) {
    BoxWithConstraints(modifier.fillMaxSize()) {
        val small = maxHeight < 460.dp // while the keyboard is open
        Column(
            Modifier.fillMaxSize().padding(horizontal = SPACE).padding(bottom = if (small) 8.dp else 24.dp),
            Arrangement.spacedBy(if (small) 8.dp else SPACE), Alignment.CenterHorizontally,
        ) {
            if (!small) PageTitle("Try it", Modifier.fillMaxWidth())
            TextArea(field, onField, onCopy, onClear, Modifier.weight(1f).padding(top = if (small) 8.dp else 0.dp))
            if (message != null) MessageCard(message, onPage)
            SpeakButton(state, if (small) 72.dp else 128.dp, onSpeak, bars)
            if (!small) {
                Dim(
                    when (state) {
                        Dictation.State.IDLE -> "Tap and speak Nepali or English"
                        Dictation.State.LISTENING -> "Listening. Tap again when you are done"
                        Dictation.State.PROCESSING -> "Writing your words..."
                    },
                    Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                )
            }
        }
    }
}

@Composable
private fun TextArea(
    field: TextFieldValue, onField: (TextFieldValue) -> Unit, onCopy: () -> Unit, onClear: () -> Unit, modifier: Modifier,
) {
    val clear = Color.Transparent
    var copied by remember { mutableStateOf(false) }
    LaunchedEffect(copied) {
        if (copied) {
            delay(2000)
            copied = false
        }
    }
    Panel(modifier) {
        TextField(
            field, onField, Modifier.fillMaxWidth().weight(1f),
            placeholder = { Text("Your words appear here", style = MaterialTheme.typography.bodyLarge) },
            textStyle = MaterialTheme.typography.bodyLarge,
            colors = TextFieldDefaults.colors(
                focusedContainerColor = clear, unfocusedContainerColor = clear,
                focusedIndicatorColor = clear, unfocusedIndicatorColor = clear,
            ),
        )
        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp), Arrangement.End) {
            val some = field.text.isNotEmpty()
            TextButton(onClear, Modifier.heightIn(min = 48.dp), enabled = some) { Text("Clear") }
            TextButton({
                onCopy()
                copied = true
            }, Modifier.heightIn(min = 48.dp), enabled = some) { Text(if (copied && some) "Copied" else "Copy") }
        }
    }
}

@Composable
private fun MessageCard(message: Message, onPage: (Message.Page) -> Unit) {
    Panel {
        Row(
            Modifier.padding(start = SPACE, end = 8.dp).heightIn(min = 56.dp), Arrangement.spacedBy(8.dp),
            Alignment.CenterVertically,
        ) {
            SmallIcon(R.drawable.ic_problem, accents.problem)
            Text(message.text, Modifier.weight(1f).padding(vertical = 8.dp), style = MaterialTheme.typography.bodyMedium)
            message.page?.let { page -> TextButton({ onPage(page) }) { Text("Open ${page.title}") } }
        }
    }
}

/** Red with a microphone. While it listens it is dark with a red ring, and shows the bars of
 * the bubble. */
@Composable
private fun SpeakButton(state: Dictation.State, size: Dp, onClick: () -> Unit, bars: @Composable () -> Unit) {
    val idle = state == Dictation.State.IDLE
    val name = when (state) {
        Dictation.State.IDLE -> "Speak"
        Dictation.State.LISTENING -> "Stop"
        Dictation.State.PROCESSING -> "Working"
    }
    Surface(
        onClick,
        Modifier.size(size).semantics {
            contentDescription = name
            role = Role.Button
        }.then(if (state == Dictation.State.LISTENING) Modifier.border(4.dp, Color(SoundBars.NEWEST_BAR), CircleShape) else Modifier),
        shape = CircleShape, color = if (idle) accents.red else Color(SoundBars.BACKGROUND),
    ) {
        Box(contentAlignment = Alignment.Center) {
            if (idle) {
                Icon(painterResource(R.drawable.ic_mic), contentDescription = null, Modifier.size(size * 0.4f), tint = accents.onRed)
            } else {
                Box(Modifier.size(size * 0.6f)) { bars() }
            }
        }
    }
}

@Composable
private fun MovingBars(app: KurakaniApp, state: Dictation.State) {
    var now by remember { mutableLongStateOf(0L) }
    var since by remember { mutableLongStateOf(0L) }
    var voice by remember { mutableStateOf(List(SoundBars.COUNT) { 0.0 }) }
    LaunchedEffect(state) {
        since = 0
        while (true) withFrameMillis {
            if (since == 0L) since = it
            now = it
            if (state == Dictation.State.LISTENING) voice = app.dictation.levels.voice()
        }
    }
    val listening = state == Dictation.State.LISTENING
    Bars(if (listening) voice else SoundBars.settle(voice, (now - since) / 1000.0), listening)
}

/** The newest bars of the bubble, as wide as there is room. */
@Composable
fun Bars(reaches: List<Double>, listening: Boolean) {
    Canvas(Modifier.fillMaxSize()) {
        val bars = SoundBars.bars(reaches, listening).takeLast(SHOWN)
        val left = bars.first().x - bars.first().width / 2
        val unit = size.width / (bars.last().x + bars.last().width / 2 - left)
        for (bar in bars) {
            val width = bar.width * unit
            val height = (bar.bottom - bar.top) * unit
            drawRoundRect(
                Color(bar.color), Offset(((bar.x - left) * unit - width / 2).toFloat(), ((size.height - height) / 2).toFloat()),
                Size(width.toFloat(), height.toFloat()), CornerRadius(width.toFloat() / 2),
            )
        }
    }
}

private const val SHOWN = 11
