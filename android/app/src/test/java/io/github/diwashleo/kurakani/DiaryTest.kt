package io.github.diwashleo.kurakani

import io.github.diwashleo.kurakani.watch.Diary
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The diagnostic report must never have what the user said, or a key. */
class DiaryTest {
    private fun raised(act: () -> Unit): Throwable = runCatching(act).exceptionOrNull()!!

    @Test fun errorsDoNotQuoteTheUser() {
        val secret = "dear Sita"
        for (error in listOf(
            raised { JSONObject("{\"text\": \"$secret\"}").getInt("text") },
            raised { JSONObject(secret) },
            raised { secret.toInt() },
            raised { Regex("$secret(") },
            IllegalStateException("Cannot type \"$secret\" here"),
            IllegalStateException("outer", IllegalArgumentException("नमस्ते $secret")),
        )) {
            val text = Diary.describe(error)
            assertFalse(text, secret in text || "नम" in text)
            assertTrue(text, error.javaClass.name in text && "at " in text)
        }
    }

    @Test fun keysAreLeftOut() {
        val text = Diary.clean("Unexpected char in xi-api-key value: sk_0123abcdef, Bearer gsk_987zyx")
        assertEquals("Unexpected char in xi-api-key value: (key), Bearer (key)", text)
    }

    @Test fun whatAndroidSaysStays() {
        val error = SecurityException("Starting FGS with type microphone targetSDK=36 requires permissions")
        assertTrue("targetSDK=36" in Diary.describe(error))
    }
}
