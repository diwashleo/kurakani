package io.github.diwashleo.kurakani.bubble

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.graphics.Rect
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.os.Process
import android.provider.Settings
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import io.github.diwashleo.kurakani.kurakani
import io.github.diwashleo.kurakani.watch.Diary
import io.github.diwashleo.kurakani.watch.Watch
import io.github.diwashleo.kurakani.watch.safely
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** The field that has the cursor. node is null if the app does not describe its fields. */
class Target(val app: String, val node: AccessibilityNodeInfo?)

/**
 * Shows the bubble while the keyboard is open in a text field, and types. It looks at the windows
 * and at the field with the cursor, never at other fields, and keeps and sends nothing of that.
 * Recording and everything else is done by ListeningService. An error here would end the bubble
 * for good, so none gets out.
 */
class KurakaniService : AccessibilityService() {
    private val main = Handler(Looper.getMainLooper())
    private var bubble: Bubble? = null
    private var looking: Looking? = null

    override fun onServiceConnected() = safely("connecting") {
        close() // Android may connect it twice
        bubble = Bubble(this)
        looking = Looking()
        _running.value = true
        kurakani.settings.change { it.copy(wasOn = true) }
        Diary.add("Service connected. ${Diary.memory()}")
        Watch.connected(this)
        Watch.phase(this, "service connected")
        looking?.soon()
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        looking?.soon() // the event itself is not read
    }

    override fun onInterrupt() {}

    override fun onUnbind(intent: Intent?): Boolean {
        safely("disconnecting") {
            val was = bubble != null
            close()
            if (was) Watch.disconnected(this)
        }
        return false
    }

    override fun onDestroy() {
        safely("ending the service") { close() }
        super.onDestroy()
    }

    private fun close() {
        looking?.end()
        looking = null
        bubble?.close()
        bubble = null
        _running.value = false
    }

    /**
     * Looks where the cursor is. That has to ask the other app, and Android waits up to 5 seconds
     * for its answer. So it has its own thread: if the main thread waited, Android would end Kurakani.
     */
    private inner class Looking {
        private val thread = HandlerThread("looking", Process.THREAD_PRIORITY_DISPLAY).apply { start() }
        private val handler = Handler(thread.looper)

        @Volatile
        private var ended = false

        private val now = Runnable(::look)
        private val later = Runnable(::look)
        private val afterPause = Runnable(::look)

        /** However many events come, it looks at most every 60 ms. */
        fun soon() {
            if (ended) return
            if (!handler.hasCallbacks(now)) handler.postDelayed(now, 60)
            handler.removeCallbacks(later)
            handler.postDelayed(later, 450) // once more when the keyboard has stopped moving
        }

        fun end() {
            ended = true
            handler.removeCallbacksAndMessages(null)
            thread.quitSafely()
        }

        private fun look() {
            safely("looking for the text field") { findOut() }
        }

        private fun findOut() {
            val pause = kurakani.settings.now.pauseLeft()
            if (pause > 0) { // comes back even if nothing else happens
                handler.removeCallbacks(afterPause)
                handler.postDelayed(afterPause, pause)
            }
            val top = if (pause == 0L && Settings.canDrawOverlays(this@KurakaniService)) keyboardTop() else null
            val app = if (top != null) findTarget()?.app else null
            main.post {
                safely("showing or hiding the bubble") {
                    if (!ended) if (top != null && app != null) bubble?.show(top, app) else bubble?.hide()
                }
            }
        }
    }

    /** Null if no keyboard is open. */
    private fun keyboardTop(): Int? {
        val keyboard = windows.firstOrNull { it.type == AccessibilityWindowInfo.TYPE_INPUT_METHOD } ?: return null
        val bounds = Rect().also(keyboard::getBoundsInScreen)
        if (bounds.isEmpty) return null
        val screen = Screen.of(this).height
        // Some keyboards have a window as large as the screen.
        return if (bounds.top < screen / 5) screen * 11 / 20 else bounds.top
    }

    /** Null if there is no field where the bubble belongs. Any thread. */
    fun findTarget(): Target? {
        val node = findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
        val editor = if (Build.VERSION.SDK_INT >= 33) {
            inputMethod?.takeIf { it.currentInputStarted }?.currentInputEditorInfo?.takeIf { it.inputType != 0 }
        } else {
            null
        }
        if (editor == null && node?.isEditable != true) return null
        val app = (editor?.packageName ?: node?.packageName ?: return null).toString()
        if (Places.isBankOrPayment(app)) return null
        if (node?.isPassword == true || Places.isPassword(node?.inputType ?: 0) || Places.isPassword(editor?.inputType ?: 0)) {
            return null
        }
        if (Places.soundsSecret(node?.viewIdResourceName?.substringAfter('/'), node?.hintText, editor?.hintText)) return null
        return Target(app, node?.takeIf { it.isEditable })
    }

    companion object {
        private val _running = MutableStateFlow(false)

        /** Whether the user has turned it on and Android has started it. */
        val running: StateFlow<Boolean> = _running
    }
}
