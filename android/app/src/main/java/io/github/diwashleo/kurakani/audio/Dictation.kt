package io.github.diwashleo.kurakani.audio

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import io.github.diwashleo.kurakani.bubble.Levels
import io.github.diwashleo.kurakani.speech.Speech
import io.github.diwashleo.kurakani.watch.Diary
import io.github.diwashleo.kurakani.watch.Watch
import io.github.diwashleo.kurakani.watch.safely
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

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
    private var work: Work? = null
    private var count = 0

    /** Who the dictation that is going on belongs to. */
    var owner: Client? = null
        private set
    private val timeUp = Runnable {
        val client = owner
        finish()
        safely("the end of the time") { client?.onMessage(Message("Kurakani stops after 5 minutes. Here is what you said until now.")) }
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
        val new = Work(newRecorder(), speech, levels::add)
        work = new
        _state.value = State.LISTENING
        main.postDelayed(timeUp, LONGEST_MS)
        Watch.phase(context, "listening, dictation ${++count}")
        ListeningService.begin(context, new)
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
        val work = work ?: return
        val client = owner
        end()
        _state.value = State.PROCESSING
        val since = SystemClock.elapsedRealtime()
        ListeningService.finish(work) { outcome ->
            owner = null
            _state.value = State.IDLE
            Diary.add("Dictation $count: ${outcome.how}, after ${SystemClock.elapsedRealtime() - since} ms. ${Diary.memory()}")
            Watch.phase(context, "idle after dictation $count")
            if (outcome.text.isNotEmpty()) {
                safely("handing over the text") { client?.onText(outcome.text) }
                onSuccess()
            }
            outcome.message?.let { client?.onMessage(it) }
        }
    }

    /** Forgets what was said. */
    fun cancel() {
        val work = work ?: return
        end()
        ListeningService.cancel(work)
        owner = null
        _state.value = State.IDLE
    }

    private fun end() {
        main.removeCallbacks(timeUp)
        work = null
    }

    private companion object {
        const val LONGEST_MS = 5 * 60 * 1000L
    }
}
