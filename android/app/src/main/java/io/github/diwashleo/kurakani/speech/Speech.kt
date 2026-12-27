package io.github.diwashleo.kurakani.speech

import io.github.diwashleo.kurakani.data.KeySource
import io.github.diwashleo.kurakani.data.Language
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.SettingsSource
import io.github.diwashleo.kurakani.text.EnglishCleanup
import io.github.diwashleo.kurakani.text.EnglishLetters
import io.github.diwashleo.kurakani.text.Guard
import io.github.diwashleo.kurakani.text.NepaliCleanup
import io.github.diwashleo.kurakani.text.Repeats
import io.github.diwashleo.kurakani.text.Vocabulary
import io.github.diwashleo.kurakani.text.Writing
import org.json.JSONException

/** What to type, maybe nothing, and something the user should know. */
data class Written(val text: String, val notice: String? = null)

/** From recorded audio to the text that is typed. Blocks, so not on the main thread. */
class Speech(private val keys: KeySource, private val settings: SettingsSource) {
    var elevenLabs = ElevenLabs(keys)
        internal set
    var groq = Groq(keys, settings)
        internal set

    /** Told whether a service took the key, so that the settings can show it. Any thread. */
    var onKeyUsed: (service: Service, accepted: Boolean) -> Unit = { _, _ -> }

    /** Nepali needs ElevenLabs. English goes to Groq if there is a key. Each is the other's
     * replacement, but Groq understands only English. */
    private fun order(): List<Service> {
        val order = when (settings.now.language) {
            Language.AUTOMATIC -> listOf(Service.ELEVENLABS, Service.GROQ)
            Language.ENGLISH -> listOf(Service.GROQ, Service.ELEVENLABS)
        }
        return order.filter(keys::has)
    }

    fun hasKey(): Boolean = order().isNotEmpty()

    /** audio is 16 kHz mono, 16 bits. Raises a SpeechException with a message for the user. */
    fun write(audio: ByteArray): Written {
        val order = order()
        if (order.isEmpty()) throw SpeechException(Problem.NO_KEY, NO_KEY)
        var first: SpeechException? = null
        for (service in order) {
            val heard = try {
                expectingJson(service.title) { hear(service, audio) }
            } catch (error: SpeechException) {
                if (error.problem == Problem.KEY_REJECTED) onKeyUsed(service, false)
                if (first == null) first = error
                continue
            }
            onKeyUsed(service, true)
            val notice = first?.let { notice(it) }
            return Written(finish(heard), notice)
        }
        throw first!!
    }

    private fun notice(error: SpeechException): String? = when {
        settings.now.language == Language.AUTOMATIC ->
            "${error.message} Until it works again, Kurakani understands English only."
        error.problem == Problem.KEY_REJECTED || error.problem == Problem.MODEL_GONE -> error.message
        else -> null
    }

    private fun hear(service: Service, audio: ByteArray): String = when (service) {
        Service.ELEVENLABS -> elevenLabs.hear(audio)
        Service.GROQ -> {
            val hint = Vocabulary.buildHint(settings.now.dictionary.map { it.right })
            val heard = groq.hear(audio, hint)
            val text = Repeats.cutRunaway(heard.text)
            if (Vocabulary.isEcho(text, hint, heard.noSpeech)) "" else text
        }
    }

    private fun finish(heard: String): String {
        val now = settings.now
        val cleaned = if (now.cleanUp) clean(heard) else heard
        return if (cleaned.isEmpty()) "" else Writing.finish(cleaned, now.romanized, now.dictionary)
    }

    private fun clean(raw: String): String {
        // Groq is made for English here, and Nepali text is never sent there.
        if (EnglishLetters.hasDevanagari(raw)) return NepaliCleanup.clean(raw)
        val byRules = EnglishCleanup.clean(raw)
        if (byRules.isEmpty() || !keys.has(Service.GROQ)) return byRules
        return try {
            val text = expectingJson("Groq") { groq.clean(raw) }
            if (Guard.whyRejected(raw, text) == null) text else byRules
        } catch (error: SpeechException) {
            if (error.problem == Problem.KEY_REJECTED) onKeyUsed(Service.GROQ, false)
            byRules
        }
    }

    private fun <T> expectingJson(service: String, ask: () -> T): T = try {
        ask()
    } catch (_: JSONException) {
        throw SpeechException(Problem.OTHER, "$service sent an unexpected answer.")
    }

    companion object {
        const val NO_KEY = "Add your ElevenLabs or Groq key first."
    }
}
