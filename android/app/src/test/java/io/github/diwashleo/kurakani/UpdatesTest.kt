package io.github.diwashleo.kurakani

import io.github.diwashleo.kurakani.data.Settings
import io.github.diwashleo.kurakani.data.Updates
import io.github.diwashleo.kurakani.speech.SpeechException
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Before
import org.junit.Test

class UpdatesTest {
    @Before fun setUp() = Repository.use()

    private fun release(tag: String, test: Boolean = false, file: String = "Kurakani-android.apk", page: String? = null) = JSONObject()
        .put("tag_name", tag).put("draft", false).put("prerelease", test)
        .put("html_url", page ?: "https://github.com/diwashleo/kurakani/releases/tag/$tag")
        .put("assets", JSONArray().put(JSONObject().put("name", file)))

    private fun newest(current: String, vararg releases: JSONObject) = Updates.newest(JSONArray(releases.toList()), current)?.version

    @Test fun onlyWhatIsNewer() {
        assertEquals("1.10.0", newest("1.9.0", release("v1.9.0"), release("v1.10.0"), release("v1.9.5")))
        assertNull(newest("1.10.0", release("v1.9.0"), release("v1.10.0")))
        assertNull(newest("1.10.0"))
        assertNull(newest("1.10.0", release("something")))
    }

    @Test fun testVersions() {
        assertNull(newest("1.5.0", release("v1.6.0-beta.1", test = true)))
        assertEquals("1.5.0-beta.10", newest("1.5.0-beta.9", release("v1.5.0-beta.10", test = true)))
        assertEquals("1.5.0", newest("1.5.0-beta.10", release("v1.5.0-beta.9", test = true), release("v1.5.0")))
    }

    @Test fun onlyForAndroidAndOnlyItsOwnPages() {
        assertNull(newest("1.0.0", release("v1.4.1", file = "Kurakani-Setup.exe")))
        assertNull(newest("1.0.0", release("v1.4.1").put("draft", true)))
        val page = Updates.newest(JSONArray().put(release("v2.0.0", page = "https://example.com/")), "1.0.0")!!.page
        assertEquals("https://github.com/diwashleo/kurakani/releases/", page)
    }

    @Test fun asksWithoutSayingWhoAsks() = MockWebServer().use { server ->
        server.enqueue(MockResponse().setBody(JSONArray().put(release("v2.0.0")).toString()))
        server.enqueue(MockResponse().setResponseCode(403))
        server.enqueue(MockResponse().setBody("<html>"))
        val at = server.url("/").toString()
        assertEquals("2.0.0", Updates.look("1.5.0", at)?.version)
        assertEquals("Kurakani", server.takeRequest().getHeader("User-Agent"))
        repeat(2) { assertThrows(SpeechException::class.java) { Updates.look("1.5.0", at) } }
    }

    @Test fun pauseEndsByItself() {
        val now = 1_000_000_000_000
        val paused = Settings(pausedUntil = now + Settings.PAUSE_MS)
        assertEquals(Settings.PAUSE_MS, paused.pauseLeft(now))
        assertEquals(1, paused.pauseLeft(now + Settings.PAUSE_MS - 1))
        assertEquals(0, paused.pauseLeft(now + Settings.PAUSE_MS))
        assertEquals("the clock was set back", 0, paused.pauseLeft(now - 60_000))
        assertEquals(0, Settings().pauseLeft(now))
    }
}
