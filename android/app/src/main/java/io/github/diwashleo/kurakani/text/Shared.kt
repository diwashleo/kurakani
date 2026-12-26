package io.github.diwashleo.kurakani.text

import org.json.JSONArray
import org.json.JSONObject
import java.io.InputStream

/**
 * The data that the desktop and the Android app have in common, from the folder "shared"
 * of the repository: the word lists, the tables of the rules, the prompt and the services.
 */
object Shared {
    /** Opens a file of that folder. Set once, before anything here is used. */
    @Volatile
    lateinit var open: (String) -> InputStream

    fun read(name: String): String = open(name).use { it.readBytes().toString(Charsets.UTF_8) }

    val rules: JSONObject by lazy { JSONObject(read("rules.json")) }
    val cleanupPrompt: String by lazy { read("cleanup-prompt.txt").trim() }

    fun table(name: String): JSONObject = rules.getJSONObject(name)
}

internal fun JSONArray.strings(): List<String> = List(length()) { getString(it) }

internal fun JSONObject.list(name: String): List<String> = getJSONArray(name).strings()

internal fun JSONObject.map(name: String): Map<String, String> {
    val table = getJSONObject(name)
    return table.keys().asSequence().associateWith { table.getString(it) }
}
