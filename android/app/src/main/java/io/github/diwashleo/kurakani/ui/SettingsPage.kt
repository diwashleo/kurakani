package io.github.diwashleo.kurakani.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.diwashleo.kurakani.BuildConfig
import io.github.diwashleo.kurakani.KurakaniApp
import io.github.diwashleo.kurakani.data.Language
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.speech.SpeechException
import io.github.diwashleo.kurakani.text.Dictionary
import io.github.diwashleo.kurakani.text.Entry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun SettingsPage(app: KurakaniApp, modifier: Modifier) {
    val settings by app.settings.all.collectAsStateWithLifecycle()
    Page("Settings", modifier) {
        KeyBlock(
            app, Service.ELEVENLABS,
            about = "For Nepali, and Nepali mixed with English. Your audio is sent to ElevenLabs. The free plan has a " +
                "limit and is for non-commercial use only.",
            steps = "Create a free account at elevenlabs.io, then an API key with access to Speech to Text.",
            page = "https://elevenlabs.io/app/developers/api-keys",
        )
        KeyBlock(
            app, Service.GROQ,
            about = "For English, and to clean up English text. Your audio and the English text are sent to Groq. " +
                "Nepali text is never sent there.",
            steps = "Create a free account at groq.com, then an API key.",
            page = "https://console.groq.com/keys",
        )

        Block("I speak") {
            Choice("Nepali and English", "Detected automatically, with ElevenLabs", settings.language == Language.AUTOMATIC) {
                app.settings.change { it.copy(language = Language.AUTOMATIC) }
            }
            Choice(
                "English only", "With Groq, or with ElevenLabs if you have no Groq key",
                settings.language == Language.ENGLISH,
            ) { app.settings.change { it.copy(language = Language.ENGLISH) } }
        }
        Block("Write Nepali as") {
            Choice("Romanized", "bholi meeting cha", settings.romanized) {
                app.settings.change { it.copy(romanized = true) }
            }
            Choice("Devanagari", "भोलि meeting छ", !settings.romanized) {
                app.settings.change { it.copy(romanized = false) }
            }
        }
        Block {
            Row(
                Modifier.fillMaxWidth().toggleable(settings.cleanUp, role = Role.Switch) { on ->
                    app.settings.change { it.copy(cleanUp = on) }
                },
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Column(Modifier.weight(1f)) {
                    Text("Clean up my text", style = MaterialTheme.typography.titleMedium)
                    Dim("Takes out um and uh, fixes punctuation, and keeps only what you meant when you correct yourself.")
                }
                Switch(settings.cleanUp, onCheckedChange = null)
            }
        }
        Block("Size of the bubble") {
            Slider(
                settings.bubbleSize, { size -> app.settings.change { it.copy(bubbleSize = size) } },
                valueRange = 0.8f..1.6f, steps = 7,
                modifier = Modifier.semantics { contentDescription = "Size of the bubble" },
            )
        }
        DictionaryBlock(settings.dictionary) { edit -> app.settings.change { it.copy(dictionary = edit(it.dictionary)) } }
        Block("Privacy") {
            Text("Your audio goes straight from your phone to ElevenLabs or Groq, with your own key. Kurakani has no server.")
            Text("Audio is never saved. Your keys are encrypted with the Android Keystore.")
            Text("Kurakani does not collect what is on your screen or what you type. The bubble stays away from password fields and from banking and payment apps that it knows.")
        }
        Dim("Kurakani ${BuildConfig.VERSION_NAME}")
    }
}

