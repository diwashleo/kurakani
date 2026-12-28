package io.github.diwashleo.kurakani.audio

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Process
import io.github.diwashleo.kurakani.watch.Diary
import java.io.ByteArrayOutputStream
import kotlin.concurrent.thread
import kotlin.math.sqrt

/** One recording. The sound only ever lives in memory. */
interface Recorder {
    /** onLevel gets the loudness (RMS, 0 to 1) of every 10 ms, on another thread. */
    fun start(onLevel: (Float) -> Unit)

    /** Ends it and returns 16 kHz mono 16-bit samples. Blocks for a moment. */
    fun stop(): Recording

    fun cancel()
}

/** blocked: Android or another app kept the microphone away. */
class Recording(val audio: ByteArray, val blocked: Boolean)

class Microphone : Recorder {
    private val sound = ByteArrayOutputStream()
    private var thread: Thread? = null

    @Volatile
    private var ending = false

    @Volatile
    private var cancelled = false

    @Volatile
    private var blocked = false

    override fun start(onLevel: (Float) -> Unit) {
        thread = thread(name = "microphone") {
            Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
            try {
                record(onLevel)
            } catch (error: Throwable) { // also if there is not enough memory
                Diary.error("the microphone", error)
                blocked = true
            }
        }
    }

    override fun stop(): Recording {
        ending = true
        thread?.join(2000)
        cancelled = true // if it hangs, it must not go on for ever
        return Recording(synchronized(sound) { sound.toByteArray() }, blocked)
    }

    override fun cancel() {
        cancelled = true
    }

    @SuppressLint("MissingPermission") // checked by Dictation
    private fun record(onLevel: (Float) -> Unit) {
        val size = maxOf(
            AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), RATE,
        )
        val record = AudioRecord(
            MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE,
            AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, size,
        )
        try {
            if (record.state != AudioRecord.STATE_INITIALIZED) {
                blocked = true
                return
            }
            record.startRecording()
            if (record.recordingState != AudioRecord.RECORDSTATE_RECORDING) {
                blocked = true
                return
            }
            val samples = ShortArray(FRAME)
            // The end of the last word is still on its way when the user lets go.
            var after = TAIL_FRAMES
            while (!cancelled && !(ending && after-- <= 0)) {
                val count = record.read(samples, 0, FRAME)
                if (count <= 0) {
                    blocked = true
                    break
                }
                synchronized(sound) {
                    for (i in 0 until count) {
                        sound.write(samples[i].toInt() and 0xff)
                        sound.write(samples[i].toInt() shr 8)
                    }
                }
                if (!ending) onLevel(Sound.loudness(samples, count))
            }
            if (record.activeRecordingConfiguration?.isClientSilenced == true) blocked = true
            record.stop()
        } finally {
            record.release()
        }
    }

    companion object {
        const val RATE = 16_000
        const val FRAME = 160 // 10 ms
        private const val TAIL_FRAMES = 15
    }
}

object Sound {
    fun loudness(samples: ShortArray, count: Int): Float {
        var sum = 0.0
        for (i in 0 until count) sum += (samples[i] / 32768.0).let { it * it }
        return sqrt(sum / maxOf(1, count)).toFloat()
    }

    fun isSilent(audio: ByteArray): Boolean = audio.all { it.toInt() == 0 }

    /**
     * Whether someone may have spoken. Speech goes up and down, while a quiet room stays the
     * same. Rather yes than no: a dictation must not get lost.
     */
    fun mayHaveSpeech(audio: ByteArray): Boolean {
        val frame = Microphone.FRAME * 3 // 30 ms
        val samples = ShortArray(audio.size / 2) {
            ((audio[2 * it].toInt() and 0xff) or (audio[2 * it + 1].toInt() shl 8)).toShort()
        }
        val levels = (0 until samples.size / frame)
            .map { loudness(samples.copyOfRange(it * frame, (it + 1) * frame), frame) }.sorted()
        if (levels.size < 5) return false
        val loud = levels[levels.size * 95 / 100]
        val quiet = levels[levels.size / 10]
        return loud >= 0.02f || (loud >= 0.002f && loud >= 1.7f * quiet)
    }
}
