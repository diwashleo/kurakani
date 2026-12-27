package io.github.diwashleo.kurakani.data

import io.github.diwashleo.kurakani.speech.Http
import io.github.diwashleo.kurakani.speech.Problem
import io.github.diwashleo.kurakani.speech.SpeechException
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** Looks for a newer version on GitHub, only when the user asks for it. Nothing about the user
 * is sent, and nothing is downloaded: the page of the new version opens in the browser. */
object Updates {
    class Release(val version: String, val page: String)

    private const val LIST = "https://api.github.com/repos/diwashleo/kurakani/releases?per_page=30"
    private const val PAGES = "https://github.com/diwashleo/kurakani/releases/"
    private const val SECONDS = 10.0
    private val pattern = Regex("""v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})(?:-beta\.(\d{1,6}))?""")

    /** Null if there is nothing newer. Blocks. Raises a SpeechException with a message for the user. */
    fun look(current: String, url: String = LIST): Release? {
        val request = Request.Builder().url(url)
            .header("User-Agent", "Kurakani").header("Accept", "application/vnd.github+json").build()
        return Http.send("GitHub", request, SECONDS) { response, answer ->
            if (response.code != 200) throw SpeechException(Problem.OTHER, "GitHub does not answer right now. Try again later.")
            try {
                newest(JSONArray(answer), current)
            } catch (_: JSONException) {
                throw SpeechException(Problem.OTHER, "GitHub sent an unexpected answer. Try again later.")
            }
        }
    }

    /** The newest release with an app for Android. Test versions are only for those who have one. */
    fun newest(releases: JSONArray, current: String): Release? {
        val mine = numbers(current) ?: return null
        val testing = "-beta" in current
        return (0 until releases.length()).mapNotNull(releases::optJSONObject)
            .filter { !it.optBoolean("draft") && (testing || !it.optBoolean("prerelease")) && hasApp(it) }
            .mapNotNull { release -> numbers(release.optString("tag_name"))?.let { it to release } }
            .filter { (found, _) -> compare(found, mine) > 0 }
            .maxWithOrNull { a, b -> compare(a.first, b.first) }
            ?.let { (_, release) ->
                // Only ever opens a page of Kurakani's own releases.
                val page = release.optString("html_url").takeIf { it.startsWith(PAGES) } ?: PAGES
                Release(release.getString("tag_name").removePrefix("v"), page)
            }
    }

    private fun hasApp(release: JSONObject): Boolean {
        val files = release.optJSONArray("assets") ?: return false
        return (0 until files.length()).any { files.optJSONObject(it)?.optString("name").orEmpty().endsWith(".apk") }
    }

    /** A test version comes before the version itself. */
    private fun numbers(version: String): List<Int>? = pattern.matchEntire(version)?.destructured
        ?.let { (major, minor, patch, beta) -> listOf(major, minor, patch).map(String::toInt) + (beta.toIntOrNull() ?: Int.MAX_VALUE) }

    private fun compare(a: List<Int>, b: List<Int>): Int =
        a.zip(b).map { (x, y) -> x.compareTo(y) }.firstOrNull { it != 0 } ?: 0
}