@Composable
private fun KeyBlock(app: KurakaniApp, service: Service, about: String, steps: String, page: String) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val saved by app.keys.saved.collectAsStateWithLifecycle()
    val there = service in saved
    // Not rememberSaveable: Android would write the key to a file.
    var typed by remember { mutableStateOf("") }
    var changing by remember { mutableStateOf(false) }
    var removing by remember { mutableStateOf(false) }
    var testing by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<Pair<String, Boolean>?>(null) } // text, whether it is good

    fun test() {
        testing = true
        result = "Checking the key..." to true
        scope.launch {
            result = withContext(Dispatchers.IO) {
                try {
                    val text = when (service) {
                        Service.ELEVENLABS -> app.speech.elevenLabs.test().let { "working" }
                        Service.GROQ -> app.speech.groq.test()
                    }
                    if (text.lines().all { it.endsWith("working") }) "The key works." to true else text to false
                } catch (error: SpeechException) {
                    error.message!! to false
                } catch (error: Exception) {
                    "Not working: ${error.javaClass.simpleName}" to false
                }
            }
            testing = false
        }
    }

    fun add() {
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
        changing = false
        test()
    }

    Block("${service.title} key") {
        Text(
            if (there) "✓ You have added a key" else "No key added yet",
            color = if (there) MaterialTheme.colorScheme.tertiary else MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Dim(about)
        if (!there || changing) {
            if (!there) {
                Text(steps)
                OutlinedButton({ Access.openWeb(context, page) }) { Text("Open the ${service.title} page") }
            }
            OutlinedTextField(
                typed, { typed = it }, Modifier.fillMaxWidth(), singleLine = true,
                label = { Text("Paste the key here") }, visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(::add, enabled = typed.isNotBlank()) { Text(if (there) "Save key" else "Add key") }
                if (changing) {
                    TextButton({
                        changing = false
                        typed = ""
                    }) { Text("Cancel") }
                }
            }
        } else {
            FilledTonalButton(::test, enabled = !testing) { Text("Test connection") }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TextButton({ changing = true }) { Text("Change key") }
                TextButton({ removing = true }) { Text("Remove key") }
            }
        }
        result?.let { (text, good) ->
            Text(text, color = if (good) MaterialTheme.colorScheme.tertiary else MaterialTheme.colorScheme.error)
        }
    }
    if (removing) {
        AlertDialog(
            onDismissRequest = { removing = false },
            title = { Text("Remove the ${service.title} key?") },
            text = { Text(if (service == Service.ELEVENLABS) "Without it, Kurakani does not understand Nepali." else "Without it, English goes to ElevenLabs, and is cleaned up by built-in rules.") },
            confirmButton = {
                TextButton({
                    app.keys.remove(service)
                    removing = false
                    result = null
                }) { Text("Remove key") }
            },
            dismissButton = { TextButton({ removing = false }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun DictionaryBlock(entries: List<Entry>, change: ((List<Entry>) -> List<Entry>) -> Unit) {
    // Which entry is being edited, or a blank one for a new one.
    var editing by remember { mutableStateOf<Entry?>(null) }
    Block("Dictionary") {
        Dim("Corrects words that come out wrong: names, brands, or \"cha\" as \"chha\".")
        entries.forEachIndexed { i, entry ->
            if (i > 0) HorizontalDivider()
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(entry.right)
                    Dim("instead of ${entry.wrong}")
                }
                TextButton({ editing = entry }) { Text("Edit") }
                TextButton(
                    { change { all -> all - entry } },
                    Modifier.semantics { contentDescription = "Delete ${entry.wrong}" },
                ) { Text("Delete") }
            }
        }
        FilledTonalButton({ editing = Entry("", "") }) { Text("Add a word") }
    }
    editing?.let { old ->
        EntryDialog(old, entries - old, onClose = { editing = null }) { new ->
            change { all -> if (old in all) all.map { if (it == old) new else it } else all + new }
            editing = null
        }
    }
}

@Composable
private fun EntryDialog(old: Entry, others: List<Entry>, onClose: () -> Unit, onSave: (Entry) -> Unit) {
    var wrong by remember { mutableStateOf(old.wrong) }
    var right by remember { mutableStateOf(old.right) }
    var problem by remember { mutableStateOf<String?>(null) }
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text(if (old.wrong.isEmpty()) "Add a word" else "Edit") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(wrong, { wrong = it }, label = { Text("When Kurakani writes") }, singleLine = true)
                OutlinedTextField(right, { right = it }, label = { Text("It should be") }, singleLine = true)
                problem?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = {
            Button({
                val new = Entry(wrong.trim(), right.trim())
                val same = others.firstOrNull { Dictionary.keyOf(it.wrong) == Dictionary.keyOf(new.wrong) }
                problem = when {
                    new.wrong.isEmpty() || new.right.isEmpty() -> "Please fill in both fields."
                    Dictionary.problemWith(new) != null -> "The first field needs at least one letter or number."
                    same != null -> "\"${same.wrong}\" is already in the dictionary."
                    else -> null
                }
                if (problem == null) onSave(new)
            }) { Text("Save") }
        },
        dismissButton = { TextButton(onClose) { Text("Cancel") } },
    )
}
