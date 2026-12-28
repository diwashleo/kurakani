package io.github.diwashleo.kurakani

import android.app.Application
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.text.input.TextFieldValue
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import com.github.takahirom.roborazzi.RoborazziOptions
import com.github.takahirom.roborazzi.captureScreenRoboImage
import io.github.diwashleo.kurakani.audio.Dictation
import io.github.diwashleo.kurakani.audio.Message
import io.github.diwashleo.kurakani.bubble.SoundBars
import io.github.diwashleo.kurakani.data.Language
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.Settings
import io.github.diwashleo.kurakani.text.Entry
import io.github.diwashleo.kurakani.ui.AccessibilityDisclosure
import io.github.diwashleo.kurakani.ui.Bars
import io.github.diwashleo.kurakani.ui.BlockedSheetContent
import io.github.diwashleo.kurakani.ui.DictionaryScreen
import io.github.diwashleo.kurakani.ui.DisappearsSheetContent
import io.github.diwashleo.kurakani.ui.EntrySheetContent
import io.github.diwashleo.kurakani.ui.Frame
import io.github.diwashleo.kurakani.ui.KeySheetContent
import io.github.diwashleo.kurakani.ui.KeyState
import io.github.diwashleo.kurakani.ui.KurakaniTheme
import io.github.diwashleo.kurakani.ui.Maker
import io.github.diwashleo.kurakani.ui.PrivacySheet
import io.github.diwashleo.kurakani.ui.ReviewSheetContent
import io.github.diwashleo.kurakani.ui.SettingsScreen
import io.github.diwashleo.kurakani.ui.SetupScreen
import io.github.diwashleo.kurakani.ui.Sheet
import io.github.diwashleo.kurakani.ui.Step
import io.github.diwashleo.kurakani.ui.Tab
import io.github.diwashleo.kurakani.ui.TryScreen
import io.github.diwashleo.kurakani.ui.UpdateState
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * A picture of every screen, light and dark, compared with the ones in src/test/pictures. If a
 * screen was changed on purpose, take the new pictures from the "pictures" of the run on GitHub.
 */
@OptIn(ExperimentalRoborazziApi::class)
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], application = Application::class, qualifiers = PHONE)
class PicturesTest {
    @get:Rule val compose = createComposeRule()
    private var dark by mutableStateOf(false)

    @Before fun setUp() = Repository.use()

    private fun show(content: @Composable () -> Unit) = compose.setContent { KurakaniTheme(dark, content) }

    private fun picture(name: String) {
        val different = listOf("light", "dark").mapNotNull { mode ->
            dark = mode == "dark"
            compose.waitForIdle()
            compose.mainClock.advanceTimeBy(1000) // until the last ripple is over
            compose.waitForIdle()
            try {
                captureScreenRoboImage(
                    "src/test/pictures/$name-$mode.png",
                    // Letters may be drawn a tiny bit differently on another computer.
                    RoborazziOptions(compareOptions = RoborazziOptions.CompareOptions(changeThreshold = 0.002f)),
                )
                null
            } catch (error: AssertionError) {
                error // after both pictures
            }
        }
        different.firstOrNull()?.let { throw it }
    }

    private fun page(name: String, tab: Tab, content: @Composable (Modifier) -> Unit) {
        show { Frame(tab, {}, content) }
        picture(name)
    }

    /** On top of the page it belongs to. */
    private fun sheet(name: String, title: String, tab: Tab = Tab.SETTINGS, content: @Composable () -> Unit) {
        show {
            Frame(tab, {}) { if (tab == Tab.SETUP) Setup(setOf(Step.KEY, Step.MICROPHONE), it) else SomeSettings(it) }
            Sheet(title, {}) { content() }
        }
        picture(name)
    }

    // --- Setup

    @Composable
    private fun Setup(
        done: Set<Step>, modifier: Modifier, stopped: Boolean = false, dictated: Boolean = false, paused: String? = null,
        tried: Set<Step> = emptySet(), turnedOff: Boolean = false, afterUpdate: Boolean = false, keepOn: Boolean = false,
        mayTell: Boolean = true,
    ) = SetupScreen(
        done, stopped, turnedOff, mayBeBlocked = true, tried, dictated, paused, modifier,
        afterUpdate = afterUpdate, keepOn = keepOn, mayTell = mayTell,
    )

    @Test @Config(qualifiers = "+h1210dp")
    fun setupNothingDone() = page("setup-1-start", Tab.SETUP) { Setup(emptySet(), it) }

    @Test @Config(qualifiers = "+h1050dp")
    fun setupHalfDone() = page("setup-2-half", Tab.SETUP) { Setup(setOf(Step.KEY, Step.MICROPHONE), it) }

