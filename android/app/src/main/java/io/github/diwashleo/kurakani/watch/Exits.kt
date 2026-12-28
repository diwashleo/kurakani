package io.github.diwashleo.kurakani.watch

import android.app.ActivityManager
import android.app.ApplicationExitInfo
import android.content.Context
import android.os.Build
import androidx.annotation.RequiresApi
import androidx.core.content.edit

/** Why Kurakani ended the last times. Android remembers it, even if Kurakani was killed at once. */
object Exits {
    /** Writes the new ones into the diary. Reads files, so not on the main thread. */
    fun note(context: Context) {
        if (Build.VERSION.SDK_INT < 30) return
        val file = context.getSharedPreferences("watch", Context.MODE_PRIVATE)
        val known = file.getLong("last_exit", 0)
        val exits = context.getSystemService(ActivityManager::class.java).getHistoricalProcessExitReasons(null, 0, 16)
        val new = exits.filter { it.timestamp > known }.sortedBy { it.timestamp }
        for (exit in new) Diary.add("BEFORE THIS: ${describe(exit)}")
        new.lastOrNull()?.let { last -> file.edit { putLong("last_exit", last.timestamp) } }
    }

    /** Android gives this back if the process is killed: the last thing that is known about it. */
    fun leaveNote(context: Context, note: String) {
        if (Build.VERSION.SDK_INT < 30) return
        safely("leaving a note") {
            context.getSystemService(ActivityManager::class.java).setProcessStateSummary(note.toByteArray().copyOf(minOf(128, note.length)))
        }
    }

    @RequiresApi(30)
    private fun describe(exit: ApplicationExitInfo): String = buildString {
        append("the process ${exit.pid} ended at ${Diary.time(exit.timestamp)}: ${reason(exit.reason)}")
        append(", status ${exit.status}, importance ${exit.importance}, memory ${exit.pss / 1024} MB (rss ${exit.rss / 1024})")
        exit.description?.let { append("\n  Android says: ${Diary.clean(it)}") }
        exit.processStateSummary?.let { append("\n  it was: ${it.toString(Charsets.UTF_8)}") }
        if (exit.reason == ApplicationExitInfo.REASON_ANR) append(mainThread(exit))
    }

    /** What the main thread did when it did not answer. */
    @RequiresApi(30)
    private fun mainThread(exit: ApplicationExitInfo): String = runCatching {
        exit.traceInputStream?.bufferedReader()?.useLines { lines ->
            lines.dropWhile { !it.startsWith("\"main\"") }.takeWhile { it.isNotBlank() }
                .filter { it.trimStart().startsWith("at ") || it.trimStart().startsWith("- ") || it.trimStart().startsWith("native:") }
                .take(40).joinToString("") { "\n    ${it.trim()}" }
        }
    }.getOrNull().orEmpty()

    fun reason(number: Int): String = when (number) {
        1 -> "Kurakani ended itself"
        2 -> "killed by a signal"
        3 -> "KILLED BY THE PHONE, because it needed memory"
        4 -> "CRASH"
        5 -> "CRASH in native code"
        6 -> "DID NOT ANSWER (ANR)"
        7 -> "could not start"
        8 -> "a permission was taken away or changed"
        9 -> "KILLED BY THE PHONE, because it used too much"
        10 -> "stopped by the user or the phone (force stop, or removed from the recent apps)"
        11 -> "the user of the phone was stopped"
        12 -> "something it needed has ended"
        13 -> "KILLED BY THE PHONE, for another reason"
        14 -> "KILLED BY THE PHONE while it was frozen"
        15 -> "a part of the app was turned on or off"
        16 -> "a new version was installed"
        else -> "unknown reason $number"
    }
}
