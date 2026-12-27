package io.github.diwashleo.kurakani.ui

import android.content.ClipboardManager
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.diwashleo.kurakani.KurakaniApp
import io.github.diwashleo.kurakani.R
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.Settings
import io.github.diwashleo.kurakani.speech.Problem
import io.github.diwashleo.kurakani.speech.SpeechException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

enum class KeyState {
    CONNECTED, NOT_ADDED, NOT_WORKING;

    companion object {
        fun of(service: Service, saved: Set<Service>, settings: Settings): KeyState = when (service) {
            !in saved -> NOT_ADDED
            in settings.refusedKeys -> NOT_WORKING
            else -> CONNECTED
        }
    }
}

@Composable
fun KeyStatus(state: KeyState) = when (state) {
    KeyState.CONNECTED -> Status("Connected", R.drawable.ic_setup, accents.good)
    KeyState.NOT_ADDED -> Status("Not added", null, MaterialTheme.colorScheme.onSurfaceVariant)
    KeyState.NOT_WORKING -> Status("Not working", R.drawable.ic_problem, accents.problem)
}

/** What to say about each service. */
private class About(val what: String, val steps: String, val without: String, val page: String)

private fun aboutOf(service: Service) = when (service) {
    Service.ELEVENLABS -> About(
        "Understands Nepali, and Nepali mixed with English. The free plan has a limit and is for non-commercial use only.",
        "Create a free account, then a key with access to \"Speech to Text\". Copy it and come back.",
        "Without it, Kurakani does not understand Nepali.",
        "https://elevenlabs.io/app/developers/api-keys",
    )
    Service.GROQ -> About(
        "Makes English faster and cleans it up better. It never gets your Nepali text.",
        "Create a free account, then a key. Copy it and come back.",
        "Without it, ElevenLabs writes your English too, and Kurakani cleans it up with simple rules.",
        "https://console.groq.com/keys",
    )
}

@Composable
fun KeySheet(app: KurakaniApp, service: Service, onClose: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val saved by app.keys.saved.collectAsStateWithLifecycle()
    val settings by app.settings.all.collectAsStateWithLifecycle()
    // Not rememberSaveable: Android would write the key to a file.
    var typed by remember { mutableStateOf("") }
    var testing by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<Pair<String, Boolean>?>(null) } // text, whether it is good

    fun test() {
        testing = true
        result = null
        scope.launch {
            result = withContext(Dispatchers.IO) { test(app, service) }
            testing = false
        }
    }

    fun save() {
        val key = typed.trim()
        if (!service.looksRight(key)) {
            result = service.wrong to false
            return
        }
        try {
            app.keys.save(service, key)
        } catch (error: Exception) {
            result = "The key was not saved: ${error.javaClass.simpleName}" to false
            return
        }
        typed = ""
        app.remember(service, accepted = true) // until it turns out otherwise
        test()
    }

    Sheet("${service.title} key", onClose) {
        KeySheetContent(
            service, KeyState.of(service, saved, settings), typed, testing, result,
            onType = {
                typed = it
                result = null
            },
            onPaste = {
                val clip = context.getSystemService(ClipboardManager::class.java).primaryClip
                typed = clip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(context)?.toString()?.trim().orEmpty()
                result = if (typed.isEmpty()) "Nothing is copied yet. Copy the key first." to false else null
            },
            onSave = ::save,
            onTest = ::test,
            onRemove = {
                app.keys.remove(service)
                app.remember(service, accepted = true) // forgets that it did not work
                result = null
            },
            onOpen = { Access.openWeb(context, it) },
        )
    }
}

/** Blocks. What to tell the user, and whether it is good. */
private fun test(app: KurakaniApp, service: Service): Pair<String, Boolean> = try {
    val answer = when (service) {
        Service.ELEVENLABS -> "".also { app.speech.elevenLabs.test() }
        Service.GROQ -> app.speech.groq.test()
    }
    app.remember(service, accepted = true)
    if ("Update Kurakani" in answer) {
        "The key works, but this version of Kurakani is too old for ${service.title}. Please update it." to false
    } else {
        "The key works." to true
    }
} catch (error: SpeechException) {
    if (error.problem == Problem.KEY_REJECTED) app.remember(service, accepted = false)
    error.message!! to false
} catch (error: Exception) {
    "Not working: ${error.javaClass.simpleName}" to false
}

@Composable
fun KeySheetContent(
    service: Service, state: KeyState, typed: String, testing: Boolean, result: Pair<String, Boolean>?,
    asksToRemove: Boolean = false, onType: (String) -> Unit = {}, onPaste: () -> Unit = {}, onSave: () -> Unit = {},
    onTest: () -> Unit = {}, onRemove: () -> Unit = {}, onOpen: (String) -> Unit = {},
) {
    val about = aboutOf(service)
    var removing by remember { mutableStateOf(asksToRemove) }
    var changing by remember(state) { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(SPACE)) {
        Dim(about.what)
        if (removing && state != KeyState.NOT_ADDED) {
            Text("Remove this key? ${about.without}")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                QuietButton("Remove key") {
                    removing = false
                    onRemove()
                }
                TextButton({ removing = false }, Modifier.heightIn(min = 48.dp)) { Text("Keep it") }
            }
            return@Column
        }
        when {
            testing -> Dim("Testing the key...")
            result != null -> Result(result.first, result.second)
            state == KeyState.CONNECTED -> Result("Connected", true)
            state == KeyState.NOT_WORKING -> Result("${service.title} does not accept this key. Paste a new one.", false)
        }
        val entering = state != KeyState.CONNECTED || changing
        if (entering) {
            if (state == KeyState.NOT_ADDED) Text(about.steps)
            // Red leads to the next thing to do: first get a key, then save it.
            if (typed.isBlank()) MainButton("Get a free key", Modifier.fillMaxWidth()) { onOpen(about.page) }
            else QuietButton("Get a free key", Modifier.fillMaxWidth()) { onOpen(about.page) }
            OutlinedTextField(
                typed, onType, Modifier.fillMaxWidth(), singleLine = true, enabled = !testing,
                label = { Text("Your key") }, visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                trailingIcon = { TextButton(onPaste, enabled = !testing) { Text("Paste") } },
            )
            MainButton("Save and test", Modifier.fillMaxWidth(), enabled = typed.isNotBlank() && !testing, onClick = onSave)
        }
        if (state != KeyState.NOT_ADDED) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                QuietButton("Test", enabled = !testing, onClick = onTest)
                if (!entering) TextButton({ changing = true }, Modifier.heightIn(min = 48.dp)) { Text("Replace") }
                TextButton({ removing = true }, Modifier.heightIn(min = 48.dp)) { Text("Remove") }
            }
        }
    }
}
