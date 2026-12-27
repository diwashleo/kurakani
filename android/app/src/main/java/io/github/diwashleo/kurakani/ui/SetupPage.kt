package io.github.diwashleo.kurakani.ui

import android.Manifest
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import io.github.diwashleo.kurakani.R
import io.github.diwashleo.kurakani.bubble.KurakaniService
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.kurakani
import kotlinx.coroutines.delay

/** What Kurakani needs before the bubble works, each with one sentence that says why. */
enum class Step(val title: String, val why: String) {
    KEY("Your key", "Kurakani uses ElevenLabs to understand Nepali and English. The key is free."),
    MICROPHONE("Microphone", "Lets Kurakani hear you, only while the bubble shows that it is listening."),
    OVERLAY("Display over other apps", "Lets Kurakani show its small bubble above your keyboard."),
    ACCESSIBILITY("Accessibility", "Lets Kurakani see that you are in a text field, and type what you said there."),
    BATTERY("Battery", "Some phones close apps to save battery, and then the bubble disappears. This keeps it there."),
}

/** What can be tapped on the page. */
class SetupActions(
    val onStep: (Step) -> Unit = {}, val onEnglishOnly: () -> Unit = {}, val onRestricted: () -> Unit = {},
    val onSkipBattery: () -> Unit = {}, val onTry: () -> Unit = {}, val onReview: () -> Unit = {}, val onResume: () -> Unit = {},
)

@Composable
fun SetupPage(modifier: Modifier, onTry: () -> Unit) {
    val context = LocalContext.current
    val app = context.kurakani
    val activity = LocalActivity.current
    var allowed by remember { mutableStateOf(allowedNow(context)) }
    val lifecycle = LocalLifecycleOwner.current
    // The user changes these in the settings of Android, so look again and again.
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            while (true) {
                allowed = allowedNow(context)
                delay(700)
            }
        }
    }
    val running by KurakaniService.running.collectAsStateWithLifecycle()
    val keys by app.keys.saved.collectAsStateWithLifecycle()
    val settings by app.settings.all.collectAsStateWithLifecycle()
    var asking by rememberSaveable { mutableStateOf(false) }
    var key by rememberSaveable { mutableStateOf<Service?>(null) }
    var battery by rememberSaveable { mutableStateOf(false) }
    var restricted by rememberSaveable { mutableStateOf(false) }
    var reviewing by rememberSaveable { mutableStateOf(false) }
    val askForMicrophone = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { yes ->
        // After two refusals Android does not ask any more.
        if (!yes && activity?.shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO) == false) {
            Access.openAppInfo(context)
        }
    }

    val stopped = Step.ACCESSIBILITY in allowed && !running
    val done = buildSet {
        addAll(allowed)
        if (keys.isNotEmpty()) add(Step.KEY)
        if (stopped) remove(Step.ACCESSIBILITY)
        if (settings.batterySeen) add(Step.BATTERY)
    }

    fun open(step: Step) = when (step) {
        Step.KEY -> key = Service.ELEVENLABS
        Step.MICROPHONE ->
            if (step in done) Access.openAppInfo(context) else askForMicrophone.launch(Manifest.permission.RECORD_AUDIO)
        Step.OVERLAY -> Access.openOverlay(context)
        Step.ACCESSIBILITY -> if (settings.agreed) Access.openAccessibility(context) else asking = true
        Step.BATTERY -> battery = true
    }

    SetupScreen(
        done, stopped, remember { Access.mayBeRestricted(context) }, settings.dictated, pausedUntil(context, settings), modifier,
        SetupActions(
            onStep = ::open,
            onEnglishOnly = { key = Service.GROQ },
            onRestricted = { restricted = true },
            onSkipBattery = { app.settings.change { it.copy(batterySeen = true) } },
            onTry = onTry,
            onReview = { reviewing = true },
            onResume = { app.settings.change { it.copy(pausedUntil = 0) } },
        ),
    )

    if (reviewing) {
        Sheet("Permissions", { reviewing = false }) {
            ReviewSheetContent(done) { step ->
                reviewing = false
                open(step)
            }
        }
    }
    key?.let { KeySheet(app, it) { key = null } }
    if (restricted) Sheet("If the setting is grey", { restricted = false }) { RestrictedSheetContent { Access.openAppInfo(context) } }
    if (battery) {
        Sheet("Keep the bubble running", { battery = false }) {
            var maker by rememberSaveable { mutableStateOf(Maker.ofThisPhone()) }
            BatterySheetContent(
                maker, onMaker = { maker = it }, onOpen = { Access.openAppInfo(context) },
                onList = { Access.openBattery(context) },
                onDone = {
                    battery = false
                    app.settings.change { it.copy(batterySeen = true) }
                },
            )
        }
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

private fun allowedNow(context: android.content.Context): Set<Step> = buildSet {
    if (Access.microphone(context)) add(Step.MICROPHONE)
    if (Access.overlay(context)) add(Step.OVERLAY)
    if (Access.accessibility(context)) add(Step.ACCESSIBILITY)
    if (Access.battery(context)) add(Step.BATTERY)
}

@Composable
fun SetupScreen(
    done: Set<Step>, stopped: Boolean, restricted: Boolean, dictated: Boolean, pausedUntil: String?,
    modifier: Modifier = Modifier, actions: SetupActions = SetupActions(),
) {
    val missing = Step.entries - done
    if (missing.isEmpty()) {
        Page("Kurakani", modifier) { AllSet(dictated, pausedUntil, actions) }
        return
    }
    Page("Set up Kurakani", modifier) {
        val count = Step.entries.size
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Dim(
                if (missing == listOf(Step.BATTERY)) "The bubble works now. One last tip, so that it stays."
                else "A few steps, and you can speak instead of typing."
            )
            LinearProgressIndicator(
                { done.size / count.toFloat() }, Modifier.fillMaxWidth().clearAndSetSemantics {},
                trackColor = MaterialTheme.colorScheme.surfaceContainerHighest, drawStopIndicator = {},
            )
            Dim("${done.size} of $count done")
        }
        for (step in missing) StepCard(step, first = step == missing.first(), stopped, restricted, actions)
        if (done.isNotEmpty()) {
            Section("Done") {
                Step.entries.filter { it in done }.forEachIndexed { i, step ->
                    if (i > 0) RowDivider()
                    SettingRow(
                        step.title, null, onClick = { actions.onStep(step) },
                        before = { SmallIcon(R.drawable.ic_setup, accents.good) },
                    ) { Arrow() }
                }
            }
        }
    }
}

