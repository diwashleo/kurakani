package io.github.diwashleo.kurakani.ui

import android.Manifest
import android.app.Activity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.activity.compose.LocalActivity
import io.github.diwashleo.kurakani.bubble.KurakaniService
import io.github.diwashleo.kurakani.kurakani
import kotlinx.coroutines.delay

private data class Status(
    val microphone: Boolean = false, val overlay: Boolean = false,
    val accessibility: Boolean = false, val battery: Boolean = false,
)

@Composable
fun SetupPage(modifier: Modifier, onKeys: () -> Unit, onTry: () -> Unit) {
    val context = LocalContext.current
    val app = context.kurakani
    var status by remember { mutableStateOf(Status()) }
    val lifecycle = LocalLifecycleOwner.current
    // The user changes these in the settings of Android, so look again and again.
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            while (true) {
                status = Status(
                    Access.microphone(context), Access.overlay(context),
                    Access.accessibility(context), Access.battery(context),
                )
                delay(700)
            }
        }
    }
    val running by KurakaniService.running.collectAsStateWithLifecycle()
    val keys by app.keys.saved.collectAsStateWithLifecycle()
    val settings by app.settings.all.collectAsStateWithLifecycle()
    var asking by rememberSaveable { mutableStateOf(false) }

    Page("Set up Kurakani", modifier) {
        val done = listOf(keys.isNotEmpty(), status.microphone, status.overlay, status.accessibility && running)
        if (done.all { it }) {
            Block {
                Text("Kurakani is ready.", style = MaterialTheme.typography.titleMedium)
                if (settings.dictated) {
                    Text("Open WhatsApp, Messenger or any app, tap a text field and tap the bubble.")
                    OutlinedButton(onTry, contentPadding = PaddingValues(horizontal = 14.dp, vertical = 4.dp)) {
                        Text("Try it again", style = MaterialTheme.typography.labelMedium)
                    }
                } else {
                    Dim("Tap a text field in any app. When the keyboard opens, tap the bubble and speak.")
                    Button(onTry) { Text("Try it here first") }
                }
            }
        } else {
            Dim("${done.count { it }} of ${done.size} steps done. Then you can speak instead of typing, in any app.")
        }

        Step(1, "Your key", done[0], "Kurakani needs a free ElevenLabs key for Nepali and English, or a free Groq key for English.") {
            StepButton(done[0], "Add a key", "Change keys", onKeys)
        }
        MicrophoneStep(status.microphone)
        Step(3, "Display over other apps", status.overlay, "This lets Kurakani show its small bubble above your keyboard.") {
            StepButton(status.overlay, "Open the setting", "Open the setting") { Access.openOverlay(context) }
            if (!status.overlay) RestrictedHelp()
        }
        Step(
            4, "Accessibility", status.accessibility && running,
            "This lets Kurakani see that you are in a text field, and type what you said at your cursor.",
        ) {
            if (status.accessibility && !running) {
                Text(
                    "It is turned on, but Android has stopped it. Turn it off and on again.",
                    color = MaterialTheme.colorScheme.error,
                )
            }
            StepButton(status.accessibility && running, "Turn it on", "Open the setting") {
                if (settings.agreed) Access.openAccessibility(context) else asking = true
            }
            if (!status.accessibility) {
                Dim("In the list, tap Kurakani (on some phones under Installed apps or Downloaded apps), and turn it on.")
                RestrictedHelp()
            }
        }
        BatteryStep(status.battery)
    }

    if (asking) {
        AccessibilityDisclosure(
            onAgree = {
                asking = false
                app.settings.change { it.copy(agreed = true) }
                Access.openAccessibility(context)
            },
            onDecline = { asking = false },
        )
    }
}

