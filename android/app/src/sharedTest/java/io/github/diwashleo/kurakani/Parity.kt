package io.github.diwashleo.kurakani

import io.github.diwashleo.kurakani.speech.ElevenLabs
import io.github.diwashleo.kurakani.bubble.SoundBars
import io.github.diwashleo.kurakani.text.Dictionary
import io.github.diwashleo.kurakani.text.EnglishCleanup
import io.github.diwashleo.kurakani.text.EnglishLetters
import io.github.diwashleo.kurakani.text.Entry
import io.github.diwashleo.kurakani.text.Guard
import io.github.diwashleo.kurakani.text.Letters
import io.github.diwashleo.kurakani.text.Names
import io.github.diwashleo.kurakani.text.NepaliCleanup
import io.github.diwashleo.kurakani.text.NepaliNumbers
import io.github.diwashleo.kurakani.text.Repeats
import io.github.diwashleo.kurakani.text.Romanize
import io.github.diwashleo.kurakani.text.Shared
import io.github.diwashleo.kurakani.text.Vocabulary
import io.github.diwashleo.kurakani.text.Writing
import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.InputStream

/**
 * The Android app writes exactly what the desktop app writes. tests/parity/cases.json holds what
 * the desktop app does with thousands of texts, and tests/test_parity.py checks that it still does.
 */
abstract class Parity {
    protected abstract fun openCases(): InputStream

    /** One part of the file, without having all of it in memory: Android 10 may allow only
     * 16 MB. make_cases.py writes each list with one case on a line. */
    private fun part(name: String): Any = openCases().bufferedReader().useLines { all ->
        val start = "\"$name\": "
        val lines = all.dropWhile { !it.startsWith(start) }.iterator()
        val first = lines.next().removePrefix(start)
        val text = StringBuilder(first)
        if (first == "[") {
            do {
                val line = lines.next()
                text.append(line)
            } while (!line.startsWith("]"))
        }
        JSONTokener(text.toString()).nextValue()
    }

    private fun rows(name: String): List<JSONArray> =
        (part(name) as JSONArray).let { all -> List(all.length()) { all.getJSONArray(it) } }

    private fun <T> same(name: String, atLeast: Int, function: (String) -> T) {
        val rows = rows(name)
        assertTrue("$name: only ${rows.size} cases", rows.size >= atLeast)
        val wrong = rows.mapNotNull { row ->
            val text = row.getString(0)
            val expected: Any = if (row.length() > 1) row.get(1) else text
            val result: Any? = function(text)
            if (result == expected) null else "$text\n  desktop: $expected\n  Android: $result"
        }
        report(name, rows.size, wrong)
    }

    private fun report(name: String, count: Int, wrong: List<String>) {
        if (wrong.isNotEmpty()) {
            throw AssertionError("$name: ${wrong.size} of $count differ\n" + wrong.take(12).joinToString("\n"))
        }
    }

    private val entries: List<Entry> by lazy {
        val all = part("entries") as JSONArray
        List(all.length()) { i -> all.getJSONObject(i).let { Entry(it.getString("wrong"), it.getString("right")) } }
    }

    @Test fun englishCleanup() = same("clean_by_rules", 1000, EnglishCleanup::clean)
    @Test fun nepaliCleanup() = same("clean_nepali", 1000, NepaliCleanup::clean)
    @Test fun nepaliNumbers() = same("to_digits", 1000, NepaliNumbers::toDigits)
    @Test fun romanized() = same("by_rules", 1000) { Romanize.byRules(it) }
    @Test fun namesAndCapitals() = same("names", 1000) { Romanize.byRules(it, entries.map(Entry::right)) }
    @Test fun ordinaryWords() = same("is_ordinary", 4000, Names::isOrdinary)
    @Test fun romanizedWords() = same("spell_word", 4000, Romanize::spellWord)
    @Test fun englishWords() = same("in_english_letters", 2000, EnglishLetters::inEnglishLetters)
    @Test fun nepaliLetters() = same("to_nepali_letters", 1000, Letters::toNepaliLetters)
    @Test fun foreignLetters() = same("foreign_letters", 1000, Letters::foreignLetters)
    @Test fun neighbours() = same("is_one_word_of_a_neighbour", 1000, Letters::isOneWordOfANeighbour)
    @Test fun runawayRepeats() = same("cut_runaway", 1000, Repeats::cutRunaway)
    @Test fun dictionary() = same("apply_dictionary", 1000) { Dictionary.apply(it, entries) }
    @Test fun dictionaryKeys() = same("key_of", 900, Dictionary::keyOf)

