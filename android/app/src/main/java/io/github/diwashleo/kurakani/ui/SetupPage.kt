package io.github.diwashleo.kurakani.ui

import android.Manifest
import android.os.Build
import android.os.SystemClock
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
import io.github.diwashleo.kurakani.watch.Watch
import kotlinx.coroutines.delay

/** What Kurakani needs before the bubble works, each with one sentence that says why. */
enum class Step(val title: String, val why: String) {
    KEY("Your key", "Kurakani uses ElevenLabs to understand Nepali and English. The key is free."),
    MICROPHONE("Microphone", "Lets Kurakani hear you, only while the bubble shows that it is listening."),
    OVERLAY("Display over other apps", "Lets Kurakani show its small bubble above your keyboard."),
    ACCESSIBILITY("Accessibility", "Lets Kurakani see that you are in a text field, and type what you said there."),
}

/** What can be tapped on the page. */
class SetupActions(
    val onStep: (Step) -> Unit = {}, val onEnglishOnly: () -> Unit = {}, val onBlocked: (Step) -> Unit = {},
    val onDisappears: () -> Unit = {}, val onTry: () -> Unit = {}, val onReview: () -> Unit = {}, val onResume: () -> Unit = {},
    val onAutostart: () -> Unit = {}, val onBattery: () -> Unit = {}, val onKeptOn: () -> Unit = {}, val onTell: () -> Unit = {},
)