/** Google Play asks for this: on its own, before the setting, and with a choice. */
@Composable
private fun AccessibilityDisclosure(onAgree: () -> Unit, onDecline: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDecline,
        title = { Text("How Kurakani uses the Accessibility service") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Kurakani uses Android's AccessibilityService API for two things:")
                Text("• To see that the keyboard is open and which text field has your cursor, so that the bubble shows up there. For this it reads which app the field is in, and whether it is a password field.")
                Text("• To type what you said at your cursor. For this it may read the text of that one field, to put the new text in the right place.")
                Text("This happens on your phone. Kurakani does not collect, keep or share anything it sees this way. It does not look at other fields, and it does nothing by itself: it only types after you speak.")
                Text("If you do not agree, you can still try dictation inside the Kurakani app.")
            }
        },
        confirmButton = { Button(onAgree) { Text("I agree") } },
        dismissButton = { TextButton(onDecline) { Text("No, thanks") } },
    )
}

@Composable
private fun MicrophoneStep(done: Boolean) {
    val context = LocalContext.current
    val activity: Activity? = LocalActivity.current
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
        // After two refusals Android does not ask any more.
        if (!allowed && activity?.shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO) == false) {
            Access.openAppInfo(context)
        }
    }
    Step(2, "Microphone", done, "This lets Kurakani hear you, only while the bubble shows that it is listening.") {
        if (done) {
            OutlinedButton({ Access.openAppInfo(context) }) { Text("Open the setting") }
        } else {
            FilledTonalButton({ ask.launch(Manifest.permission.RECORD_AUDIO) }) { Text("Allow the microphone") }
            Dim("If Android does not ask, open Permissions > Microphone on the page that opens instead.")
        }
    }
}

@Composable
private fun BatteryStep(done: Boolean) {
    val context = LocalContext.current
    var maker by rememberSaveable { mutableStateOf(Maker.ofThisPhone()) }
    var others by rememberSaveable { mutableStateOf(false) }
    Step(
        5, "Battery (recommended)", done,
        "Some phones close apps to save battery, and then the bubble disappears. This keeps Kurakani running.",
    ) {
        Text(maker.title, style = MaterialTheme.typography.titleSmall)
        maker.steps.forEachIndexed { i, step -> Text("${i + 1}. $step") }
        Dim("The names can differ a little on your phone.")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilledTonalButton({ Access.openAppInfo(context) }) { Text("Open App info") }
            TextButton({ others = !others }) { Text(if (others) "Hide" else "Other phones") }
        }
        if (others) {
            for (other in Maker.entries) {
                Choice(other.title, null, other == maker) {
                    maker = other
                    others = false
                }
            }
            TextButton({ Access.openBattery(context) }) { Text("Open the list of Android") }
        }
    }
}

@Composable
private fun RestrictedHelp() {
    val context = LocalContext.current
    if (!remember { Access.mayBeRestricted(context) }) return
    var open by rememberSaveable { mutableStateOf(false) }
    TextButton({ open = !open }) { Text("Is it grey, or does it say \"Restricted setting\"?") }
    if (open) {
        Text("Android does this to apps that are not from Google Play. To allow it:")
        Text("1. Try to turn it on once, and close the message.")
        Text("2. Open App info with the button below.")
        Text("3. Tap ⋮ at the top right, then \"Allow restricted settings\". On some phones it is at the bottom of the page.")
        Text("4. Come back and try again.")
        OutlinedButton({ Access.openAppInfo(context) }) { Text("Open App info") }
    }
}

@Composable
private fun StepButton(done: Boolean, todo: String, change: String, onClick: () -> Unit) {
    if (done) OutlinedButton(onClick) { Text(change) } else FilledTonalButton(onClick) { Text(todo) }
}

@Composable
private fun Step(number: Int, title: String, done: Boolean, why: String, content: @Composable ColumnScope.() -> Unit) {
    val colors = MaterialTheme.colorScheme
    Block {
        Row(
            Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Box(
                Modifier.size(28.dp).clip(CircleShape).background(if (done) colors.tertiary else colors.secondaryContainer),
                contentAlignment = Alignment.Center,
            ) {
                Text(if (done) "✓" else "$number", color = if (done) colors.onTertiary else colors.onSecondaryContainer)
            }
            Text(title, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
            Text(
                if (done) "Done" else "Not yet", color = if (done) colors.tertiary else colors.onSurfaceVariant,
                style = MaterialTheme.typography.labelLarge,
            )
        }
        Dim(why)
        content()
    }
}
