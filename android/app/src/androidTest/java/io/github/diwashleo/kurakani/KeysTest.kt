package io.github.diwashleo.kurakani

import android.content.Context
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import io.github.diwashleo.kurakani.data.Keys
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.SettingsStore
import io.github.diwashleo.kurakani.text.Entry
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

@RunWith(AndroidJUnit4::class)
class KeysTest {
    private val context: Context = InstrumentationRegistry.getInstrumentation().targetContext

    @After fun forget() = Keys(context).let { keys -> Service.entries.forEach(keys::remove) }

    @Test fun keysAreEncrypted() {
        val key = "sk_made_up_0123456789"
        val keys = Keys(context)
        keys.save(Service.ELEVENLABS, key)
        assertEquals(setOf(Service.ELEVENLABS), keys.saved.value)
        assertEquals(key, Keys(context).get(Service.ELEVENLABS)) // after a restart

        Thread.sleep(1000) // the file is written in the background
        val files = File(context.applicationInfo.dataDir).walk().filter { it.isFile }.toList()
        assertTrue(files.any { it.name == "keys.xml" })
        for (file in files) assertFalse(file.path, key in file.readBytes().toString(Charsets.ISO_8859_1))

        keys.remove(Service.ELEVENLABS)
        assertNull(Keys(context).get(Service.ELEVENLABS))
    }

    @Test fun settingsAreKept() {
        val before = SettingsStore(context).now
        val new = before.copy(romanized = false, bubbleSize = 1.3f, dictionary = listOf(Entry("राम", "RAM \"x\"")))
        SettingsStore(context).change { new }
        assertEquals(new, SettingsStore(context).now)
        SettingsStore(context).change { before }
    }
}
