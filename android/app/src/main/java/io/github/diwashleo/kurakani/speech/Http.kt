package io.github.diwashleo.kurakani.speech

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import java.io.IOException
import java.io.InterruptedIOException
import java.net.UnknownHostException
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

enum class Problem { NO_KEY, NO_INTERNET, TOO_SLOW, KEY_REJECTED, LIMIT_REACHED, MODEL_GONE, OTHER }

/** The message is for the user. It never contains a key or anything that was said. */
class SpeechException(val problem: Problem, message: String) : Exception(message)

internal object Http {
    // Reuses the connection, which is faster, and tries again if that one was closed.
    private val client = OkHttpClient.Builder().followRedirects(false).followSslRedirects(false).build()

    /** The limit is for everything, from looking up the address to the last byte. */
    fun <T> send(service: String, request: Request, seconds: Double, read: (Response, String) -> T): T {
        val call = client.newBuilder()
            .callTimeout((seconds * 1000).toLong(), TimeUnit.MILLISECONDS)
            .connectTimeout(0, TimeUnit.SECONDS)
            .readTimeout(0, TimeUnit.SECONDS)
            .writeTimeout(0, TimeUnit.SECONDS)
            .build()
            .newCall(request)
        try {
            call.execute().use { return read(it, it.body?.string().orEmpty()) }
        } catch (_: UnknownHostException) {
            throw SpeechException(Problem.NO_INTERNET, "There is no internet connection.")
        } catch (_: InterruptedIOException) {
            throw SpeechException(Problem.TOO_SLOW, "$service took too long to answer. Is your internet slow?")
        } catch (_: IOException) {
            // Without the details, which might quote the request.
            throw SpeechException(Problem.NO_INTERNET, "Could not connect to $service. Check your internet connection.")
        }
    }

    /** Frees their memory. */
    fun forgetConnections() {
        thread(name = "connections") { runCatching { client.connectionPool.evictAll() } }
    }

    /** Seconds to wait, from a Retry-After header. */
    fun retryAfter(response: Response, normal: Double = 60.0): Double {
        val value = response.header("Retry-After") ?: return normal
        value.toDoubleOrNull()?.let { return maxOf(1.0, it) }
        val date = response.headers.getDate("Retry-After") ?: return normal
        return maxOf(1.0, (date.time - System.currentTimeMillis()) / 1000.0)
    }
}

/** After a refusal, when to try again. Until then nothing is sent in vain. */
internal class Pause {
    @Volatile
    private var until = 0L

    fun start(seconds: Double) {
        until = System.nanoTime() + (seconds * 1e9).toLong()
    }

    val active: Boolean get() = until != 0L && until - System.nanoTime() > 0
}