@Composable
private fun StepCard(step: Step, first: Boolean, stopped: Boolean, restricted: Boolean, actions: SetupActions) {
    Panel {
        val link = when (step) {
            Step.KEY -> "I only speak English" to actions.onEnglishOnly
            Step.OVERLAY, Step.ACCESSIBILITY -> if (first && restricted) "The setting is grey?" to actions.onRestricted else null
            Step.BATTERY -> "Skip this" to actions.onSkipBattery
            Step.MICROPHONE -> null
        }
        Column(
            // A link has space around it already.
            Modifier.padding(start = SPACE, end = SPACE, top = SPACE, bottom = if (link == null) SPACE else 4.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(step.title, style = MaterialTheme.typography.titleMedium)
                Dim(step.why)
            }
            if (step == Step.ACCESSIBILITY && stopped) {
                Result("It is turned on, but Android has stopped it. Turn it off and on again.", false)
            }
            val text = when (step) {
                Step.KEY -> "Add your key"
                Step.MICROPHONE -> "Allow the microphone"
                Step.OVERLAY -> "Allow the bubble"
                Step.ACCESSIBILITY -> "Turn it on"
                Step.BATTERY -> "Show me how"
            }
            val wide = Modifier.fillMaxWidth()
            // Red leads to the next thing to do.
            if (first) MainButton(text, wide) { actions.onStep(step) } else QuietButton(text, wide) { actions.onStep(step) }
            if (first && step == Step.MICROPHONE) Dim("If no question appears, tap Permissions and then Microphone on the page that opens.")
            if (first && step == Step.ACCESSIBILITY) Dim("Tap Kurakani in the list. On some phones it is under Installed apps or Downloaded apps.")
            if (link != null) Link(link.first, link.second)
        }
    }
}

@Composable
private fun ColumnScope.Link(text: String, onClick: () -> Unit) =
    TextButton(onClick, Modifier.align(Alignment.CenterHorizontally).heightIn(min = 48.dp)) { Text(text) }

