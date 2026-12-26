package io.github.diwashleo.kurakani.text

import java.math.BigInteger

/**
 * Checks what Groq made of the text: a model may answer a question instead of writing it
 * down. The same as why_rejected() in kurakani/cleanup.py.
 */
object Guard {
    private val tables = Shared.table("cleanup")
    private val maxGrowth = tables.getDouble("max_growth")
    private val extraWords = tables.getInt("extra_words")
    private val maxNewShare = tables.getDouble("max_new_share")
    private val contractions = tables.getJSONObject("contractions").let { t ->
        t.keys().asSequence().associateWith { t.list(it) }
    }
    private val endings = tables.getJSONObject("endings").let { t ->
        t.keys().asSequence().map { it to t.list(it) }.toList()
    }
    private val numbers = EnglishCleanup.numbers
    private val scales = EnglishCleanup.scales
    private const val LONGEST_NUMBER = 10 // words

    private const val W = Py.WORD
    private const val L = "[${Py.LETTER}]"
    private const val D = Py.DIGIT
    private val thousands = Regex("(?<=$D),(?=$D{3}(?![$W]))") // 1,000
    private val ordinal = Regex("(?<=$D)(?:st|nd|rd|th)(?![$W])") // 10th
    private val initials = Regex("(?<![$W])($L)\\.(?=$L(?![$W]))") // p.m.
    private val word = Regex("$D+|$L+(?:'$L+)*")

    /** Why a model's result is not safe to type, or null if it is fine. */
    fun whyRejected(raw: String, result: String): String? {
        val length = wordCount(result)
        if (length == 0) return "it is empty"
        val limit = maxGrowth * wordCount(raw) + extraWords
        if (length > limit) {
            val shown = if (limit % 1.0 == 0.0) limit.toLong().toString() else limit.toString()
            return "it is too long ($length words, the limit is $shown)"
        }
        val words = words(result)
        val new = newWords(words(raw), words)
        if (new.size > maxNewShare * words.size) {
            val examples = new.take(8).distinct().joinToString(", ")
            return "${new.size} of its ${words.size} words were never said ($examples)"
        }
        return null
    }

    private fun wordCount(text: String): Int = Py.split(text).count(Py::anyAlnum)

    /** Lowercase words without punctuation. "5:30pm" becomes 5, 30, pm. */
    private fun words(raw: String): List<String> {
        val text = Py.lower(Py.nfkc(raw)).replace("’", "'")
            .replace(thousands, "").replace(ordinal, "").replace(initials) { it.groupValues[1] }
        return word.findAll(text).map { if (Py.isDecimal(it.value)) plainNumber(it.value) else it.value }.toList()
    }

    private fun plainNumber(digits: String): String = digits.trimStart('0').ifEmpty { "0" }

    /** The words of the result that have no origin in the raw transcript. */
    private fun newWords(raw: List<String>, result: List<String>): List<String> {
        val rawSet = raw.toSet()
        val known = HashSet(rawSet)
        raw.forEach { known += it.replace("'", "") }
        raw.forEach { known += expand(it) }
        known += spokenNumbers(raw)
        // Words that were joined: "anyone" from "any one".
        for (n in 2..3) for (i in 0..raw.size - n) known += raw.subList(i, i + n).joinToString("")
        // Words that were split: "a lot" from "alot".
        val split = HashSet<Int>()
        for (n in 2..3) for (i in 0..result.size - n) {
            if (result.subList(i, i + n).joinToString("") in rawSet) split += i until i + n
        }

        fun isKnown(word: String): Boolean {
            if (word in known || word.replace("'", "") in known) return true
            if (Py.isDecimal(word)) return false
            numbers[word]?.let { return it.toString() in known }
            // Not a spelling question: "can't" must not pass because of "can".
            if (expand(word).isNotEmpty()) return contractionFits(word, known)
            return rawSet.any { similar(word, it) }
        }
        return result.filterIndexed { i, word -> i !in split && !isKnown(word) }
    }

    /** The words a contraction may stand for. Empty if it is not one. */
    private fun expand(word: String): List<String> {
        contractions[word]?.let { return it }
        if (word.endsWith("n't")) return listOf(word.dropLast(3), "not")
        for ((ending, meanings) in endings) {
            if (word.endsWith(ending)) return listOf(word.dropLast(ending.length)) + meanings
        }
        return emptyList()
    }