    @Test @Config(qualifiers = "+h900dp")
    fun setupStopped() = page("setup-3-stopped", Tab.SETUP) { Setup(Step.entries.toSet() - Step.ACCESSIBILITY, it, stopped = true) }

    @Test @Config(qualifiers = "+h900dp")
    fun setupTurnedOff() =
        page("setup-4-turned-off", Tab.SETUP) { Setup(Step.entries.toSet() - Step.ACCESSIBILITY, it, turnedOff = true) }

    @Test @Config(qualifiers = "+h1150dp")
    fun setupAfterUpdate() = page("setup-f-after-update", Tab.SETUP) {
        Setup(Step.entries.toSet() - Step.ACCESSIBILITY, it, stopped = true, afterUpdate = true, keepOn = true)
    }

    @Test @Config(qualifiers = "+h1150dp")
    fun allSetOnXiaomi() = page("setup-g-keep-on", Tab.SETUP) {
        Setup(Step.entries.toSet(), it, dictated = true, keepOn = true, mayTell = false)
    }

    @Test fun allSet() = page("setup-5-all-set", Tab.SETUP) { Setup(Step.entries.toSet(), it) }

    @Test fun allSetAndPaused() =
        page("setup-6-all-set-paused", Tab.SETUP) { Setup(Step.entries.toSet(), it, dictated = true, paused = "14:35") }

    @Test fun review() = sheet("setup-7-review", "Permissions", Tab.SETUP) { ReviewSheetContent(Step.entries.toSet() - Step.OVERLAY) }

    @Test fun disappears() =
        sheet("setup-8-disappears", "If the bubble disappears", Tab.SETUP) { DisappearsSheetContent(Maker.XIAOMI) }

    @Test fun disappearsOnSamsung() =
        sheet("setup-e-samsung", "If the bubble disappears", Tab.SETUP) { DisappearsSheetContent(Maker.SAMSUNG) }

    @Test fun otherPhones() =
        sheet("setup-9-phones", "If the bubble disappears", Tab.SETUP) { DisappearsSheetContent(Maker.XIAOMI, choosing = true) }

    @Test fun blocked() = sheet("setup-a-blocked", "If Android blocks it", Tab.SETUP) { BlockedSheetContent(Step.OVERLAY) }

    @Test fun accessibilityBlocked() =
        sheet("setup-c-blocked-accessibility", "If Android blocks it", Tab.SETUP) { BlockedSheetContent(Step.ACCESSIBILITY) }

    @Test @Config(qualifiers = "+h1270dp")
    fun setupTried() = page("setup-d-tried", Tab.SETUP) {
        Setup(setOf(Step.KEY, Step.MICROPHONE), it, tried = setOf(Step.OVERLAY, Step.ACCESSIBILITY))
    }

    @Test fun disclosure() {
        show {
            Frame(Tab.SETUP, {}) { Setup(setOf(Step.KEY, Step.MICROPHONE), it) }
            AccessibilityDisclosure({}, {})
        }
        picture("setup-b-disclosure")
    }

    // --- Try it

    @Composable
    private fun Try(modifier: Modifier, state: Dictation.State, text: String = "", message: Message? = null) =
        TryScreen(state, TextFieldValue(text), message, modifier) {
            if (state == Dictation.State.LISTENING) Bars(VOICE, true) else Bars(SoundBars.ripple(0.9), false)
        }

    @Test fun tryIt() = page("try-1-start", Tab.TRY) { Try(it, Dictation.State.IDLE) }

    @Test fun tryListening() = page("try-2-listening", Tab.TRY) { Try(it, Dictation.State.LISTENING) }

    @Test fun tryWorking() = page("try-3-working", Tab.TRY) { Try(it, Dictation.State.PROCESSING) }

    @Test fun tryText() = page("try-4-text", Tab.TRY) { Try(it, Dictation.State.IDLE, "bholi office ma meeting cha, please join at 10.") }

    @Test fun tryMessage() = page("try-5-message", Tab.TRY) {
        Try(it, Dictation.State.IDLE, message = Message("Add your ElevenLabs or Groq key first.", Message.Page.SETTINGS))
    }

    /** What is left while the keyboard is open. */
    @Test @Config(qualifiers = "+h420dp")
    fun tryWithKeyboard() = page("try-6-keyboard", Tab.TRY) { Try(it, Dictation.State.LISTENING, "bholi office ma meeting cha") }

    // --- Settings

