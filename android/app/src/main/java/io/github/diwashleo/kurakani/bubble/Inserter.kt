package io.github.diwashleo.kurakani.bubble

import android.accessibilityservice.InputMethod
import android.content.ClipData
import android.content.ClipDescription
import android.content.ClipboardManager
import android.os.Build
import android.os.Bundle
import android.os.PersistableBundle
import android.text.Spanned
import android.view.accessibility.AccessibilityNodeInfo
import androidx.annotation.RequiresApi

/**
 * Types text at the cursor, and never replaces what is there. It reads no more than it needs:
 * a few characters before the cursor, or on Android 12 and older, the text of that one field.
 * Nothing of it is kept.
 */
class Inserter(private val service: KurakaniService) {
    enum class Result { TYPED, COPIED }

    /** Blocks for a moment, so not on the main thread. app is where the user started. */
    fun insert(text: String, app: String): Result {
        val target = service.findTarget()
        if (target != null && target.app == app) {
            if (Build.VERSION.SDK_INT >= 33 && typeAsKeyboard(text)) return Result.TYPED
            val node = target.node
            if (node != null && (setText(node, text) || paste(node, text))) return Result.TYPED
        }
        copy(text)
        return Result.COPIED
    }

    /** Android 13 and later: like a keyboard, which works in nearly every app. */
    @RequiresApi(33)
    private fun typeAsKeyboard(text: String): Boolean {
        val method = service.inputMethod?.takeIf { it.currentInputStarted } ?: return false
        val connection = method.currentInputConnection ?: return false
        val before = connection.look()
        if (before != null && before.selectionStart != before.selectionEnd && before.offset >= 0) {
            val end = before.offset + maxOf(before.selectionStart, before.selectionEnd)
            connection.setSelection(end, end)
        }
        val left = before?.let { it.text.take(maxOf(it.selectionStart, it.selectionEnd).coerceIn(0, it.text.length)) }
        connection.commitText(spaced(left, text), 1, null)
        // An app that does not say what is in its field cannot be checked.
        if (before == null) return true
        repeat(10) {
            Thread.sleep(50)
            val now = connection.look() ?: return true
            if (now.text.toString() != before.text.toString() || now.offset != before.offset ||
                now.selectionEnd != before.selectionEnd
            ) {
                return true
            }
        }
        return false
    }

    @RequiresApi(33)
    private fun InputMethod.AccessibilityInputConnection.look() = getSurroundingText(LOOK_BACK, 0, 0)

    /** Android 12 and older: the text of the field with the new text in it. */
    private fun setText(node: AccessibilityNodeInfo, text: String): Boolean {
        node.refresh()
        val old = if (node.isShowingHintText) "" else node.text ?: ""
        // Formatted text would lose its format, so that is pasted.
        if (old is Spanned && old.getSpans(0, old.length, Any::class.java).isNotEmpty()) return false
        val cursor = if (old.isEmpty()) 0 else maxOf(node.textSelectionStart, node.textSelectionEnd)
        if (cursor !in 0..old.length || old.length > LONGEST) return false
        val added = spaced(old.subSequence(0, cursor), text)
        val new = old.substring(0, cursor) + added + old.substring(cursor)
        val done = node.performAction(
            AccessibilityNodeInfo.ACTION_SET_TEXT,
            Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, new) },
        )
        if (!done) return false
        Thread.sleep(50)
        node.refresh()
        if (node.text?.toString() == old.toString() && old.toString() != new) return false
        moveCursor(node, cursor + added.length)
        return true
    }

    private fun paste(node: AccessibilityNodeInfo, text: String): Boolean {
        val start = node.textSelectionStart
        val end = node.textSelectionEnd
        if (start != end && !moveCursor(node, maxOf(start, end))) return false // it would be replaced
        val left = node.text?.takeIf { !node.isShowingHintText && end in 0..it.length }?.subSequence(0, maxOf(start, end))
        copy(spaced(left, text))
        return node.performAction(AccessibilityNodeInfo.ACTION_PASTE)
    }

    private fun moveCursor(node: AccessibilityNodeInfo, at: Int): Boolean = node.performAction(
        AccessibilityNodeInfo.ACTION_SET_SELECTION,
        Bundle().apply {
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, at)
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, at)
        },
    )

    /** Android does not let Kurakani read the clipboard, so what was there cannot be put back. */
    private fun copy(text: String) {
        val clip = ClipData.newPlainText("Kurakani", text)
        if (Build.VERSION.SDK_INT >= 33) {
            clip.description.extras = PersistableBundle().apply { putBoolean(ClipDescription.EXTRA_IS_SENSITIVE, true) }
        }
        service.getSystemService(ClipboardManager::class.java).setPrimaryClip(clip)
    }

    companion object {
        private const val LOOK_BACK = 20
        private const val LONGEST = 20_000

        /** With a space first if it would stick to the word or sentence before it. */
        fun spaced(left: CharSequence?, text: String): String {
            val last = left?.lastOrNull() ?: return text
            val sticks = !last.isWhitespace() && last !in "([{“‘\"'/@#-_" && text.firstOrNull()?.isLetterOrDigit() == true
            return if (sticks) " $text" else text
        }
    }
}
