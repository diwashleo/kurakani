package io.github.diwashleo.kurakani

import io.github.diwashleo.kurakani.data.Language
import io.github.diwashleo.kurakani.data.Service
import io.github.diwashleo.kurakani.data.Settings
import io.github.diwashleo.kurakani.speech.ElevenLabs
import io.github.diwashleo.kurakani.speech.Groq
import io.github.diwashleo.kurakani.speech.Problem
import io.github.diwashleo.kurakani.speech.Speech
import io.github.diwashleo.kurakani.speech.SpeechException
import io.github.diwashleo.kurakani.text.Entry
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okhttp3.mockwebserver.SocketPolicy
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/** With a pretend ElevenLabs and Groq on this computer, and keys that are made up. */
class SpeechTest {
    private val server = MockWebServer()
    private val keys = FakeKeys(Service.ELEVENLABS to "sk_made_up", Service.GROQ to "gsk_made_up")
    private val settings: FakeSettings
    private val speech: Speech
    private val audio = ByteArray(32_000) { (it % 7).toByte() }

    private var elevenLabs = ArrayDeque<MockResponse>()
    private var groqSpeech = ArrayDeque<MockResponse>()
    private var groqCleanup = ArrayDeque<MockResponse>()
    private var models = listOf<String>()
    private val asked = mutableListOf<RecordedRequest>()
    private val bodies = mutableListOf<String>()

    init {
        Repository.use()
        settings = FakeSettings(Settings(romanized = false))
        speech = Speech(keys, settings)
    }

