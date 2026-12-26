package io.github.diwashleo.kurakani.text

import io.github.diwashleo.kurakani.text.EnglishLetters.fold

/**
 * Spoken Nepali numbers as digits: "पैँतिस सय" as "3500". Only for text in Roman letters.
 * A single number below ten stays a word, and so does anything unclear.
 * The same as kurakani/nepali_numbers.py.
 */
object NepaliNumbers {
    private val tables = Shared.table("numbers")
    val numbers: Map<String, Int> = buildMap {
        val words = tables.getJSONObject("words")
        for (number in words.keys()) for (word in words.list(number)) put(fold(word), number.toInt())
    }
    private val scales = tables.map("scales").mapKeys { fold(it.key) }
    private val fractions = tables.list("fractions").map(::fold).toSet()
    private val behind = Regex("(?:${tables.list("behind").joinToString("|")})+")
    private val six = fold("छ") // also "is"
    private val seventeen = fold("सत्र") // also "session"
    private const val PUNCTUATION = ".,?!:;\"'()“”‘’।"
    private val order = Regex("(?:NK)?(?:NL)?(?:NH)?(?:NS)?N?")
    private val spaces = Regex("${Py.S}+")
    private val digits = Regex("[0-9]+")

    /** The word, what Nepali wrote onto it, and the punctuation. */
    private fun split(token: String): Triple<String, String, String> {
        val word = token.trimEnd { it in PUNCTUATION }
        val mark = token.substring(word.length)
        for (match in behind.findAll(word)) {
            val core = fold(word.substring(0, match.range.first))
            if (match.range.last + 1 == word.length && (core in numbers || core in scales)) {
                return Triple(word.substring(0, match.range.first), match.value, mark)
            }
        }
        return Triple(word, "", mark)
    }

    /** The run in digits, or null if it is not one clear number. */
    private fun value(run: List<String>, kinds: String): String? {
        if (!order.matches(kinds)) return null
        val values = run.map { if (Py.isDecimal(it)) Py.toLong(it) ?: return null else (numbers[fold(it)] ?: 0).toLong() }
        if (kinds == "N") {
            val word = run[0]
            if (Py.isDecimal(word) || values[0] < 10 || fold(word) == seventeen) return null
            return values[0].toString()
        }
        if (values.any { it > 99 }) return null
        val big = mutableListOf<String>()
        var small = 0L
        for (i in run.indices step 2) {
            when (kinds.getOrNull(i + 1)) {
                'K', 'L' -> big += listOf(values[i].toString(), run[i + 1])
                'H' -> small += values[i] * 1000
                'S' -> small += values[i] * 100
                else -> small += values[i]
            }
        }
        if (small != 0L) big += small.toString()
        return big.joinToString(" ")
    }

    /** The text with its numbers of ten and more in digits. */
    fun toDigits(text: String): String {
        val parts = Py.splitKeeping(text, spaces) // words at 0, 2, 4...
        val out = StringBuilder()
        var i = 0
        while (i < parts.size) {
            val run = mutableListOf<String>()
            var kinds = ""
            var end = i
            var tail = ""
            while (end < parts.size) {
                val (word, ending, mark) = split(parts[end])
                val key = fold(word)
                val kind = when {
                    key in scales -> scales.getValue(key)
                    key == six -> {
                        // "पाँच सय छ" is "there are 500". Only "छ सय" is a number.
                        val following = if (end + 2 < parts.size) split(parts[end + 2]).first else ""
                        if (ending.isNotEmpty() || mark.isNotEmpty() || fold(following) !in scales) break
                        "N"
                    }
                    key in numbers || digits.matches(word) -> "N"
                    else -> break
                }
                run += word
                kinds += kind
                end += 2
                tail = (if (ending.isNotEmpty()) " $ending" else "") + mark
                if (tail.isNotEmpty() || (end - 1 < parts.size && '\n' in parts[end - 1])) break
            }
            val before = if (i >= 2) split(parts[i - 2]).first else ""
            val written = if (run.isNotEmpty() && fold(before) !in fractions) value(run, kinds) else null
            if (written != null) {
                out.append(written).append(tail)
            } else if (run.isNotEmpty()) {
                for (at in i until end - 1) out.append(parts[at])
            } else {
                out.append(parts[i])
                end = i + 2
            }
            if (end - 1 < parts.size) out.append(parts[end - 1]) // the space
            i = end
        }
        return out.toString()
    }
}
