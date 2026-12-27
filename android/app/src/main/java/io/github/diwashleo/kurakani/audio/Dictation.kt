package io.github.diwashleo.kurakani.audio

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.os.Handler
import android.os.Looper
import io.github.diwashleo.kurakani.bubble.Levels
import io.github.diwashleo.kurakani.speech.Problem
import io.github.diwashleo.kurakani.speech.Speech
import io.github.diwashleo.kurakani.speech.SpeechException
import io.github.diwashleo.kurakani.speech.Written
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.util.concurrent.Executors

/** Something to tell the user. page is where in the app it can be solved, if it can. */
data class Message(val text: String, val page: Page? = null) {
    enum class Page(val title: String) { SETUP("Setup"), SETTINGS("Settings") }
}

/**
 * One dictation after the other: idle, listening, processing, idle. Used by the bubble and by
 * the test area of the app. Only for the main thread.
 */
class Dictation(
    private val context: Context, private val speech: Speech, private val onSuccess: () -> Unit = {},
) {
    enum class State { IDLE, LISTENING, PROCESSING }

    /** Who started it, and gets the result. */
    interface Client {
        fun onText(text: String)
        fun onMessage(message: Message)
    }

    private val _state = MutableStateFlow(State.IDLE)
    val state: StateFlow<State> = _state
    val levels = Levels()

    /** The tests replace it. */
    var newRecorder: () -> Recorder = ::Microphone

    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()
    private var recorder: Recorder? = null

    /** Who the dictation that is going on belongs to. */
    var owner: Client? = null
        private set
    private val timeUp = Runnable {
        val client = owner
        finish()
        client?.onMessage(Message("Kurakani stops after 5 minutes. Here is what you said until now."))
    }

    /** Whether it is listening now. If not, the client was told why, or it is still busy. */
    fun start(client: Client): Boolean {
        if (_state.value != State.IDLE) return false
        val problem = problem()
        if (problem != null) {
            client.onMessage(problem)
            return false
        }
        owner = client
        levels.clear()
        ListeningService.start(context)
        recorder = newRecorder().also { it.start(levels::add) }
        main.postDelayed(timeUp, LONGEST_MS)
        _state.value = State.LISTENING
        return true
    }

    private fun problem(): Message? {
        if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            return Message("Kurakani is not allowed to use the microphone.", Message.Page.SETUP)
        }
        if (!speech.hasKey()) return Message(Speech.NO_KEY, Message.Page.SETTINGS)
        if (context.getSystemService(ConnectivityManager::class.java).activeNetwork == null) {
            return Message("There is no internet connection. Kurakani needs it to understand you.")
        }
        return null
    }

    /** Stops listening. The client gets the text a moment later. */
    fun finish() {
        val recorder = recorder ?: return
        val client = owner
        end()
        _state.value = State.PROCESSING
        worker.execute {
            var written = Written("")
            var message: Message? = null
            try {
                val recording = recorder.stop()
                main.post { ListeningService.stop() }
                val problem = problemWith(recording)
                if (problem != null) {
                    message = Message(problem)
                } else {
                    written = speech.write(recording.audio)
                    message = written.notice?.let { Message(it) }
                    if (written.text.isEmpty() && message == null) message = Message(NOTHING)
                }
            } catch (error: SpeechException) {
                val inSettings = error.problem in setOf(Problem.NO_KEY, Problem.KEY_REJECTED, Problem.LIMIT_REACHED)
                message = Message(error.message!!, if (inSettings) Message.Page.SETTINGS else null)
            } catch (error: Exception) {
                message = Message("Something went wrong (${error.javaClass.simpleName}). Please try again.")
            }
            main.post {
                owner = null
                _state.value = State.IDLE
                if (written.text.isNotEmpty()) {
                    client?.onText(written.text)
                    onSuccess()
                }
                message?.let { client?.onMessage(it) }
            }
        }
    }

    /** Forgets what was said. */
    fun cancel() {
        val recorder = recorder ?: return
        end()
        recorder.cancel()
        ListeningService.stop()
        owner = null
        _state.value = State.IDLE
    }

    private fun end() {
        main.removeCallbacks(timeUp)
        recorder = null
    }

    private fun problemWith(recording: Recording): String? = when {
        recording.audio.isEmpty() || Sound.isSilent(recording.audio) ->
            if (recording.blocked) "Another app is using the microphone, or Android has turned it off."
            else "The microphone only delivers silence. Is it turned off in the quick settings?"
        !Sound.mayHaveSpeech(recording.audio) -> NOTHING
        else -> null
    }

    private companion object {
        const val LONGEST_MS = 5 * 60 * 1000L
        const val NOTHING = "Nothing was heard. Please try again."
    }
}
