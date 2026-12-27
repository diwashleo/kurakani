package io.github.diwashleo.kurakani

import android.app.UiAutomation
import android.os.Build
import android.os.ParcelFileDescriptor
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Configurator
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.UiObject2
import androidx.test.uiautomator.Until
import io.github.diwashleo.kurakani.audio.Message
import io.github.diwashleo.kurakani.bubble.KurakaniService
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.Settings
import io.github.diwashleo.kurakani.ui.MainActivity
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/** The screens of the app itself, with pictures to look at. */
@RunWith(AndroidJUnit4::class)
class ScreensTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val app = instrumentation.targetContext.kurakani
    private lateinit var device: UiDevice

    @Before fun setUp() {
        Configurator.getInstance().uiAutomationFlags = UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES
        device = UiDevice.getInstance(instrumentation)
        Service.entries.forEach(app.keys::remove)
        app.settings.change { Settings() }
        shell("settings put secure enabled_accessibility_services none")
    }

    @After fun tearDown() {
        shell("cmd uimode night no")
        device.pressHome()
    }

    /** Fails and says which command it was, instead of waiting for ever. */
    private fun shell(command: String) {
        val done = CountDownLatch(1)
        thread(isDaemon = true, name = "shell") {
            runCatching {
                instrumentation.getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES)
                    .executeShellCommand(command)
                    .let { ParcelFileDescriptor.AutoCloseInputStream(it).use { out -> out.readBytes() } }
                done.countDown()
            }
        }
        assertTrue("No answer to: $command", done.await(60, TimeUnit.SECONDS))
    }

    private fun picture(name: String) {
        device.waitForIdle()
        Thread.sleep(700)
        shell("screencap -p /data/local/tmp/kurakani-$name.png")
    }

    /** Again if the way to the home screen was still going on. */
    private fun open(page: Message.Page) {
        repeat(3) {
            // Without -W, which can wait for ever if the colors change while the app opens.
            shell("am start -n ${app.packageName}/${MainActivity::class.java.name} -f 0x14000000 --es page ${page.name}")
            device.waitForIdle()
            if (device.wait(Until.hasObject(By.pkg(app.packageName).text("Try it")), 10_000)) {
                Thread.sleep(500)
                return
            }
        }
    }

    private fun find(text: String) = checkNotNull(device.wait(Until.findObject(By.text(text)), 10_000)) {
        shell("screencap -p /data/local/tmp/kurakani-failed-screens.png")
        "\"$text\" is not on the screen"
    }

    /** Scrolls down until it is there, in small steps so that it is not passed. */
    private fun scrollTo(text: String): UiObject2 {
        repeat(40) {
            // What the bar at the bottom covers cannot be tapped.
            device.findObject(By.text(text))?.takeIf { it.visibleCenter.y < device.displayHeight * 0.83 }?.let { return it }
            val x = device.displayWidth / 2
            device.swipe(x, device.displayHeight * 60 / 100, x, device.displayHeight * 45 / 100, 80)
            device.waitForIdle()
            Thread.sleep(300)
        }
        shell("screencap -p /data/local/tmp/kurakani-failed-scroll.png")
        throw AssertionError("\"$text\" is not on the page")
    }

    @Test fun setup() {
        open(Message.Page.SETUP)
        find("Set up Kurakani")
        find("Add your key") // the first thing to do
        picture("a-setup")
        scrollTo("Turn it on")
        picture("b-setup-below")
        scrollTo("Turn it on").click()
        // First Kurakani explains it, and nothing happens without a yes.
        find("How Kurakani uses the Accessibility service")
        picture("c-disclosure")
        find("No, thanks").click()
        assertFalse(app.settings.now.agreed)
    }

    /** Who comes back from the settings of Android without the switch being on gets help. */
    @Test fun blocked() {
        assumeTrue(Build.VERSION.SDK_INT >= 33)
        app.settings.change { it.copy(agreed = true) }
        open(Message.Page.SETUP)
        scrollTo("Turn it on").click()
        assertTrue(device.wait(Until.gone(By.pkg(app.packageName)), 10_000))
        open(Message.Page.SETUP)
        scrollTo("Show me how to allow it")
        picture("n-tried")
        scrollTo("Show me how to allow it").click()
        find("If Android blocks it")
        picture("o-blocked")
        find("Open App info").click()
        assertNotNull(device.wait(Until.findObject(By.pkg("com.android.settings")), 10_000))
        picture("p-app-info")
        // Closes by itself as soon as Android allows it.
        open(Message.Page.SETUP)
        find("If Android blocks it")
        shell("settings put secure enabled_accessibility_services ${app.packageName}/${KurakaniService::class.java.name}")
        shell("settings put secure accessibility_enabled 1")
        assertTrue(device.wait(Until.gone(By.text("If Android blocks it")), 15_000))
    }

    @Test fun tryIt() {
        open(Message.Page.SETUP)
        find("Try it").click()
        val speak = checkNotNull(device.wait(Until.findObject(By.desc("Speak")), 10_000))
        picture("e-try")
        speak.click()
        assertNotNull(device.wait(Until.findObject(By.textStartsWith("Open Set")), 10_000))
        picture("f-try-message")
    }

    @Test fun settings() {
        open(Message.Page.SETUP)
        find("Settings").click()
        find("Nepali text")
        picture("g-settings")
        find("नेपाली").click()
        find("भोलि office मा meeting छ")
        assertFalse(app.settings.now.romanized)
        scrollTo("Pause bubble for 1 hour").click()
        device.wait(Until.findObject(By.textStartsWith("It comes back at")), 10_000)
        assertTrue(app.settings.now.pauseLeft() > Settings.PAUSE_MS / 2)
        picture("h-settings-middle")
        val before = app.settings.now.dictionary.size
        scrollTo("Your words").click()
        find("Add a word").click()
        find("When Kurakani writes")
        val fields = device.findObjects(By.clazz("android.widget.EditText"))
        fields[0].text = "pie torch"
        fields[1].text = "PyTorch"
        picture("i-dictionary")
        find("Save").click()
        device.wait(Until.gone(By.text("Save")), 5000)
        assertEquals(before + 1, app.settings.now.dictionary.size)
        assertEquals("PyTorch", app.settings.now.dictionary.last().right)
        dictionary()
        assertEquals(before + 1, app.settings.now.dictionary.size)
        leaveTheDictionary()
        scrollTo("Privacy").click()
        find("Your voice")
        picture("j-privacy")
    }

    /** Swipes the new word away and takes it back. */
    private fun dictionary() {
        find("Search").text = "pytorch"
        val row = find("PyTorch").visibleCenter
        val size = app.settings.now.dictionary.size
        for (attempt in 1..3) { // a slow emulator may miss a swipe
            device.swipe(device.displayWidth * 9 / 10, row.y, device.displayWidth / 20, row.y, 12)
            if (device.wait(Until.hasObject(By.text("Undo")), 4000)) break
        }
        find("Undo")
        picture("i-dictionary-undo")
        assertEquals(size - 1, app.settings.now.dictionary.size)
        find("Undo").click()
        find("PyTorch")
    }

    private fun leaveTheDictionary() {
        repeat(3) { // the first time may only close the keyboard
            if (!device.hasObject(By.text("Add a word"))) return
            device.pressBack()
            device.waitForIdle()
            Thread.sleep(700)
        }
    }

    @Test fun keySheet() {
        open(Message.Page.SETTINGS) // goes to the keys, because messages about them lead here
        find("Not added")
        find("ElevenLabs").click()
        find("ElevenLabs key")
        device.findObject(By.clazz("android.widget.EditText")).text = "not a key"
        find("Save and test").click()
        checkNotNull(device.wait(Until.findObject(By.textStartsWith("That is not an ElevenLabs key")), 10_000))
        picture("m-key-sheet")
        assertTrue(app.keys.saved.value.isEmpty())
    }

    @Test fun inTheDark() {
        shell("cmd uimode night yes")
        open(Message.Page.SETUP)
        find("Set up Kurakani")
        picture("k-dark-setup")
        find("Settings").click()
        find("Nepali text")
        picture("l-dark-settings")
    }
}