    @Test fun firstWordList() {
        val first = EnglishLetters.readWords("word_lists/english-words-v1.txt")
        same("first_list_only", 900) { EnglishLetters.toEnglishLetters(it, first) }
        assertEquals(part("words"), EnglishLetters.words.size)
    }

    @Test fun whatIsRejected() {
        val rows = rows("why_rejected")
        assertTrue(rows.size > 2500)
        report("why_rejected", rows.size, rows.mapNotNull { row ->
            val expected = if (row.isNull(2)) null else row.getString(2)
            val result = Guard.whyRejected(row.getString(0), row.getString(1))
            if (result == expected) null
            else "${row.getString(0)} -> ${row.getString(1)}\n  desktop: $expected\n  Android: $result"
        })
    }

    @Test fun dictionaryProblems() {
        for (row in rows("problem_with")) {
            val expected = if (row.isNull(2)) null else row.getString(2)
            assertEquals(expected, Dictionary.problemWith(Entry(row.getString(0), row.getString(1))))
        }
    }

    @Test fun hintForWhisper() {
        val hint = part("hint") as String
        assertEquals(hint, Vocabulary.buildHint(emptyList()))
        assertEquals(
            part("hint_with_words"), Vocabulary.buildHint(listOf("Ramro Tech", "kathmandu", "  a  b ")),
        )
        for (row in rows("is_echo")) {
            assertEquals(row.toString(), row.getBoolean(2), Vocabulary.isEcho(row.getString(0), hint, row.getDouble(1)))
        }
    }

    @Test fun promptAndForm() {
        assertEquals(part("prompt"), Shared.cleanupPrompt)
        fun form(name: String) = rows(name).associate { it.getString(0) to it.getString(1) }
        assertEquals(form("form"), ElevenLabs.form)
        assertEquals(form("form_nepali"), ElevenLabs.form - "secondary_language_codes")
    }

    @Test fun everythingTogether() {
        val rows = rows("pipeline")
        assertTrue(rows.size > 1000)
        report("pipeline", rows.size, rows.mapNotNull { row ->
            val heard = Writing.fromElevenLabs(row.getString(0))
            val results = listOf(true, false).flatMap { clean ->
                val text = if (clean && heard.isNotEmpty()) Writing.cleanByRules(heard) else heard
                listOf(true, false).map { Writing.finish(text, it, entries) }
            }
            val expected = List(4) { row.getString(it + 1) }
            if (results == expected) null else "${row.getString(0)}\n  desktop: $expected\n  Android: $results"
        })
    }

    @Test fun soundBars() {
        val bars = part("bars") as JSONObject
        val levels = bars.getJSONArray("levels").let { all ->
            List(all.length()) { all.getJSONArray(it).getLong(0) to all.getJSONArray(it).getDouble(1).toFloat() }
        }
        fun numbers(name: String) = bars.getJSONArray(name).let { all -> List(all.length()) { all.getDouble(it) } }
        fun close(expected: List<Double>, result: List<Double>) =
            assertTrue("$expected\n$result", expected.size == result.size && expected.zip(result).all { (a, b) -> Math.abs(a - b) < 1e-4 })

        val voice = SoundBars.voice(levels)
        close(numbers("voice"), voice)
        close(numbers("ripple"), SoundBars.ripple(1.3))
        close(numbers("settle"), SoundBars.settle(voice, 0.1))
        val listening = bars.getJSONArray("listening")
        SoundBars.bars(voice, listening = true).forEachIndexed { i, bar ->
            val row = listening.getJSONArray(i)
            close(List(4) { row.getDouble(it) }, listOf(bar.x, bar.top, bar.bottom, bar.width))
            val (red, green, blue) = List(3) { row.getJSONArray(4).getInt(it) }
            assertEquals(0xFF shl 24 or (red shl 16) or (green shl 8) or blue, bar.color)
        }
    }
}
