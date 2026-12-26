package io.github.diwashleo.kurakani.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.withFrameMillis
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.diwashleo.kurakani.KurakaniApp
import io.github.diwashleo.kurakani.audio.Dictation
import io.github.diwashleo.kurakani.audio.Message
import io.github.diwashleo.kurakani.bubble.Inserter
import io.github.diwashleo.kurakani.bubble.SoundBars

/** The dictation of this page. It needs only the microphone, not the bubble. */
object TryClient : Dictation.Client {
    var field by mutableStateOf(TextFieldValue())
    var message by mutableStateOf<Message?>(null)
    var mine by mutableStateOf(false)
        private set

    private var dictation: Dictation? = null

    fun toggle(app: KurakaniApp) {
        dictation = app.dictation
        if (!mine) {
            message = null
            mine = app.dictation.start(this)
        } else if (app.dictation.state.value == Dictation.State.LISTENING) {
            app.dictation.finish()
        }
    }

    fun stop(app: KurakaniApp) {
        if (mine && app.dictation.state.value == Dictation.State.LISTENING) {
            app.dictation.cancel()
            mine = false
        }
    }

    override fun onText(text: String) {
        mine = false
        val at = field.selection.max
        val added = Inserter.spaced(field.text.substring(0, at), text)
        field = TextFieldValue(field.text.replaceRange(at, at, added), TextRange(at + added.length))
    }

    override fun onMessage(message: Message) {
        if (dictation?.state?.value == Dictation.State.IDLE) mine = false // else the text still comes
        this.message = message
    }
}

@Composable
fun TryPage(app: KurakaniApp, modifier: Modifier, onPage: (Message.Page) -> Unit) {
    val state by app.dictation.state.collectAsStateWithLifecycle()
    Page("Try it", modifier) {
        Dim("Tap the button, say something in Nepali or English, and tap it again.")
        OutlinedTextField(
            TryClient.field, { TryClient.field = it }, Modifier.fillMaxWidth().height(180.dp),
            placeholder = { Text("Your words appear here") },
        )
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            SpeakButton(app, if (TryClient.mine) state else Dictation.State.IDLE)
            if (TryClient.field.text.isNotEmpty()) {
                TextButton({ TryClient.field = TextFieldValue() }) { Text("Clear") }
            }
        }
        TryClient.message?.let { message ->
            Block {
                Text(message.text)
                message.page?.let { page -> TextButton({ onPage(page) }) { Text("Open ${page.title}") } }
            }
        }
        Block("In other apps") {
            Text("1. Tap a text field, so that your keyboard opens.")
            Text("2. Tap the Kurakani bubble and speak. Tap it again to stop. Or hold it while you speak.")
            Text("3. The text appears at your cursor.")
            Dim("Is the bubble in the way? Drag it to another place. You can also try it with the field above.")
        }
    }
}

@Composable
private fun SpeakButton(app: KurakaniApp, state: Dictation.State) {
    Row(
        Modifier.clip(RoundedCornerShape(28.dp)).background(Color(SoundBars.BACKGROUND))
            .clickable(role = Role.Button) { TryClient.toggle(app) }
            .padding(horizontal = 18.dp).height(56.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        if (state != Dictation.State.IDLE) Bars(app, state)
        Text(
            when (state) {
                Dictation.State.IDLE -> "Speak"
                Dictation.State.LISTENING -> "Stop"
                Dictation.State.PROCESSING -> "Working"
            },
            color = Color(SoundBars.BAR), style = MaterialTheme.typography.titleMedium,
        )
    }
}

/** The same bars as in the bubble. */
@Composable
private fun Bars(app: KurakaniApp, state: Dictation.State) {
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
    Canvas(Modifier.size(SoundBars.WIDTH.dp, SoundBars.HEIGHT.dp)) {
        val listening = state == Dictation.State.LISTENING
        val reaches = if (listening) voice else SoundBars.settle(voice, (now - since) / 1000.0)
        for (bar in SoundBars.bars(reaches, listening)) {
            val width = bar.width.dp.toPx()
            drawRoundRect(
                Color(bar.color), Offset((bar.x - bar.width / 2).dp.toPx(), bar.top.dp.toPx()),
                Size(width, (bar.bottom - bar.top).dp.toPx()), CornerRadius(width / 2),
            )
        }
    }
}
