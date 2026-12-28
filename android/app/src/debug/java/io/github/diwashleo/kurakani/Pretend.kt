package io.github.diwashleo.kurakani

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import io.github.diwashleo.kurakani.audio.Microphone
import io.github.diwashleo.kurakani.audio.Recorder
import io.github.diwashleo.kurakani.audio.Recording
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.speech.ElevenLabs
import kotlin.concurrent.thread

/** For android/stress.py, and only in the app for the tests. Gives it a pretend voice and a
 * pretend ElevenLabs, while everything else runs as on a real phone. */
class Pretend : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        // Not on the main thread, or the test itself would make the app slow.
        val going = goAsync()
        thread {
            obey(context.kurakani, intent)
            Log.i("Pretend", "done ${intent.getStringExtra("id")}")
            going.finish()
        }
    }

    private fun obey(app: KurakaniApp, intent: Intent) {
        when (intent.getStringExtra("do")) {
            "setup" -> {
                val at = intent.getStringExtra("url")!!
                app.keys.save(Service.ELEVENLABS, "sk_made_up")
                app.speech.elevenLabs = ElevenLabs(app.keys) { at }
                app.dictation.newRecorder = ::Voice
            }
            "gc" -> repeat(3) {
                Runtime.getRuntime().gc()
                System.runFinalization()
            }
        }
    }

    /** Uses the real microphone, but what it heard is replaced. */
    private class Voice(private val real: Recorder = Microphone()) : Recorder by real {
        override fun stop(): Recording {
            val heard = real.stop()
            Log.i("Pretend", "heard ${heard.audio.size > 0} blocked ${heard.blocked}")
            val audio = ByteArray(64_000) { i -> if (i % 2 == 1 && i / 4000 % 2 == 0 && i % 8 > 3) 8 else 0 }
            return Recording(audio, blocked = false)
        }
    }
}
