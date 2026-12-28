package io.github.diwashleo.kurakani.audio

import io.github.diwashleo.kurakani.speech.Problem
import io.github.diwashleo.kurakani.speech.Speech
import io.github.diwashleo.kurakani.speech.SpeechException
import io.github.diwashleo.kurakani.watch.Diary

/** What came out of one dictation. how is for the diary and has none of the words. */
class Outcome(val text: String, val message: Message?, val how: String)

/** One dictation, from the microphone to the text. ListeningService runs it, away from the bubble. */
class Work(private val recorder: Recorder, private val speech: Speech, private val onLevel: (Float) -> Unit) {
    private var begun = false
    private var over = false

    /** Starts to record, the first time it is called. Any thread. */
    @Synchronized
    fun begin() {
        if (begun || over) return
        begun = true
        try {
            recorder.start(onLevel)
        } catch (error: Throwable) {
            Diary.error("starting the microphone", error)
        }
    }

    @Synchronized
    fun cancel() {
        over = true
        try {
            if (begun) recorder.cancel()
        } catch (error: Throwable) {
            Diary.error("cancelling the microphone", error)
        }
    }

    /** Ends the recording and writes what was said. Blocks. Never raises an error. */
    fun write(): Outcome = try {
        synchronized(this) { over = true }
        val recording = if (begun) recorder.stop() else Recording(ByteArray(0), blocked = true)
        val seconds = recording.audio.size / 32_000
        val problem = problemWith(recording)
        if (problem != null) {
            Outcome("", Message(problem), "$seconds s of sound, but nothing to write (microphone blocked: ${recording.blocked})")
        } else {
            val written = speech.write(recording.audio)
            val message = written.notice?.let { Message(it) } ?: Message(NOTHING).takeIf { written.text.isEmpty() }
            Outcome(written.text, message, "$seconds s of sound, ${if (written.text.isEmpty()) "no words" else "written"}")
        }
    } catch (error: SpeechException) {
        val inSettings = error.problem in setOf(Problem.NO_KEY, Problem.KEY_REJECTED, Problem.LIMIT_REACHED)
        Outcome("", Message(error.message!!, if (inSettings) Message.Page.SETTINGS else null), "problem ${error.problem}")
    } catch (error: Throwable) { // also if there is not enough memory
        Diary.error("a dictation", error)
        Outcome("", Message("Something went wrong (${error.javaClass.simpleName}). Please try again."), "error")
    }

    private fun problemWith(recording: Recording): String? = when {
        recording.audio.isEmpty() || Sound.isSilent(recording.audio) ->
            if (recording.blocked) "Another app is using the microphone, or Android has turned it off."
            else "The microphone only delivers silence. Is it turned off in the quick settings?"
        !Sound.mayHaveSpeech(recording.audio) -> NOTHING
        else -> null
    }

    private companion object {
        const val NOTHING = "Nothing was heard. Please try again."
    }
}