@Composable
private fun ColumnScope.AllSet(dictated: Boolean, pausedUntil: String?, actions: SetupActions) {
    Panel {
        Column(Modifier.padding(24.dp), verticalArrangement = Arrangement.spacedBy(SPACE)) {
            Column(Modifier.fillMaxWidth(), Arrangement.spacedBy(12.dp), Alignment.CenterHorizontally) {
                SmallIcon(R.drawable.ic_setup, accents.good, Modifier.size(56.dp))
                Text("All set", style = MaterialTheme.typography.headlineSmall)
            }
            Numbered(1, "Open WhatsApp, Messenger or any app, and tap a text field.")
            Numbered(2, "Tap the bubble above your keyboard and speak.")
            Numbered(3, "Tap it again. Your words appear in the text field.")
            Dim("Is the bubble in the way? Drag it to another place.", Modifier.fillMaxWidth(), TextAlign.Center)
            if (pausedUntil != null) {
                Result("The bubble is paused until $pausedUntil.", false)
                QuietButton("Show it now", Modifier.fillMaxWidth(), onClick = actions.onResume)
            }
            if (dictated) QuietButton("Try it again", Modifier.fillMaxWidth(), onClick = actions.onTry)
            else MainButton("Try it here first", Modifier.fillMaxWidth(), onClick = actions.onTry)
        }
    }
    Link("Review permissions", actions.onReview)
}

@Composable
private fun Numbered(number: Int, text: String) {
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(
            Modifier.size(28.dp).background(MaterialTheme.colorScheme.secondaryContainer, CircleShape),
            contentAlignment = Alignment.Center,
        ) { Text("$number", style = MaterialTheme.typography.labelLarge) }
        Text(text, Modifier.weight(1f).padding(top = 2.dp))
    }
}

@Composable
fun ReviewSheetContent(done: Set<Step>, onStep: (Step) -> Unit = {}) {
    Dim("What Kurakani may do, and why. Tap one to change it.")
    Column {
        Step.entries.filter { it != Step.KEY }.forEachIndexed { i, step ->
            if (i > 0) RowDivider()
            SettingRow(
                step.title, step.why, onClick = { onStep(step) },
                before = {
                    if (step in done) SmallIcon(R.drawable.ic_setup, accents.good)
                    else SmallIcon(R.drawable.ic_problem, accents.problem)
                },
            ) { Arrow() }
        }
    }
}

@Composable
fun BatterySheetContent(
    maker: Maker, choosing: Boolean = false, onMaker: (Maker) -> Unit = {}, onOpen: () -> Unit = {},
    onList: () -> Unit = {}, onDone: () -> Unit = {},
) {
    var others by rememberSaveable { mutableStateOf(choosing) }
    if (others) {
        Dim("Which phone do you have?")
        Column {
            Maker.entries.forEachIndexed { i, one ->
                if (i > 0) RowDivider()
                SettingRow(one.title, null, onClick = {
                    onMaker(one)
                    others = false
                }) { if (one == maker) SmallIcon(R.drawable.ic_setup, MaterialTheme.colorScheme.onSurface) }
            }
        }
        return
    }
    Dim("For ${maker.title}. The names can differ a little on your phone.")
    maker.steps.forEachIndexed { i, step -> Numbered(i + 1, step) }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        MainButton("Open App info", Modifier.fillMaxWidth(), onClick = onOpen)
        QuietButton("I have done this", Modifier.fillMaxWidth(), onClick = onDone)
        Row(Modifier.fillMaxWidth(), Arrangement.SpaceEvenly) {
            TextButton({ others = true }, Modifier.heightIn(min = 48.dp)) { Text("I have another phone") }
            TextButton(onList, Modifier.heightIn(min = 48.dp)) { Text("Battery list") }
        }
    }
}

@Composable
fun RestrictedSheetContent(onOpen: () -> Unit = {}) {
    Dim("Android does this to apps that are not from Google Play. To allow it:")
    Numbered(1, "Try to turn it on once, and close the message.")
    Numbered(2, "Open App info with the button below.")
    Numbered(3, "Tap ⋮ at the top right, then \"Allow restricted settings\". On some phones it is at the bottom of the page.")
    Numbered(4, "Come back and try again.")
    MainButton("Open App info", Modifier.fillMaxWidth(), onClick = onOpen)
}

/** Google Play asks for this: on its own, before the setting, and with a choice. */
@Composable
fun AccessibilityDisclosure(onAgree: () -> Unit, onDecline: () -> Unit) {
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
        containerColor = MaterialTheme.colorScheme.surfaceContainerLow,
        confirmButton = { MainButton("I agree", onClick = onAgree) },
        dismissButton = { TextButton(onDecline, Modifier.heightIn(min = 48.dp)) { Text("No, thanks") } },
    )
}
