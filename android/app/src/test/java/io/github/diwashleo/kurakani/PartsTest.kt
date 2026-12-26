package io.github.diwashleo.kurakani

import android.text.InputType
import io.github.diwashleo.kurakani.audio.Sound
import io.github.diwashleo.kurakani.bubble.Inserter
import io.github.diwashleo.kurakani.bubble.Places
import io.github.diwashleo.kurakani.data.Service
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Random
import kotlin.math.sin

class PartsTest {
    @Test fun banksAndPayments() {
        for (app in listOf(
            "com.f1soft.esewa", "com.khalti", "com.nmb.mobile", "com.everestbankltd.mbanking", "com.paytm.app",
            "net.one97.paytm", "com.google.android.apps.nbu.paisa.user", "com.phonepe.app", "com.paypal.android.p2pmobile",
            "com.google.android.apps.walletnfcrel", "com.samsung.android.spay", "in.org.npci.upiapp", "com.revolut.revolut",
        )) assertTrue(app, Places.isBankOrPayment(app))
        for (app in listOf(
            "com.whatsapp", "com.facebook.orca", "com.google.android.gm", "com.android.chrome", "com.instagram.android",
            "com.viber.voip", "org.telegram.messenger", "com.google.android.apps.messaging", "com.samsung.android.messaging",
            "com.google.android.keep", "com.microsoft.teams", "com.slack", "com.android.settings", "com.spotify.music",
            "com.sonyericsson.playnowchina.android", "com.google.android.apps.docs", "io.github.diwashleo.kurakani",
        )) assertFalse(app, Places.isBankOrPayment(app))
    }

    @Test fun passwords() {
        val text = InputType.TYPE_CLASS_TEXT
        assertTrue(Places.isPassword(text or InputType.TYPE_TEXT_VARIATION_PASSWORD))
        assertTrue(Places.isPassword(text or InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD))
        assertTrue(Places.isPassword(text or InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD))
        assertTrue(Places.isPassword(InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_VARIATION_PASSWORD))
        assertFalse(Places.isPassword(text or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES))
        assertFalse(Places.isPassword(text or InputType.TYPE_TEXT_VARIATION_WEB_EDIT_TEXT))
        assertFalse(Places.isPassword(InputType.TYPE_CLASS_NUMBER))
        assertFalse(Places.isPassword(0))
    }

    @Test fun secretFields() {
        for (name in listOf("password", "Enter your PIN", "mpin_field", "otp_code", "CVV", "Card number", "Passcode"))
            assertTrue(name, Places.soundsSecret(null, name))
        for (name in listOf("Message", "Shopping list", "Type a comment", "opinion", "spinner", "Compass", null))
            assertFalse("$name", Places.soundsSecret(name))
    }

    @Test fun spaceAfterWhatIsThere() {
        assertEquals(" and", Inserter.spaced("Hello.", "and"))
        assertEquals(" नमस्ते", Inserter.spaced("Hello", "नमस्ते"))
        assertEquals("and", Inserter.spaced("Hello ", "and"))
        assertEquals("and", Inserter.spaced("Hello\n", "and"))
        assertEquals("and", Inserter.spaced("(", "and"))
        assertEquals("and", Inserter.spaced("", "and"))
        assertEquals("and", Inserter.spaced(null, "and"))
        assertEquals("!", Inserter.spaced("Hello", "!"))
    }

    private fun sound(seconds: Int, value: (Int) -> Double) = ByteArray(seconds * 32_000).also { bytes ->
        for (i in 0 until bytes.size / 2) {
            val sample = (value(i) * 32767).toInt()
            bytes[2 * i] = sample.toByte()
            bytes[2 * i + 1] = (sample shr 8).toByte()
        }
    }

    @Test fun whetherSomeoneSpoke() {
        val noise = Random(1)
        assertTrue(Sound.isSilent(ByteArray(32_000)))
        assertFalse(Sound.mayHaveSpeech(ByteArray(32_000)))
        assertFalse(Sound.mayHaveSpeech(sound(2) { noise.nextGaussian() * 0.004 })) // a fan
        assertTrue(Sound.mayHaveSpeech(sound(2) { i ->
            noise.nextGaussian() * 0.001 + if (i / 4000 % 3 == 0) 0.02 * sin(i * 0.08) else 0.0 // quiet speech
        }))
        assertFalse(Sound.mayHaveSpeech(ByteArray(100)))
    }

    @Test fun keysThatCannotBeRight() {
        assertTrue(Service.ELEVENLABS.looksRight("sk_0123456789abcdef"))
        assertFalse(Service.ELEVENLABS.looksRight("0123456789abcdef"))
        assertFalse(Service.GROQ.looksRight("gsk 123 456 789"))
        assertFalse(Service.GROQ.looksRight(""))
        assertTrue(Service.GROQ.looksRight("gsk_0123456789"))
    }
}
