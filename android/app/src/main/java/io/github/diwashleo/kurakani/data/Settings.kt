package io.github.diwashleo.kurakani.data

import android.content.Context
import androidx.core.content.edit
import io.github.diwashleo.kurakani.text.Dictionary
import io.github.diwashleo.kurakani.text.Entry
import io.github.diwashleo.kurakani.text.Shared
import io.github.diwashleo.kurakani.text.strings
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import org.json.JSONArray
import org.json.JSONObject

enum class Language { AUTOMATIC, ENGLISH }

data class Settings(
    val language: Language = Language.AUTOMATIC,
    /** Write Nepali as "namaste" and not as नमस्ते. */
    val romanized: Boolean = true,
    val cleanUp: Boolean = true,
    /** 1 is the normal size of the bubble. */
    val bubbleSize: Float = 1f,
    /** Where the bubble is: 0 is the left edge and 1 the right one, and dp above the keyboard. */
    val bubbleAcross: Float = 1f,
    val bubbleAbove: Float = 72f,
    val dictionary: List<Entry> = emptyList(),
    val groqSpeechModel: String = groqModels("speech_models").first(),
    val groqCleanupModel: String = groqModels("cleanup_models").first(),
    /** Whether the user has agreed to how the accessibility service is used. */
    val agreed: Boolean = false,
    /** Whether the accessibility service has ever run. If it is off now, the phone or the user turned it off. */
    val wasOn: Boolean = false,
    /** Whether the user has done what keeps the app running on a Xiaomi phone. */
    val keptOn: Boolean = false,
    /** Whether a dictation has ever worked, here or in another app. */
    val dictated: Boolean = false,
    /** The bubble stays away until then, in milliseconds since 1970. */
    val pausedUntil: Long = 0,
    /** The services that refused their key the last time. */
    val refusedKeys: Set<Service> = emptySet(),
) {
    /** Milliseconds until the bubble comes back. A clock that was changed cannot make it longer. */
    fun pauseLeft(now: Long = System.currentTimeMillis()): Long = (pausedUntil - now).takeIf { it in 1..PAUSE_MS } ?: 0

    companion object {
        const val PAUSE_MS = 60 * 60 * 1000L
    }
}

/** What replaces a retired Groq model, best first. */
fun groqModels(kind: String): List<String> = Shared.table("groq").getJSONArray(kind).strings()

interface SettingsSource {
    val now: Settings
    fun change(edit: (Settings) -> Settings)
}

class SettingsStore(context: Context) : SettingsSource {
    private val file = context.getSharedPreferences("settings", Context.MODE_PRIVATE)
    private val _all = MutableStateFlow(read())
    val all: StateFlow<Settings> = _all
    override val now: Settings get() = _all.value

    @Synchronized
    override fun change(edit: (Settings) -> Settings) {
        val new = edit(now)
        if (new == now) return
        _all.value = new
        file.edit {
            putString("language", new.language.name)
            putBoolean("romanized", new.romanized)
            putBoolean("clean_up", new.cleanUp)
            putFloat("bubble_size", new.bubbleSize)
            putFloat("bubble_across", new.bubbleAcross)
            putFloat("bubble_above", new.bubbleAbove)
            putString("dictionary", write(new.dictionary))
            putString("groq_speech_model", new.groqSpeechModel)
            putString("groq_cleanup_model", new.groqCleanupModel)
            putBoolean("agreed", new.agreed)
            putBoolean("was_on", new.wasOn)
            putBoolean("kept_on", new.keptOn)
            putBoolean("dictated", new.dictated)
            putLong("paused_until", new.pausedUntil)
            putStringSet("refused_keys", new.refusedKeys.map { it.name }.toSet())
        }
    }

    private fun read(): Settings {
        val normal = Settings()
        return Settings(
            language = Language.entries.find { it.name == file.getString("language", null) } ?: normal.language,
            romanized = file.getBoolean("romanized", normal.romanized),
            cleanUp = file.getBoolean("clean_up", normal.cleanUp),
            bubbleSize = file.getFloat("bubble_size", normal.bubbleSize),
            bubbleAcross = file.getFloat("bubble_across", normal.bubbleAcross),
            bubbleAbove = file.getFloat("bubble_above", normal.bubbleAbove),
            dictionary = file.getString("dictionary", null)?.let(::parse) ?: Dictionary.examples,
            groqSpeechModel = file.getString("groq_speech_model", null) ?: normal.groqSpeechModel,
            groqCleanupModel = file.getString("groq_cleanup_model", null) ?: normal.groqCleanupModel,
            agreed = file.getBoolean("agreed", normal.agreed),
            wasOn = file.getBoolean("was_on", normal.wasOn),
            keptOn = file.getBoolean("kept_on", normal.keptOn),
            dictated = file.getBoolean("dictated", normal.dictated),
            pausedUntil = file.getLong("paused_until", normal.pausedUntil),
            refusedKeys = file.getStringSet("refused_keys", null).orEmpty()
                .mapNotNull { name -> Service.entries.find { it.name == name } }.toSet(),
        )
    }

    /** The same format as in the config file of the desktop app. */
    private fun write(entries: List<Entry>): String =
        JSONArray(entries.map { JSONObject().put("wrong", it.wrong).put("right", it.right) }).toString()

    private fun parse(text: String): List<Entry>? = runCatching {
        val list = JSONArray(text)
        List(list.length()) { i -> list.getJSONObject(i).let { Entry(it.getString("wrong"), it.getString("right")) } }
    }.getOrNull()
}