@Composable
fun SetupPage(modifier: Modifier, onTry: () -> Unit) {
    val context = LocalContext.current
    val app = context.kurakani
    val activity = LocalActivity.current
    var allowed by remember { mutableStateOf(allowedNow(context)) }
    var mayTell by remember { mutableStateOf(Watch.mayTell(context)) }
    // Android starts the service a moment after it is turned on, and after the app itself.
    var stopped by remember { mutableStateOf(false) }
    val lifecycle = LocalLifecycleOwner.current
    // The user changes these in the settings of Android, so look again and again.
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            var since = 0L
            while (true) {
                allowed = allowedNow(context)
                mayTell = Watch.mayTell(context)
                val now = SystemClock.elapsedRealtime()
                val gone = Step.ACCESSIBILITY in allowed && !KurakaniService.running.value
                if (!gone) since = 0 else if (since == 0L) since = now
                stopped = gone && now - since >= MainActivity.PATIENCE_MS - 1000
                delay(700)
            }
        }
    }
    val keys by app.keys.saved.collectAsStateWithLifecycle()
    val settings by app.settings.all.collectAsStateWithLifecycle()
    var asking by rememberSaveable { mutableStateOf(false) }
    var key by rememberSaveable { mutableStateOf<Service?>(null) }
    var disappears by rememberSaveable { mutableStateOf(false) }
    val maker = remember { Maker.ofThisPhone() }
    val mayBeBlocked = remember { Access.mayBeRestricted(context) }
    // Android does not tell whether it blocks a setting. But who went there and comes back without it may need help.
    var tried by rememberSaveable { mutableStateOf(emptySet<Step>()) }
    var blocked by rememberSaveable { mutableStateOf<Step?>(null) }
    var reviewing by rememberSaveable { mutableStateOf(false) }
    val askForMicrophone = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { yes ->
        // After two refusals Android does not ask any more.
        if (!yes && activity?.shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO) == false) {
            Access.openAppInfo(context)
        }
    }

    val askToTell = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { yes ->
        if (!yes && activity?.shouldShowRequestPermissionRationale(NOTIFICATIONS) == false) Access.openNotifications(context)
    }

    val done = buildSet {
        addAll(allowed)
        if (keys.isNotEmpty()) add(Step.KEY)
        if (stopped) remove(Step.ACCESSIBILITY)
    }
    LaunchedEffect(done) { if (blocked in done) blocked = null }

    fun openAccessibility() {
        tried += Step.ACCESSIBILITY
        Access.openAccessibility(context)
    }

    fun open(step: Step) = when (step) {
        Step.KEY -> key = Service.ELEVENLABS
        Step.MICROPHONE ->
            if (step in done) Access.openAppInfo(context) else askForMicrophone.launch(Manifest.permission.RECORD_AUDIO)
        Step.OVERLAY -> {
            tried += Step.OVERLAY
            Access.openOverlay(context)
        }
        Step.ACCESSIBILITY -> if (settings.agreed) openAccessibility() else asking = true
    }

    SetupScreen(
        done, stopped, settings.wasOn && Step.ACCESSIBILITY !in allowed, mayBeBlocked,
        if (!mayBeBlocked) emptySet() else if (stopped) tried - Step.ACCESSIBILITY else tried, settings.dictated,
        pausedUntil(context, settings), modifier,
        afterUpdate = remember { Watch.afterUpdate(context) },
        keepOn = maker.battery.isNotEmpty() && !settings.keptOn, mayTell = mayTell,
        actions = SetupActions(
            onStep = ::open,
            onEnglishOnly = { key = Service.GROQ },
            onBlocked = { blocked = it },
            onDisappears = { disappears = true },
            onTry = onTry,
            onReview = { reviewing = true },
            onResume = { app.settings.change { it.copy(pausedUntil = 0) } },
            onAutostart = { Access.openAutostart(context, maker) },
            onBattery = { Access.openBattery(context, maker) },
            onKeptOn = { app.settings.change { it.copy(keptOn = true) } },
            onTell = { if (Build.VERSION.SDK_INT >= 33) askToTell.launch(NOTIFICATIONS) else Access.openNotifications(context) },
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
    blocked?.let { step ->
        Sheet("If Android blocks it", { blocked = null }) {
            BlockedSheetContent(
                step, onAppInfo = { Access.openAppInfo(context) }, onAgain = { open(step) },
                onAccessibility = { open(Step.ACCESSIBILITY) },
            )
        }
    }
    if (disappears) {
        Sheet("If the bubble disappears", { disappears = false }) {
            var maker by rememberSaveable { mutableStateOf(Maker.ofThisPhone()) }
            DisappearsSheetContent(
                maker, onMaker = { maker = it }, onAutostart = { Access.openAutostart(context, maker) },
                onAppInfo = { Access.openAppInfo(context) },
            )
        }
    }
    if (asking) {
        AccessibilityDisclosure(
            onAgree = {
                asking = false
                app.settings.change { it.copy(agreed = true) }
                openAccessibility()
            },
            onDecline = { asking = false },
        )
    }
}

private const val NOTIFICATIONS = "android.permission.POST_NOTIFICATIONS"

private fun allowedNow(context: android.content.Context): Set<Step> = buildSet {
    if (Access.microphone(context)) add(Step.MICROPHONE)
    if (Access.overlay(context)) add(Step.OVERLAY)
    if (Access.accessibility(context)) add(Step.ACCESSIBILITY)
}

@Composable
fun SetupScreen(
    done: Set<Step>, stopped: Boolean, turnedOff: Boolean, mayBeBlocked: Boolean, tried: Set<Step>, dictated: Boolean,
    pausedUntil: String?,
    modifier: Modifier = Modifier, actions: SetupActions = SetupActions(), afterUpdate: Boolean = false,
    keepOn: Boolean = false, mayTell: Boolean = true,
) {
    val missing = Step.entries - done
    if (missing.isEmpty()) {
        Page("Kurakani", modifier) { AllSet(dictated, pausedUntil, keepOn, mayTell, actions) }
        return
    }
    Page("Set up Kurakani", modifier) {
        val count = Step.entries.size
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Dim("A few steps, and you can speak instead of typing.")
            LinearProgressIndicator(
                { done.size / count.toFloat() }, Modifier.fillMaxWidth().clearAndSetSemantics {},
                trackColor = MaterialTheme.colorScheme.surfaceContainerHighest, drawStopIndicator = {},
            )
            Dim("${done.size} of $count done")
        }
        for (step in missing) {
            StepCard(step, first = step == missing.first(), stopped, turnedOff, afterUpdate, mayBeBlocked, step in tried, actions)
        }
        if (keepOn && (stopped || turnedOff)) KeepOn(actions)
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
private fun StepCard(
    step: Step, first: Boolean, stopped: Boolean, turnedOff: Boolean, afterUpdate: Boolean, mayBeBlocked: Boolean, tried: Boolean,
    actions: SetupActions,
) {
    // It worked before, so Android does not block it. Some phones stop it, or turn it off.
    val lost = step == Step.ACCESSIBILITY && (stopped || turnedOff)
    Panel {
        val link = when {
            step == Step.KEY -> "I only speak English" to actions.onEnglishOnly
            step == Step.MICROPHONE -> null
            lost -> if (tried) "It keeps turning off?" to actions.onDisappears else null
            first && mayBeBlocked && !tried -> "The switch is grey or blocked?" to { actions.onBlocked(step) }
            else -> null
        }
        Column(
            // A link has space around it already.
            Modifier.padding(start = SPACE, end = SPACE, top = SPACE, bottom = if (link == null && !tried) SPACE else 4.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(step.title, style = MaterialTheme.typography.titleMedium)
                Dim(step.why)
            }
            if (lost && !tried) {
                Result(
                    if (stopped && afterUpdate) "Kurakani was updated, and your phone did not start it again. Turn it off and on once."
                    else if (stopped) "It is turned on, but your phone has stopped it. Turn it off and on again."
                    else "It was on, but it is off now. Some phones turn it off when you close Kurakani.",
                    false,
                )
            }
            val text = when (step) {
                Step.KEY -> "Add your key"
                Step.MICROPHONE -> "Allow the microphone"
                Step.OVERLAY -> "Allow the bubble"
                Step.ACCESSIBILITY -> if (lost) "Turn it on again" else "Turn it on"
            }
            val wide = Modifier.fillMaxWidth()
            if (tried) {
                Result("Not on yet. Was the switch grey, or did Android say \"Restricted setting\"?", false)
                val help = "Show me how to allow it"
                if (first) MainButton(help, wide) { actions.onBlocked(step) } else QuietButton(help, wide) { actions.onBlocked(step) }
            } else {
                // Red leads to the next thing to do.
                if (first) MainButton(text, wide) { actions.onStep(step) } else QuietButton(text, wide) { actions.onStep(step) }
                if (first && step == Step.MICROPHONE) {
                    Dim("Choose \"While using the app\". After \"Only this time\", Android soon takes it away and stops Kurakani.")
                    Dim("If no question appears, tap Permissions and then Microphone on the page that opens.")
                }
            }
            if (lost && !tried) QuietButton("Stop this from happening", wide, onClick = actions.onDisappears)
            if (step == Step.ACCESSIBILITY && (first || tried)) {
                Dim("Tap Kurakani in the list. On some phones it is under Installed apps or Downloaded apps.")
            }
            if (tried) Link("Try again") { actions.onStep(step) }
            if (link != null) Link(link.first, link.second)
        }
    }
}

@Composable
private fun ColumnScope.Link(text: String, onClick: () -> Unit) =
    TextButton(onClick, Modifier.align(Alignment.CenterHorizontally).heightIn(min = 48.dp)) { Text(text) }

@Composable
private fun ColumnScope.AllSet(
    dictated: Boolean, pausedUntil: String?, keepOn: Boolean, mayTell: Boolean, actions: SetupActions,
) {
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
    if (keepOn) KeepOn(actions)
    if (!mayTell) {
        Panel {
            SettingRow("Tell me if the bubble stops", "Allow messages from Kurakani", onClick = actions.onTell) { Arrow() }
        }
    }
    Column(Modifier.fillMaxWidth()) {
        Link("The bubble disappears?", actions.onDisappears)
        Link("Review permissions", actions.onReview)
    }
}

/** Xiaomi phones do not start an app again that has ended, unless the user allows it. */
@Composable
private fun KeepOn(actions: SetupActions) {
    Panel {
        Column(
            Modifier.padding(start = SPACE, end = SPACE, top = SPACE, bottom = 4.dp), verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("Keep the bubble on", style = MaterialTheme.typography.titleMedium)
                Dim("Xiaomi, Redmi and POCO phones stop apps in the background. Two settings prevent it.")
            }
            val wide = Modifier.fillMaxWidth()
            Numbered(1, "Autostart: turn on Kurakani.")
            QuietButton("Open Autostart", wide, onClick = actions.onAutostart)
            Numbered(2, "Battery saver: choose No restrictions.")
            QuietButton("Open Battery saver", wide, onClick = actions.onBattery)
            Link("I have done both", actions.onKeptOn)
        }
    }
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

/** Only for those who need it: most phones leave Kurakani alone. */
@Composable
fun DisappearsSheetContent(
    maker: Maker, choosing: Boolean = false, onMaker: (Maker) -> Unit = {}, onAutostart: () -> Unit = {},
    onAppInfo: () -> Unit = {},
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
    Dim(
        "Some phones turn off Accessibility for Kurakani when you close it, or after a while. " +
            "Android does not let Kurakani turn it on again by itself. To keep it on:"
    )
    maker.steps.forEachIndexed { i, step -> Numbered(i + 1, step) }
    Dim("Your phone: ${maker.title}. Names can differ. If you cannot find one of them, leave it out.")
    Column {
        val wide = Modifier.fillMaxWidth()
        if (maker.autostart.isEmpty()) {
            MainButton("Open App info", wide, onClick = onAppInfo)
        } else {
            MainButton("Open Autostart", wide, onClick = onAutostart)
            QuietButton("Open App info", wide.padding(top = 8.dp), onClick = onAppInfo)
        }
        Link("I have another phone") { others = true }
    }
}

/** Android has "Allow restricted settings" in App info, but only after it has blocked something. The page for showing over
 * other apps often just has a grey switch, which does not count. The one for accessibility does. */
@Composable
fun BlockedSheetContent(step: Step, onAppInfo: () -> Unit = {}, onAgain: () -> Unit = {}, onAccessibility: () -> Unit = {}) {
    Dim("Android first blocks this for apps that are not from Google Play. You only need to allow it once.")
    Numbered(1, "Open App info with the button below.")
    Numbered(2, "Tap the three dots ⋮ at the top right, then \"Allow restricted settings\". On some phones it is at the bottom of the page.")
    Numbered(3, "Come back here, and try again.")
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        MainButton("Open App info", Modifier.fillMaxWidth(), onClick = onAppInfo)
        QuietButton("Try again", Modifier.fillMaxWidth(), onClick = onAgain)
    }
    RowDivider()
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text("\"Allow restricted settings\" is not there?", style = MaterialTheme.typography.titleMedium)
        Dim(
            "On many phones it only appears after Android has blocked the Accessibility switch. " +
                (if (step == Step.ACCESSIBILITY) "Tap Try again" else "Open Accessibility") +
                ", tap Kurakani and its switch, and close the message. Then open App info again."
        )
    }
    if (step != Step.ACCESSIBILITY) QuietButton("Open Accessibility", Modifier.fillMaxWidth(), onClick = onAccessibility)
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
