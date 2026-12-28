package io.github.diwashleo.kurakani

import android.app.UiAutomation
import android.content.ComponentName
import android.content.ContextWrapper
import android.content.Intent
import android.content.pm.PackageManager
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.view.InputDevice
import android.view.MotionEvent
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Configurator
import androidx.test.uiautomator.StaleObjectException
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.UiObject2
import androidx.test.uiautomator.Until
import io.github.diwashleo.kurakani.audio.Dictation
import io.github.diwashleo.kurakani.audio.Message
import io.github.diwashleo.kurakani.audio.Microphone
import io.github.diwashleo.kurakani.audio.Recorder
import io.github.diwashleo.kurakani.audio.Recording
import io.github.diwashleo.kurakani.bubble.KurakaniService
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.Settings
import io.github.diwashleo.kurakani.data.SettingsStore
import io.github.diwashleo.kurakani.speech.ElevenLabs
import io.github.diwashleo.kurakani.speech.Groq
import io.github.diwashleo.kurakani.ui.MainActivity
import io.github.diwashleo.kurakani.watch.Report
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.json.JSONObject
import java.util.regex.Pattern
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import kotlin.math.sin

/** The bubble in another app, from the first tap to the text in the field. Only the voice and
 * the servers are pretended. */
@RunWith(AndroidJUnit4::class)
class BubbleTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val app = instrumentation.targetContext.kurakani
    private val other: String = instrumentation.context.packageName
    private lateinit var device: UiDevice
    private val server = MockWebServer()

    @Volatile private var heard = "नमस्ते मिटिङ"
    @Volatile private var delay = 0L
    @Volatile private var recorded: Recording? = null

    @Before fun setUp() {
        // Otherwise the test would turn off every accessibility service.
        Configurator.getInstance().uiAutomationFlags = UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES
        device = UiDevice.getInstance(instrumentation)
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest) =
                MockResponse().setBody(JSONObject().put("text", heard).toString()).setHeadersDelay(delay, TimeUnit.MILLISECONDS)
        }
        server.start()
        val at = server.url("/").toString()
        app.speech.elevenLabs = ElevenLabs(app.keys) { at }
        app.speech.groq = Groq(app.keys, app.settings) { at }
        app.keys.save(Service.ELEVENLABS, "sk_made_up")
        app.settings.change { Settings(bubbleSize = 1f) }
        app.dictation.newRecorder = ::PretendVoice

        shell("pm grant ${app.packageName} android.permission.RECORD_AUDIO")
        shell("appops set ${app.packageName} SYSTEM_ALERT_WINDOW allow")
        shell("settings put secure show_ime_with_hard_keyboard 1")
        shell("settings put secure enabled_accessibility_services ${ComponentName(app, KurakaniService::class.java).flattenToString()}")
        shell("settings put secure accessibility_enabled 1")
        waitFor("the accessibility service") { KurakaniService.running.value }
        app.startActivity(
            Intent().setClassName(other, "io.github.diwashleo.kurakani.HostActivity")
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
        )
        assertNotNull("the other app", device.wait(Until.findObject(By.desc("message")), 15_000))
        device.waitForIdle()
    }

    @After fun tearDown() {
        instrumentation.runOnMainSync { app.dictation.cancel() }
        app.keys.remove(Service.ELEVENLABS)
        server.shutdown()
        device.pressHome()
    }

    private fun shell(command: String): String = instrumentation
        .getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES).executeShellCommand(command)
        .let { ParcelFileDescriptor.AutoCloseInputStream(it).use { out -> out.readBytes().decodeToString() } }

    private fun picture(name: String) = shell("screencap -p /data/local/tmp/kurakani-$name.png")

    private fun waitFor(what: String, seconds: Int = 15, isTrue: () -> Boolean) {
        val end = SystemClock.uptimeMillis() + seconds * 1000
        while (!isTrue()) {
            if (SystemClock.uptimeMillis() > end) {
                picture("failed-${what.replace(Regex("\\W+"), "-")}")
                throw AssertionError("Waited in vain for $what")
            }
            Thread.sleep(100)
        }
    }

    private fun bubble(look: String): UiObject2? = device.findObject(By.desc("Kurakani: $look"))

    private fun waitForBubble(look: String): UiObject2 {
        waitFor("bubble $look") { bubble(look) != null }
        return bubble(look)!!
    }

    /** Taps again if the keyboard does not open, which a slow emulator sometimes misses. */
    private fun open(field: String): UiObject2 {
        for (attempt in 1..3) {
            device.findObject(By.desc(field)).click()
            if (device.wait(Until.hasObject(By.pkg(KEYBOARD)), 5000)) break
        }
        return device.findObject(By.desc(field))
    }

    private companion object {
        val KEYBOARD: Pattern = Pattern.compile(".*inputmethod.*")
    }

    /** Null also if the field changes just while it is read. */
    private fun textOf(field: String): String? = try {
        device.findObject(By.desc(field))?.text
    } catch (_: StaleObjectException) {
        null
    }

    private fun dictate(field: String) {
        open(field)
        waitForBubble("speak")
        Thread.sleep(600) // until the keyboard has stopped moving
        waitForBubble("speak").click()
        waitForBubble("stop and type").click()
    }

    @Test fun tapToStartAndToStop() {
        assertNull("The bubble is there without a keyboard", bubble("speak"))
        delay = 1500
        open("message")
        waitForBubble("speak")
        Thread.sleep(800)
        picture("1-ready")
        waitForBubble("speak").click()
        val listening = waitForBubble("stop and type")
        Thread.sleep(1200)
        picture("2-listening")
        listening.click()
        waitForBubble("working")
        Thread.sleep(500)
        picture("3-working")
        waitFor("the text") { textOf("message") == "namaste meeting" }
        waitFor("the first success to be remembered") { app.settings.now.dictated }
        waitForBubble("speak")
        picture("4-typed")
        // The next words do not stick to the last ones.
        delay = 0
        heard = "भोलि"
        dictate("message")
        waitFor("the second text") { textOf("message") == "namaste meeting bholi" }
        device.pressBack()
        waitFor("the bubble to go") { bubble("speak") == null }
    }

    @Test fun setupCardAfterTheFirstDictation() {
        val next = "Open WhatsApp, Messenger or any app, and tap a text field."
        fun openSetup() = app.startActivity(MainActivity.open(app, Message.Page.SETUP))
        openSetup()
        waitFor("the card before") { device.hasObject(By.text("Try it here first")) }
        assertFalse(device.hasObject(By.text("Try it again")))
        assertTrue(device.hasObject(By.text(next)))
        picture("7-card-before")
        device.findObject(By.text("The bubble disappears?")).click()
        waitFor("the help") { device.hasObject(By.text("If the bubble disappears")) }
        picture("9-disappears")
        device.pressBack()
        waitFor("the help to go") { !device.hasObject(By.text("If the bubble disappears")) }
        // Nothing was heard, so this is not a success yet.
        heard = ""
        device.findObject(By.text("Try it here first")).click()
        speakInTheApp()
        waitFor("nothing heard") { device.hasObject(By.textStartsWith("Nothing was heard")) }
        assertFalse(app.settings.now.dictated)
        heard = "नमस्ते"
        speakInTheApp()
        waitFor("the words in the app") { device.hasObject(By.text("namaste")) }
        openSetup()
        waitFor("the card afterwards") { device.hasObject(By.text("Try it again")) }
        assertTrue(device.hasObject(By.text("All set")))
        assertTrue(device.hasObject(By.text(next)))
        assertFalse(device.hasObject(By.text("Try it here first")))
        picture("8-card-after")
        assertTrue("It is not saved", SettingsStore(app).now.dictated)
        device.findObject(By.text("Try it again")).click()
        waitFor("the page to try it") { device.hasObject(By.desc("Speak")) }
        device.findObject(By.text("Clear")).click()
    }

    private fun speakInTheApp() {
        for (button in listOf("Speak", "Stop")) {
            waitFor(button) { device.hasObject(By.desc(button)) }
            device.findObject(By.desc(button)).click()
        }
    }

    @Test fun holdWhileSpeaking() {
        open("message")
        val at = waitForBubble("speak").let { Thread.sleep(800); waitForBubble("speak").visibleCenter }
        val down = SystemClock.uptimeMillis()
        touch(MotionEvent.ACTION_DOWN, down, at.x, at.y)
        waitFor("listening") { app.dictation.state.value == Dictation.State.LISTENING }
        Thread.sleep(1500)
        assertEquals(Dictation.State.LISTENING, app.dictation.state.value)
        touch(MotionEvent.ACTION_UP, down, at.x, at.y)
        waitFor("the text") { textOf("message") == "namaste meeting" }
        assertEquals(Dictation.State.IDLE, app.dictation.state.value)
    }

    private fun touch(action: Int, down: Long, x: Int, y: Int) {
        val event = MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, x.toFloat(), y.toFloat(), 0)
        event.source = InputDevice.SOURCE_TOUCHSCREEN
        assertTrue(instrumentation.getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES).injectInputEvent(event, true))
        event.recycle()
    }

    @Test fun atTheCursor() {
        dictate("middle")
        waitFor("the text in the middle") { textOf("middle") == "Hello namaste meeting world" }
    }

    @Test fun reportHasNoWords() {
        dictate("middle")
        waitFor("the text in the middle") { textOf("middle") == "Hello namaste meeting world" }
        waitFor("the note about it") { "The text was typed" in Report.write(app) }
        val report = Report.write(app)
        for (secret in listOf("namaste", heard, "Hello", "sk_made_up", other)) assertFalse(secret, secret in report)
    }

    @Test fun nothingIsReplaced() {
        dictate("selected")
        waitFor("the text after the selection") { textOf("selected") == "one two namaste meeting three" }
    }

    @Test fun formattedText() {
        dictate("bold")
        waitFor("the pasted text") { textOf("bold") == "bold namaste meeting" }
    }

    @Test fun notForSecrets() {
        open("message")
        waitForBubble("speak")
        for (field in listOf("password", "pin")) {
            open(field)
            waitFor("the bubble to go from $field") { bubble("speak") == null }
            Thread.sleep(1500)
            assertNull(field, bubble("speak"))
        }
        picture("5-password")
        open("message")
        waitForBubble("speak")
    }

    @Test fun dragged() {
        open("message")
        waitForBubble("speak")
        Thread.sleep(800)
        val bubble = waitForBubble("speak")
        val from = bubble.visibleCenter
        device.swipe(from.x, from.y, device.displayWidth / 4, from.y - 200, 30)
        waitFor("the new place") { (bubble("speak")?.visibleCenter?.x ?: device.displayWidth) < device.displayWidth / 2 }
        assertEquals(Dictation.State.IDLE, app.dictation.state.value)
        assertTrue(app.settings.now.bubbleAcross < 0.5f)
        assertEquals("", textOf("message").orEmpty().removePrefix("Message"))
    }

    @Test fun cancelledFromElsewhere() {
        open("message")
        waitForBubble("speak").click()
        waitForBubble("stop and type")
        instrumentation.runOnMainSync { app.dictation.cancel() }
        open("middle")
        open("message")
        waitForBubble("speak")
    }

    @Test fun messageWithoutKey() {
        app.keys.remove(Service.ELEVENLABS)
        open("message")
        waitForBubble("speak").click()
        waitFor("the message") { device.hasObject(By.textContains("Add your ElevenLabs or Groq key first")) }
        assertFalse(app.settings.now.dictated)
        picture("6-no-key")
        // The message goes away after some seconds, which can be too soon for a slow emulator: then ask for it again.
        waitFor("the message to tap", 40) {
            val message = device.findObject(By.textContains("Add your ElevenLabs"))
            if (message == null) bubble("speak")?.click()
            message?.click()
            message != null
        }
        assertNotNull(device.wait(Until.findObject(By.text("Needed for Nepali")), 10_000))
    }

    @Test fun paused() {
        open("message")
        waitForBubble("speak")
        app.settings.change { it.copy(pausedUntil = System.currentTimeMillis() + Settings.PAUSE_MS) }
        open("middle")
        waitFor("the bubble to pause") { bubble("speak") == null }
        // Comes back when the time is over, though nothing else happens.
        app.settings.change { it.copy(pausedUntil = System.currentTimeMillis() + 6000) }
        open("message")
        Thread.sleep(2000)
        assertNull(bubble("speak"))
        waitForBubble("speak")
    }

    @Test fun messageWithoutInternet() {
        shell("cmd connectivity airplane-mode enable")
        shell("svc wifi disable")
        shell("svc data disable")
        try {
            var since = SystemClock.uptimeMillis()
            waitFor("no internet", 40) { // for good, as it changes to mobile data first
                val network = app.getSystemService(android.net.ConnectivityManager::class.java).activeNetwork
                if (network != null) since = SystemClock.uptimeMillis()
                SystemClock.uptimeMillis() - since > 4000
            }
            open("message")
            waitForBubble("speak").click()
            waitFor("the message") { device.hasObject(By.textContains("There is no internet connection")) }
        } finally {
            shell("cmd connectivity airplane-mode disable")
            shell("svc wifi enable")
            shell("svc data enable")
            waitFor("the internet", 60) {
                app.getSystemService(android.net.ConnectivityManager::class.java).activeNetwork != null
            }
        }
    }

    @Test fun messageWithoutMicrophone() {
        val refusing = object : ContextWrapper(app) {
            override fun checkSelfPermission(permission: String) = PackageManager.PERMISSION_DENIED
        }
        var message: Message? = null
        instrumentation.runOnMainSync {
            val started = Dictation(refusing, app.speech).start(object : Dictation.Client {
                override fun onText(text: String) = Unit
                override fun onMessage(message_: Message) { message = message_ }
            })
            assertFalse(started)
        }
        assertEquals(Message.Page.SETUP, message?.page)
        assertTrue("microphone" in message!!.text)
    }

    /** Android gives apps in the background only silence, unless they do it right. */
    @Test fun realMicrophoneFromAnotherApp() {
        app.dictation.newRecorder = { Watched(Microphone()) }
        open("message")
        waitForBubble("speak").click()
        waitForBubble("stop and type")
        Thread.sleep(2000)
        val services = shell("dumpsys activity services ${app.packageName}")
        waitForBubble("stop and type").click()
        waitFor("the recording") { recorded != null }
        assertFalse("Android has silenced the microphone", recorded!!.blocked)
        assertTrue("${recorded!!.audio.size} bytes", recorded!!.audio.size > 32_000)
        assertTrue(services, Regex("ListeningService[\\s\\S]*?isForeground=true").containsMatchIn(services))
    }

    /** Speech-like sound for the bars. */
    private class PretendVoice : Recorder {
        @Volatile private var going = true
        override fun start(onLevel: (Float) -> Unit) {
            thread {
                var i = 0
                while (going) {
                    onLevel((0.03 + 0.03 * sin(i++ * 0.13) * sin(i * 0.031)).toFloat())
                    Thread.sleep(10)
                }
            }
        }

        override fun stop(): Recording {
            going = false
            val audio = ByteArray(32_000) { i -> if (i % 2 == 1 && i / 4000 % 2 == 0 && i % 8 > 3) 8 else 0 }
            return Recording(audio, blocked = false)
        }

        override fun cancel() {
            going = false
        }
    }

    private inner class Watched(private val real: Recorder) : Recorder by real {
        override fun stop(): Recording = real.stop().also { recorded = it }
    }
}
