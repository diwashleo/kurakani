package io.github.diwashleo.kurakani

import android.app.Application
import android.content.Context
import android.os.Process
import io.github.diwashleo.kurakani.audio.Dictation
import io.github.diwashleo.kurakani.data.Keys
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.SettingsStore
import io.github.diwashleo.kurakani.speech.Http
import io.github.diwashleo.kurakani.speech.Speech
import io.github.diwashleo.kurakani.text.Shared
import io.github.diwashleo.kurakani.text.Writing
import io.github.diwashleo.kurakani.ui.Access
import io.github.diwashleo.kurakani.watch.CrashHandler
import io.github.diwashleo.kurakani.watch.Diary
import io.github.diwashleo.kurakani.watch.Exits
import io.github.diwashleo.kurakani.watch.Watch
import io.github.diwashleo.kurakani.watch.safely
import kotlin.concurrent.thread

class KurakaniApp : Application() {
    lateinit var keys: Keys
        private set
    lateinit var settings: SettingsStore
        private set
    lateinit var speech: Speech
        private set
    lateinit var dictation: Dictation
        private set

    override fun onCreate() {
        super.onCreate()
        Diary.open(this)
        Thread.setDefaultUncaughtExceptionHandler(CrashHandler(this, Thread.getDefaultUncaughtExceptionHandler()))
        Shared.open = { assets.open(it) }
        keys = Keys(this)
        settings = SettingsStore(this)
        speech = Speech(keys, settings)
        speech.onKeyUsed = ::remember
        dictation = Dictation(this, speech) { settings.change { it.copy(dictated = true) } }
        // Reads the word lists now, so that the first dictation does not wait for them.
        thread(name = "word lists", priority = Thread.MIN_PRIORITY) {
            safely("why it ended before") { Exits.note(this) }
            Diary.add("Process ${Process.myPid()} started, Kurakani ${BuildConfig.VERSION_NAME}. Accessibility is turned ${if (Access.accessibility(this)) "on" else "off"}")
            safely("reading the word lists") {
                Writing.finish(Writing.fromElevenLabs("नमस्ते"), romanized = true, entries = emptyList())
            }
        }
        Watch.checkSoon(this, if (Watch.afterUpdate(this)) "after an update" else "after the start")
    }

    /** Android wants memory back. */
    @Suppress("DEPRECATION") // newer versions of Android only tell some of these
    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        if (level == TRIM_MEMORY_UI_HIDDEN || level == lastWarning) return
        lastWarning = level
        val what = when (level) {
            TRIM_MEMORY_RUNNING_MODERATE -> "it starts to run low"
            TRIM_MEMORY_RUNNING_LOW -> "it is low"
            TRIM_MEMORY_RUNNING_CRITICAL -> "it is VERY low"
            else -> "level $level"
        }
        Diary.add("Memory warning from Android: $what. ${Diary.memory()}")
        Http.forgetConnections()
    }

    private var lastWarning = 0

    /** Whether a service took its key the last time. */
    fun remember(service: Service, accepted: Boolean) = settings.change {
        it.copy(refusedKeys = if (accepted) it.refusedKeys - service else it.refusedKeys + service)
    }
}

val Context.kurakani: KurakaniApp get() = applicationContext as KurakaniApp