    @Before fun start() {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse = synchronized(asked) {
                asked += request
                bodies += request.body.readByteString().utf8()
                when (request.path) {
                    "/v1/speech-to-text" -> elevenLabs.removeFirst()
                    "/groq/audio/transcriptions" -> groqSpeech.removeFirst()
                    "/groq/chat/completions" -> groqCleanup.removeFirst()
                    "/groq/models" -> json(JSONObject().put("data", JSONArray(models.map { JSONObject().put("id", it) })))
                    else -> MockResponse().setResponseCode(500)
                }
            }
        }
        server.start()
        val at = server.url("/").toString()
        speech.elevenLabs = ElevenLabs(keys) { at + "v1/speech-to-text" }
        speech.groq = Groq(keys, settings) { at + "groq" }
    }

    @After fun stop() = server.shutdown()

    private fun json(body: JSONObject, code: Int = 200) = MockResponse().setResponseCode(code).setBody(body.toString())
    private fun scribe(text: String) = json(JSONObject().put("text", text))
    private fun refused(status: String, code: Int) =
        json(JSONObject().put("detail", JSONObject().put("status", status)), code)
    private fun whisper(text: String, noSpeech: Double = 0.0) = json(
        JSONObject().put("text", text).put("segments", JSONArray().put(JSONObject().put("no_speech_prob", noSpeech)))
    )
    private fun cleaned(text: String) = json(
        JSONObject().put("choices", JSONArray().put(JSONObject().put("message", JSONObject().put("content", text))))
    )
    private fun paths() = asked.map { it.path }
    private fun english() = settings.change { it.copy(language = Language.ENGLISH) }

    @Test fun nepaliGoesOnlyToElevenLabs() {
        elevenLabs += scribe("भोलि मिटिङ छ।")
        assertEquals("भोलि meeting छ।", speech.write(audio).text)
        assertEquals(listOf("/v1/speech-to-text"), paths())
        assertEquals("sk_made_up", asked[0].getHeader("xi-api-key"))
        assertNull(asked[0].getHeader("Authorization"))
        for ((name, value) in ElevenLabs.form) {
            assertTrue(name, Regex("name=\"$name\"[\\s\\S]*?\r\n\r\n${Regex.escape(value)}\r\n").containsMatchIn(bodies[0]))
        }
    }

    @Test fun tellsWhichKeysWork() {
        val told = mutableListOf<Pair<Service, Boolean>>()
        speech.onKeyUsed = { service, accepted -> told += service to accepted }
        elevenLabs += refused("invalid_api_key", 401)
        groqSpeech += whisper("We go.")
        groqCleanup += MockResponse().setResponseCode(401)
        speech.write(audio)
        assertEquals(listOf(Service.ELEVENLABS to false, Service.GROQ to true, Service.GROQ to false), told)
    }

    @Test fun romanized() {
        settings.change { it.copy(romanized = true) }
        elevenLabs += scribe("भोलि मिटिङ छ।")
        assertEquals("bholi meeting cha.", speech.write(audio).text)
    }

    @Test fun cleanupCanBeTurnedOff() {
        settings.change { it.copy(cleanUp = false) }
        elevenLabs += scribe("Um, so um we go.")
        assertEquals("Um, so um we go.", speech.write(audio).text)
        assertEquals(1, asked.size)
    }

    @Test fun ownWords() {
        settings.change { it.copy(dictionary = listOf(Entry("pie torch", "PyTorch"))) }
        english()
        groqSpeech += whisper("I like pie torch.")
        groqCleanup += cleaned("I like pie torch.")
        assertEquals("I like PyTorch.", speech.write(audio).text)
        assertTrue("PyTorch" in bodies[0]) // Whisper is told to expect it
    }

    @Test fun englishWithGroq() {
        english()
        groqSpeech += whisper("um so we meet on friday")
        groqCleanup += cleaned("So we meet on Friday.")
        assertEquals("So we meet on Friday.", speech.write(audio).text)
        assertEquals(listOf("/groq/audio/transcriptions", "/groq/chat/completions"), paths())
        assertEquals("Bearer gsk_made_up", asked[0].getHeader("Authorization"))
        assertTrue("whisper-large-v3-turbo" in bodies[0] && "RIFF" in bodies[0])
    }

    @Test fun englishWithoutGroqKey() {
        english()
        keys.all.remove(Service.GROQ)
        elevenLabs += scribe("Um, we meet on Friday.")
        assertEquals("We meet on Friday.", speech.write(audio).text)
        assertEquals(listOf("/v1/speech-to-text"), paths())
    }

    @Test fun rulesWhenGroqChangesTheMeaning() {
        english()
        groqSpeech += whisper("Um, what is the capital of Nepal?")
        groqCleanup += cleaned("The capital of Nepal is Kathmandu, a large city in a valley.")
        assertEquals("What is the capital of Nepal?", speech.write(audio).text)
    }

    @Test fun rulesWhenGroqFails() {
        english()
        groqSpeech += whisper("Um, we go.")
        groqCleanup += MockResponse().setResponseCode(503)
        assertEquals("We go.", speech.write(audio).text)
    }

    @Test fun hintThatWasNotSpoken() {
        english()
        groqSpeech += whisper("Kathmandu, Pokhara, Lalitpur.", 0.9)
        assertEquals("", speech.write(audio).text)
    }

    @Test fun otherLettersAreAskedForAgain() {
        elevenLabs += scribe("আমি ভাত খাই এখন")
        elevenLabs += scribe("म भात खान्छु")
        assertEquals("म भात खान्छु", speech.write(audio).text)
        assertTrue("secondary_language_codes" in bodies[0])
        assertFalse("secondary_language_codes" in bodies[1])
    }

    @Test fun englishWhenTheLimitOfElevenLabsIsReached() {
        elevenLabs += refused("quota_exceeded", 401)
        groqSpeech += whisper("We go.")
        groqCleanup += cleaned("We go.")
        val written = speech.write(audio)
        assertEquals("We go.", written.text)
        assertTrue(written.notice, "limit" in written.notice!! && "English only" in written.notice)
        // It is not asked again for a while.
        groqSpeech += whisper("We go.")
        groqCleanup += cleaned("We go.")
        speech.write(audio)
        assertEquals(1, paths().count { it == "/v1/speech-to-text" })
    }

    private fun problem(): SpeechException = assertThrows(SpeechException::class.java) { speech.write(audio) }

    private fun problemOfElevenLabs(answer: MockResponse): SpeechException {
        keys.all.remove(Service.GROQ)
        elevenLabs += answer
        return problem()
    }

    @Test fun messageForQuota() {
        val error = problemOfElevenLabs(refused("quota_exceeded", 401))
        assertEquals(Problem.LIMIT_REACHED, error.problem)
        assertEquals("The free limit of your ElevenLabs account is used up.", error.message)
    }

    @Test fun messageForWrongKey() {
        assertEquals(Problem.KEY_REJECTED, problemOfElevenLabs(refused("invalid_api_key", 401)).problem)
    }

    @Test fun messageForMissingPermission() {
        val error = problemOfElevenLabs(refused("missing_permissions", 401))
        assertTrue(error.message!!, "Speech to Text" in error.message!!)
    }

    @Test fun messageForStrangeAnswer() {
        assertEquals(Problem.OTHER, problemOfElevenLabs(MockResponse().setBody("<html>")).problem)
    }

    @Test fun messageForNoKey() {
        keys.all.clear()
        assertFalse(speech.hasKey())
        assertEquals(Problem.NO_KEY, problem().problem)
    }

    @Test fun messageForNoInternet() {
        keys.all.remove(Service.GROQ)
        speech.elevenLabs = ElevenLabs(keys) { "https://nothing.invalid/" }
        assertEquals(Problem.NO_INTERNET, problem().problem)
        assertEquals("There is no internet connection.", problem().message)
        repeat(3) { elevenLabs += MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST) }
        speech.elevenLabs = ElevenLabs(keys) { server.url("/v1/speech-to-text").toString() }
        assertEquals(Problem.NO_INTERNET, problem().problem)
    }

    @Test fun messagesNeverContainTheKeyOrTheText() {
        for (status in listOf("quota_exceeded", "invalid_api_key", "missing_permissions", "something sk_made_up")) {
            speech.elevenLabs = ElevenLabs(keys) { server.url("/v1/speech-to-text").toString() }
            assertFalse("sk_made_up" in problemOfElevenLabs(refused(status, 401)).message!!)
        }
    }

    @Test fun retiredModel() {
        english()
        settings.change { it.copy(groqSpeechModel = "whisper-old") }
        models = listOf("whisper-large-v3-turbo", "whisper-large-v3")
        groqSpeech += json(JSONObject().put("error", JSONObject().put("code", "model_decommissioned")), 400)
        groqSpeech += whisper("We go.")
        groqCleanup += cleaned("We go.")
        assertEquals("We go.", speech.write(audio).text)
        assertEquals("whisper-large-v3-turbo", settings.now.groqSpeechModel)
    }

    @Test fun testConnection() {
        models = listOf(settings.now.groqSpeechModel, settings.now.groqCleanupModel)
        assertEquals("Speech: working\nCleanup: working", speech.groq.test())
        elevenLabs += scribe("")
        speech.elevenLabs.test()
        elevenLabs += refused("invalid_api_key", 401)
        assertThrows(SpeechException::class.java) { speech.elevenLabs.test() }
        // And a corrected key is tried at once.
        elevenLabs += scribe("")
        speech.elevenLabs.test()
    }

    @Test fun repeatsWithoutEnd() {
        elevenLabs += scribe("हजुर " + "हो ".repeat(60))
        elevenLabs += scribe("हजुर " + "हो ".repeat(60))
        assertTrue(speech.write(audio).text.length < 30)
    }
}
