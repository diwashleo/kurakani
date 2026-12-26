package io.github.diwashleo.kurakani.text

import java.text.Normalizer
import java.util.Locale

/**
 * The parts of Python's text handling that the rules rely on. Patterns must not use \w, \d,
 * \s or \b: they mean something else in Python, in Java and on Android. For example, only on
 * Android is a vowel sign of Nepali a part of \w.
 */
internal object Py {
    /** Inside a character class: what Python calls \s, \w, \d and [^\W\d_]. */
    const val SPACE = "\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000"
    const val WORD = "\\p{L}\\p{N}_"
    const val LETTER = "\\p{L}\\p{Nl}\\p{No}"
    const val DIGIT = "\\p{Nd}"

    const val S = "[$SPACE]"
    const val NOT_S = "[^$SPACE]"

    private val spaces = Regex("$S+")

    /** Like str.split(). */
    fun split(text: String): List<String> = text.split(spaces).filter { it.isNotEmpty() }

    fun isSpace(char: Char): Boolean = spaces.matches(char.toString())

    fun strip(text: String): String = text.trim { isSpace(it) }

    fun rstrip(text: String): String = text.trimEnd { isSpace(it) }

    /** Like re.split() with one group around the whole pattern: text, match, text... */
    fun splitKeeping(text: String, pattern: Regex): List<String> {
        val parts = mutableListOf<String>()
        var position = 0
        for (match in pattern.findAll(text)) {
            parts += text.substring(position, match.range.first)
            parts += match.value
            position = match.range.last + 1
        }
        parts += text.substring(position)
        return parts
    }

    fun lower(text: String): String = text.lowercase(Locale.ROOT)

    /** Like str.casefold(): ß becomes ss. */
    fun casefold(text: String): String = buildString {
        text.codePoints().forEach { point ->
            append(String(Character.toChars(point)).uppercase(Locale.ROOT).map { it.lowercaseChar() }.joinToString(""))
        }
    }

    /** Like str.isalnum() for one character. */
    fun isAlnum(point: Int): Boolean = Character.isLetter(point) || when (Character.getType(point).toByte()) {
        Character.DECIMAL_DIGIT_NUMBER, Character.LETTER_NUMBER, Character.OTHER_NUMBER -> true
        else -> false
    }

    fun anyAlnum(text: String): Boolean = text.codePoints().anyMatch(::isAlnum)

    fun isDecimal(text: String): Boolean =
        text.isNotEmpty() && text.codePoints().allMatch { Character.getType(it).toByte() == Character.DECIMAL_DIGIT_NUMBER }

    /** Like int(): also digits of other alphabets. Null if it is too long to count with. */
    fun toLong(digits: String): Long? {
        var value = 0L
        for (point in digits.codePoints()) {
            if (value > 100_000_000_000_000) return null
            value = value * 10 + Character.digit(point, 10)
        }
        return value
    }

    fun translate(text: String, table: Map<String, String>): String = buildString {
        for (char in text) append(table[char.toString()] ?: char)
    }

    fun nfc(text: String): String = Normalizer.normalize(text, Normalizer.Form.NFC)
    fun nfd(text: String): String = Normalizer.normalize(text, Normalizer.Form.NFD)
    fun nfkc(text: String): String = Normalizer.normalize(text, Normalizer.Form.NFKC)

    /** One that ignores upper and lower case, also outside English. */
    fun ignoringCase(pattern: String): Regex = Regex(pattern, RegexOption.IGNORE_CASE)
}