    @Composable
    private fun SomeSettings(modifier: Modifier) = SettingsScreen(
        Settings(dictionary = WORDS), mapOf(Service.ELEVENLABS to KeyState.CONNECTED, Service.GROQ to KeyState.NOT_ADDED),
        null, UpdateState.NotAsked, "1.5.0", modifier,
    )

    @Composable
    private fun OtherSettings(modifier: Modifier) = SettingsScreen(
        Settings(
            language = Language.ENGLISH, romanized = false, cleanUp = false, bubbleSize = 1.6f, dictionary = WORDS.take(1),
        ),
        mapOf(Service.ELEVENLABS to KeyState.NOT_WORKING, Service.GROQ to KeyState.CONNECTED),
        "14:35", UpdateState.Found("1.6.0", ""), "1.5.0", modifier,
    )

    @Test @Config(qualifiers = "+h1540dp")
    fun settings() = page("settings-1", Tab.SETTINGS) { SomeSettings(it) }

    @Test @Config(qualifiers = "+h1620dp")
    fun settingsChanged() = page("settings-2-changed", Tab.SETTINGS) { OtherSettings(it) }

    @Test @Config(qualifiers = "+w360dp-h2400dp", fontScale = 1.5f)
    fun settingsInLargeLetters() = page("settings-3-large-letters", Tab.SETTINGS) { OtherSettings(it) }

    @Test fun privacy() {
        show {
            Frame(Tab.SETTINGS, {}) { SomeSettings(it) }
            PrivacySheet {}
        }
        picture("settings-4-privacy")
    }

    private fun key(name: String, service: Service, state: KeyState, result: Pair<String, Boolean>? = null, removing: Boolean = false) =
        sheet(name, "${service.title} key") { KeySheetContent(service, state, "", false, result, removing) }

    @Test fun keyNotAdded() = key("key-1-not-added", Service.ELEVENLABS, KeyState.NOT_ADDED)

    @Test fun keyPasted() = sheet("key-2-pasted", "Groq key") {
        KeySheetContent(Service.GROQ, KeyState.NOT_ADDED, "gsk_0123456789abcdef", false, null)
    }

    @Test fun keyConnected() = key("key-3-connected", Service.ELEVENLABS, KeyState.CONNECTED, "The key works." to true)

    @Test fun keyNotWorking() = key("key-4-not-working", Service.ELEVENLABS, KeyState.NOT_WORKING)

    @Test fun keyRemoving() = key("key-5-remove", Service.ELEVENLABS, KeyState.CONNECTED, removing = true)

    // --- Dictionary

    private fun dictionary(name: String, entries: List<Entry>, search: String = "") =
        page(name, Tab.SETTINGS) { DictionaryScreen(entries, search, it, SnackbarHostState()) }

    @Test fun words() = dictionary("dictionary-1", WORDS)

    @Test fun noWords() = dictionary("dictionary-2-empty", emptyList())

    @Test fun searching() = dictionary("dictionary-3-search", WORDS, "py")

    @Test fun swiping() {
        show { Frame(Tab.SETTINGS, {}) { DictionaryScreen(WORDS, "", it) } }
        compose.onNodeWithText("PyTorch").performTouchInput {
            down(center)
            repeat(5) { moveBy(Offset(-40f, 0f)) }
        }
        picture("dictionary-4-swipe")
    }

    @Test fun newWord() {
        show {
            Frame(Tab.SETTINGS, {}) { DictionaryScreen(WORDS, "", it) }
            Sheet("Add a word", {}) { EntrySheetContent(Entry("", ""), WORDS) }
        }
        // Says what is missing. Not a touch, which would leave a ripple in the picture.
        compose.onNodeWithText("Save").performSemanticsAction(SemanticsActions.OnClick)
        picture("dictionary-5-add")
    }

    @Test fun editWord() {
        show {
            Frame(Tab.SETTINGS, {}) { DictionaryScreen(WORDS, "", it) }
            Sheet("Edit word", {}) { EntrySheetContent(WORDS[0], WORDS.drop(1)) }
        }
        picture("dictionary-6-edit")
    }

    private companion object {
        val WORDS = listOf(
            Entry("pie torch", "PyTorch"), Entry("chha", "cha"), Entry("e-sewa", "eSewa"), Entry("cloud code", "Claude Code"),
            Entry("bhat bhateni", "Bhat-Bhateni"), Entry("fast api", "FastAPI"), Entry("new road", "New Road"),
        )
        val VOICE = List(SoundBars.COUNT) { 1.5 + 8.5 * Math.abs(Math.sin(it * 0.9) * Math.sin(it * 0.35 + 0.4)) }
    }
}

private const val PHONE = "w393dp-h851dp-normal-long-notround-notnight-xhdpi"
