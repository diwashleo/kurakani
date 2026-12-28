package io.github.diwashleo.kurakani.watch

import android.content.Context
import android.os.Debug
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit
import java.util.regex.PatternSyntaxException

/**
 * What happened to Kurakani on this phone: starts, stops and errors with their times. Never what
 * was said or typed, never a key, and never what is on the screen or in which app. It stays on
 * the phone, unless the user sends it. Any thread.
 */
object Diary {
    private const val LONGEST = 200_000L // bytes. Then the older half goes.
    private const val SAME_ERROR = 5 // times for each process, so that one error does not push out the rest
    private val writer = ThreadPoolExecutor(1, 1, 5, TimeUnit.SECONDS, LinkedBlockingQueue()).apply { allowCoreThreadTimeOut(true) }
    private val seen = HashMap<String, Int>()

    @Volatile
    private var file: File? = null

    fun open(context: Context) {
        file = File(context.filesDir, "diary.txt")
    }

    fun add(line: String) {
        val dated = dated(line)
        runCatching { writer.execute { write(dated) } }
    }

    /** Something went wrong, but Kurakani goes on. */
    fun error(where: String, error: Throwable) {
        val times = synchronized(seen) {
            val key = "$where ${error.javaClass.name}"
            (seen[key] ?: 0).plus(1).also { seen[key] = it }
        }
        if (times <= SAME_ERROR) add("ERROR caught in $where (time $times): ${describe(error)}")
    }

    /** Before the process ends, so it does not leave it to another thread. */
    fun crash(thread: Thread, error: Throwable) = write(dated("CRASH in thread ${thread.name}: ${describe(error)}\n  ${memory()}"))

    fun read(): String {
        runCatching { writer.submit {}.get(2, TimeUnit.SECONDS) } // what is still on its way
        return runCatching { file?.readText() }.getOrNull().orEmpty()
    }

    @Synchronized
    private fun write(text: String) {
        val file = file ?: return
        try {
            if (file.length() > LONGEST) {
                val lines = file.readLines()
                file.writeText(lines.drop(lines.size / 2).joinToString("\n", postfix = "\n"))
            }
            file.appendText(text + "\n")
        } catch (_: Exception) {
            // The phone is full. Kurakani works without this.
        }
    }

    fun time(at: Long): String = SimpleDateFormat("yyyy-MM-dd HH:mm:ss Z", Locale.US).format(Date(at))

    private fun dated(line: String) = "${time(System.currentTimeMillis())}  $line"

    fun memory(): String {
        val java = Runtime.getRuntime().let { it.totalMemory() - it.freeMemory() } shr 20
        return "memory: java $java MB, native ${Debug.getNativeHeapAllocatedSize() shr 20} MB, threads ${Thread.activeCount()}"
    }

    /** The whole error with where it came from, without words of the user that it may quote. */
    fun describe(error: Throwable): String = buildString {
        var one: Throwable? = error
        var depth = 0
        while (one != null && depth < 5) {
            if (depth > 0) append("\n  caused by ")
            append(one.javaClass.name)
            safeMessage(one)?.let { append(": ").append(it) }
            one.stackTrace.take(40).forEach { append("\n    at ").append(it) }
            one = one.cause.takeIf { it !== one }
            depth++
        }
    }

    /** Some errors quote the text they stumbled over. Those lose their message. */
    fun safeMessage(error: Throwable): String? {
        val message = error.message ?: return null
        val quotes = error is NumberFormatException || error is PatternSyntaxException || error.javaClass.name.startsWith("org.json")
        if (quotes || message.any { it.code > 126 }) return "(message left out)"
        return clean(message)
    }

    fun clean(text: String): String = text
        .replace(Regex("\"[^\"]*\""), "\"...\"")
        .replace(Regex("""\bg?sk_[^\s,;]*"""), "(key)")
        .take(600)
}

/** One bad moment must not end the whole app, and with it the bubble. */
inline fun safely(where: String, block: () -> Unit) {
    try {
        block()
    } catch (error: Throwable) {
        Diary.error(where, error)
    }
}
