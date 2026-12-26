package io.github.diwashleo.kurakani.speech

import io.github.diwashleo.kurakani.data.KeySource
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.text.Letters
import io.github.diwashleo.kurakani.text.Repeats
import io.github.diwashleo.kurakani.text.Shared
import io.github.diwashleo.kurakani.text.Writing
import io.github.diwashleo.kurakani.text.map
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import org.json.JSONException
import org.json.JSONObject

/**
 * Speech to text with ElevenLabs Scribe: Nepali and English, also mixed in one sentence. The
 * same as kurakani/scribe.py. The audio goes there from memory and is never written to a file.
 */
class ElevenLabs(private val keys: KeySource, private val url: () -> String = { Shared.table("elevenlabs").getString("url") }) {
    @Volatile
    private var pause: Pair<String, Pause>? = null // for which key
    private var why: SpeechException? = null

    /** Raises a SpeechException. */
    fun hear(audio: ByteArray): String {
        val key = keys.get(Service.ELEVENLABS)
            ?: throw SpeechException(Problem.NO_KEY, "Add your ElevenLabs key first.")
        pause?.let { (of, pause) -> if (of == key && pause.active) throw why!! }
        var text = ask(key, audio, form)
        val stuck = Repeats.cutRunaway(text) != text
        if (stuck || (Letters.foreignLetters(text) > 0 && !Letters.isOneWordOfANeighbour(text))) {
            // Asks once more, for Nepali only.
            val again = try {
                ask(key, audio, form - "secondary_language_codes")
            } catch (_: SpeechException) {
                ""
            }
            if (again.isNotEmpty() && wrongLetters(again) < wrongLetters(text)) text = again
        }
        return Writing.fromElevenLabs(text)
    }

    private fun wrongLetters(text: String): Int {
        val kept = Repeats.cutRunaway(text)
        return text.codePointCount(0, text.length) - kept.codePointCount(0, kept.length) + Letters.foreignLetters(kept)
    }

    private fun ask(key: String, audio: ByteArray, form: Map<String, String>): String {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
        form.forEach { (name, value) -> body.addFormDataPart(name, value) }
        body.addFormDataPart("file", "dictation.pcm", audio.toRequestBody("application/octet-stream".toMediaType()))
        val request = Request.Builder().url(url()).header("xi-api-key", key).post(body.build()).build()
        val seconds = SECONDS + audio.size / BYTES_PER_SECOND / 4 // for the upload
        return Http.send(NAME, request, seconds) { response, answer ->
            if (response.code != 200) throw refusal(key, response, answer)
            try {
                JSONObject(answer).getString("text").trim()
            } catch (_: JSONException) {
                throw SpeechException(Problem.OTHER, "ElevenLabs sent an unexpected answer.")
            }
        }
    }

    private fun refusal(key: String, response: Response, answer: String): SpeechException {
        val status = statusOf(answer)
        fun block(seconds: Double, problem: Problem, message: String): SpeechException {
            val error = SpeechException(problem, message)
            why = error
            pause = key to Pause().apply { start(seconds) }
            return error
        }
        return when {
            status == "quota_exceeded" || response.code == 402 -> // also comes as a 401
                block(BLOCKED_SECONDS, Problem.LIMIT_REACHED, "The free limit of your ElevenLabs account is used up.")
            status == "missing_permissions" ->
                block(BLOCKED_SECONDS, Problem.KEY_REJECTED, "Your ElevenLabs key has no access to Speech to Text.")
            response.code == 401 || "api_key" in status ->
                block(BLOCKED_SECONDS, Problem.KEY_REJECTED, "ElevenLabs rejected your key. Add it again in the settings.")
            response.code == 429 ->
                block(Http.retryAfter(response), Problem.LIMIT_REACHED, "ElevenLabs is busy or got too many requests. Try again in a minute.")
            else -> SpeechException(Problem.OTHER, "ElevenLabs does not work right now (error ${response.code}).")
        }
    }

    /** The short name of an error, such as "quota_exceeded", or "". */
    private fun statusOf(answer: String): String = try {
        val detail = JSONObject(answer).getJSONObject("detail")
        detail.optString("status").ifEmpty { detail.optString("code") }
    } catch (_: JSONException) {
        ""
    }

    /** Sends one second of silence. Raises a SpeechException if the key does not work. */
    fun test() {
        pause = null
        hear(ByteArray(BYTES_PER_SECOND.toInt()))
    }

    companion object {
        const val NAME = "ElevenLabs"
        const val BYTES_PER_SECOND = 32_000.0 // 16 kHz, 16 bits
        private const val SECONDS = 10.0
        private const val BLOCKED_SECONDS = 3600.0
        internal val form: Map<String, String> by lazy { Shared.table("elevenlabs").map("form") }
    }
}
