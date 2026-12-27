package io.github.diwashleo.kurakani

import android.app.Application
import android.content.Context
import io.github.diwashleo.kurakani.audio.Dictation
import io.github.diwashleo.kurakani.data.Keys
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.SettingsStore
import io.github.diwashleo.kurakani.speech.Speech
import io.github.diwashleo.kurakani.text.Shared
import io.github.diwashleo.kurakani.text.Writing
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
        Shared.open = { assets.open(it) }
        keys = Keys(this)
        settings = SettingsStore(this)
        speech = Speech(keys, settings)
        speech.onKeyUsed = ::remember
        dictation = Dictation(this, speech) { settings.change { it.copy(dictated = true) } }
        // Reads the word lists now, so that the first dictation does not wait for them.
        thread(name = "word lists", priority = Thread.MIN_PRIORITY) {
            Writing.finish(Writing.fromElevenLabs("नमस्ते"), romanized = true, entries = emptyList())
        }
    }

    /** Whether a service took its key the last time. */
    fun remember(service: Service, accepted: Boolean) = settings.change {
        it.copy(refusedKeys = if (accepted) it.refusedKeys - service else it.refusedKeys + service)
    }
}

val Context.kurakani: KurakaniApp get() = applicationContext as KurakaniApp