    private fun contractionFits(word: String, known: Set<String>): Boolean {
        val parts = expand(word)
        val meanings = parts.drop(1)
        if (parts[0] !in known) return false
        if (word in contractions || word.endsWith("n't")) return meanings.all { it in known }
        // "Sarah's" may also be a possessive that was heard as "Sarah".
        return word.endsWith("'s") || meanings.any { it in known }
    }

    /** Whether one word is a small spelling fix of the other. */
    private fun similar(a: String, b: String): Boolean {
        val shorter = minOf(a.length, b.length)
        if (shorter < 4 || Py.isDecimal(b)) return false
        return distance(a, b) <= if (shorter >= 8) 2 else 1
    }

    /** Edit distance, counting two swapped letters as one edit. */
    private fun distance(a: String, b: String): Int {
        val rows = Array(a.length + 1) { IntArray(b.length + 1) }
        for (j in 0..b.length) rows[0][j] = j
        for (i in 1..a.length) {
            rows[i][0] = i
            for (j in 1..b.length) {
                var best = minOf(
                    rows[i - 1][j] + 1, rows[i][j - 1] + 1,
                    rows[i - 1][j - 1] + if (a[i - 1] != b[j - 1]) 1 else 0,
                )
                if (i > 1 && j > 1 && a[i - 1] == b[j - 2] && a[i - 2] == b[j - 1]) {
                    best = minOf(best, rows[i - 2][j - 2] + 1)
                }
                rows[i][j] = best
            }
        }
        return rows[a.length][b.length]
    }

    /** Every number, in digits, that the number words may stand for. */
    private fun spokenNumbers(words: List<String>): Set<String> {
        val found = HashSet<String>()
        var run = mutableListOf<String>()
        for (word in words + "") {
            if (word in numbers || word in scales || Py.isDecimal(word)) {
                run += word
            } else if (run.isNotEmpty() && word != "and") { // "two hundred and five"
                found += numbersInRun(run)
                run = mutableListOf()
            }
        }
        return found
    }

    private fun numbersInRun(run: List<String>): Set<String> {
        val found = HashSet<String>()
        for (start in run.indices) {
            for (end in start + 1..minOf(run.size, start + LONGEST_NUMBER)) {
                cardinal(run.subList(start, end))?.let { found += it.toString() }
            }
        }
        // Said in groups: "twenty twenty six" is 2026, "five five five" is 555.
        val groups = mutableListOf<String>()
        var position = 0
        while (position < run.size) {
            for (end in minOf(run.size, position + LONGEST_NUMBER) downTo position + 1) {
                val value = cardinal(run.subList(position, end)) ?: continue
                groups += value.toString()
                position = end
                break
            }
        }
        for (start in groups.indices) {
            for (end in start + 2..minOf(groups.size, start + LONGEST_NUMBER)) {
                found += plainNumber(groups.subList(start, end).joinToString(""))
            }
        }
        return found
    }

    private val hundred = BigInteger.valueOf(100)

    /** The value of a properly said number, such as "two hundred five". */
    private fun cardinal(words: List<String>): BigInteger? {
        var total = BigInteger.ZERO // thousands and up
        var current = BigInteger.ZERO // below that
        fun orOne(value: BigInteger) = if (value.signum() == 0) BigInteger.ONE else value
        words.forEachIndexed { position, word ->
            val scale = scales[word]
            if (word == "hundred") {
                current = orOne(current) * hundred
            } else if (scale != null) {
                total += orOne(current) * BigInteger.valueOf(scale)
                current = BigInteger.ZERO
            } else {
                val value = if (Py.isDecimal(word)) asciiNumber(word) else BigInteger.valueOf(numbers.getValue(word).toLong())
                if (position > 0) {
                    val afterHundreds = value < hundred && current.mod(hundred).signum() == 0
                    val afterTens = value < BigInteger.TEN && current.mod(BigInteger.TEN).signum() == 0 &&
                        current.mod(hundred) >= BigInteger.valueOf(20)
                    if (value.signum() == 0 || (total + current).signum() == 0) return null
                    if (!(afterHundreds || afterTens)) return null
                }
                current += value
            }
        }
        return total + current
    }

    private fun asciiNumber(digits: String): BigInteger =
        BigInteger(digits.codePoints().toArray().joinToString("") { Character.digit(it, 10).toString() })
}
