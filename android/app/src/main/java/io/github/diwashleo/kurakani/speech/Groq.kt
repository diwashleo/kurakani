package io.github.diwashleo.kurakani.speech

import io.github.diwashleo.kurakani.data.KeySource
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.Settings
import io.github.diwashleo.kurakani.data.SettingsSource
import io.github.diwashleo.kurakani.data.groqModels
import io.github.diwashleo.kurakani.text.Shared
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** What Whisper wrote, and how sure it is that nobody spoke: 0 to 1. */
data class Heard(val text: String, val noSpeech: Double)

/** English speech to text, and the cleanup. The same as kurakani/groq_speech.py and cleanup.py. */
class Groq(
    private val keys: KeySource,
    private val settings: SettingsSource,
    private val url: () -> String = { Shared.table("groq").getString("url") },
) {
    /** Groq retires models now and then. Then the next one is used and remembered. */
    private inner class Model(val spares: List<String>, val now: (Settings) -> String, val set: (Settings, String) -> Settings) {
        @Volatile
        var pause: Pair<String, Pause>? = null

        fun <T> use(seconds: Double, build: (String, Request.Builder) -> Request, read: (String) -> T): T {
            val key = key()
            pause?.let { (of, pause) ->
                if (of == key && pause.active) throw SpeechException(Problem.LIMIT_REACHED, LIMIT)
            }
            fun ask(model: String): T =
                read(send(key, seconds, { pause = key to it }) { build(model, it) })

            val model = now(settings.now)
            return try {
                ask(model)
            } catch (error: SpeechException) {
                if (error.problem != Problem.MODEL_GONE) throw error
                val available = models(key)
                if (model in available) throw error // not retired
                val spare = spares.firstOrNull { it != model && it in available } ?: throw SpeechException(
                    Problem.MODEL_GONE, "A Groq model was retired. Update Kurakani to fix this."
                )
                settings.change { set(it, spare) }
                ask(spare)
            }
        }
    }

    private val speechModel =
        Model(groqModels("speech_models"), { it.groqSpeechModel }, { all, new -> all.copy(groqSpeechModel = new) })
    private val cleanupModel =
        Model(groqModels("cleanup_models"), { it.groqCleanupModel }, { all, new -> all.copy(groqCleanupModel = new) })

    private fun key(): String = keys.get(Service.GROQ) ?: throw SpeechException(Problem.NO_KEY, "Add your Groq key first.")

    /** Raises a SpeechException. */
    fun hear(audio: ByteArray, hint: String): Heard {
        val wav = Wav.of(audio)
        val seconds = SPEECH_SECONDS + audio.size / ElevenLabs.BYTES_PER_SECOND / 4
        return speechModel.use(seconds, { model, request ->
            val form = MultipartBody.Builder().setType(MultipartBody.FORM)
                .addFormDataPart("model", model)
                .addFormDataPart("language", "en")
                .addFormDataPart("response_format", "verbose_json")
                .addFormDataPart("temperature", "0")
            if (hint.isNotEmpty()) form.addFormDataPart("prompt", hint)
            form.addFormDataPart("file", "dictation.wav", wav.toRequestBody("audio/wav".toMediaType()))
            request.url(url() + "/audio/transcriptions").post(form.build()).build()
        }) { answer ->
            val json = JSONObject(answer)
            val text = json.getString("text").trim()
            val segments = json.optJSONArray("segments") ?: JSONArray()
            val noSpeech = (0 until segments.length()).maxOfOrNull { segments.getJSONObject(it).optDouble("no_speech_prob", 0.0) }
            Heard(text, if (text.isEmpty()) 1.0 else noSpeech ?: 0.0)
        }
    }

    /** The cleaned text, not checked. Raises a SpeechException. */
    fun clean(raw: String): String = cleanupModel.use(CLEANUP_SECONDS, { model, request ->
        val body = JSONObject()
            .put("model", model)
            .put("messages", JSONArray()
                .put(JSONObject().put("role", "system").put("content", Shared.cleanupPrompt))
                .put(JSONObject().put("role", "user").put("content", raw)))
            .put("temperature", 0)
        if ("gpt-oss" in model) body.put("reasoning_effort", "low").put("include_reasoning", false)
        request.url(url() + "/chat/completions")
            .post(body.toString().toRequestBody("application/json".toMediaType())).build()
    }) { answer ->
        val choice = JSONObject(answer).getJSONArray("choices").getJSONObject(0)
        if (choice.optString("finish_reason") == "length") throw SpeechException(Problem.OTHER, "The answer was cut off.")
        choice.getJSONObject("message").getString("content").replace(thinking, "").trim()
    }

    /** One line for each model, as in the settings of the desktop app. Only asks for the list
     * of models: no audio or text is sent. */
    fun test(): String {
        val available = models(key())
        speechModel.pause = null
        cleanupModel.pause = null
        return listOf("Speech" to speechModel, "Cleanup" to cleanupModel).joinToString("\n") { (label, model) ->
            val name = model.now(settings.now)
            val spare = model.spares.firstOrNull { it != name && it in available }
            label + ": " + when {
                name in available -> "working"
                spare != null -> "retired, $spare will be used"
                else -> "retired. Update Kurakani"
            }
        }
    }

    private fun models(key: String): Set<String> {
        val answer = send(key, CLEANUP_SECONDS) { it.url(url() + "/models").build() }
        return try {
            val data = JSONObject(answer).getJSONArray("data")
            (0 until data.length()).map { data.getJSONObject(it).getString("id") }.toSet()
        } catch (_: JSONException) {
            throw SpeechException(Problem.OTHER, UNEXPECTED)
        }
    }

    private fun send(
        key: String, seconds: Double, onLimit: (Pause) -> Unit = {}, build: (Request.Builder) -> Request,
    ): String {
        val request = build(Request.Builder().header("Authorization", "Bearer $key"))
        return Http.send(NAME, request, seconds) { response, answer ->
            when {
                response.code == 200 -> answer
                response.code == 429 -> {
                    onLimit(Pause().apply { start(Http.retryAfter(response)) })
                    throw SpeechException(Problem.LIMIT_REACHED, LIMIT)
                }
                response.code == 401 ->
                    throw SpeechException(Problem.KEY_REJECTED, "Groq rejected your key. Add it again in the settings.")
                response.code == 404 || codeOf(answer) in setOf("model_decommissioned", "model_not_found") ->
                    throw SpeechException(Problem.MODEL_GONE, "Groq does not have this model.")
                else -> throw SpeechException(Problem.OTHER, "Groq does not work right now (error ${response.code}).")
            }
        }
    }

    private fun codeOf(answer: String): String =
        runCatching { JSONObject(answer).getJSONObject("error").optString("code") }.getOrDefault("")

    companion object {
        const val NAME = "Groq"
        private const val SPEECH_SECONDS = 10.0
        private const val CLEANUP_SECONDS = 5.0 // the desktop waits 3, but mobile internet is slower
        private const val LIMIT = "The free limit of your Groq account is reached. Try again later."
        private const val UNEXPECTED = "Groq sent an unexpected answer."
        private val thinking = Regex("<think>[\\s\\S]*?(</think>|$)")
    }
}

/** 16 kHz mono 16-bit WAV, built in memory. */
internal object Wav {
    fun of(pcm: ByteArray): ByteArray {
        val header = java.nio.ByteBuffer.allocate(44).order(java.nio.ByteOrder.LITTLE_ENDIAN)
        header.put("RIFF".toByteArray()).putInt(36 + pcm.size).put("WAVEfmt ".toByteArray())
        header.putInt(16).putShort(1).putShort(1).putInt(16_000).putInt(32_000).putShort(2).putShort(16)
        header.put("data".toByteArray()).putInt(pcm.size)
        return header.array() + pcm
    }
}
