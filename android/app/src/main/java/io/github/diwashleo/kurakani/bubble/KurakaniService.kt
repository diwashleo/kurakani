package io.github.diwashleo.kurakani.bubble

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.graphics.Rect
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import io.github.diwashleo.kurakani.kurakani
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** The field that has the cursor. node is null if the app does not describe its fields. */
class Target(val app: String, val node: AccessibilityNodeInfo?)

/**
 * Shows the bubble while the keyboard is open in a text field. It looks at the windows and at
 * the field with the cursor, never at other fields, and keeps and sends nothing of that.
 */
class KurakaniService : AccessibilityService() {
    private val main = Handler(Looper.getMainLooper())
    private var bubble: Bubble? = null
    private val refresh = Runnable { refresh() }

    override fun onServiceConnected() {
        bubble = Bubble(this)
        _running.value = true
        kurakani.settings.change { it.copy(wasOn = true) }
        look()
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent) {
        look() // the event itself is not read
    }

    private fun look() {
        main.removeCallbacks(refresh)
        main.postDelayed(refresh, 60)
        main.postDelayed(refresh, 450) // once more when the keyboard has stopped moving
    }

    override fun onInterrupt() {}

    override fun onUnbind(intent: Intent?): Boolean {
        close()
        return super.onUnbind(intent)
    }

    override fun onDestroy() {
        close()
        super.onDestroy()
    }

    private fun close() {
        main.removeCallbacksAndMessages(null)
        bubble?.close()
        bubble = null
        _running.value = false
    }

    private fun refresh() {
        val bubble = bubble ?: return
        val pause = kurakani.settings.now.pauseLeft()
        if (pause > 0) main.postDelayed(refresh, pause) // comes back even if nothing else happens
        val top = if (pause == 0L && Settings.canDrawOverlays(this)) keyboardTop() else null
        val target = if (top != null) findTarget() else null
        if (top != null && target != null) bubble.show(top, target.app) else bubble.hide()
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
