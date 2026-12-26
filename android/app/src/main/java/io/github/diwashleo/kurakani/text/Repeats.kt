package io.github.diwashleo.kurakani.text

/**
 * Cuts off runaway repeats: now and then a speech model gets stuck and writes the same thing
 * hundreds of times. The same as kurakani/repeats.py.
 */
object Repeats {
    // In a row, which nobody says. A phrase of three words or more needs fewer.
    private const val MANY = 16
    private const val MANY_PHRASES = 8
    private const val LONGEST_PHRASE = 20 // words
    private val insideAWord = Regex("(${Py.NOT_S}{1,60}?)\\1{${MANY - 1},}")
    private val word = Regex("${Py.NOT_S}+")
    private const val MARKS = ".,!?;:।\"'"

    /** The text with only one of each runaway repeat. */
    fun cutRunaway(text: String): String = cutWords(text.replace(word) { cutInside(it.value) })

    private fun cutInside(word: String): String {
        val run = insideAWord.find(word)
        if (run != null) {
            val part = run.groupValues[1]
            if (hasLetter(part) && part.startsWith(word.substring(run.range.last + 1))) {
                // The last one is often incomplete, or has no comma after it.
                return word.substring(0, run.range.first) + part.trimEnd(',')
            }
        }
        return word.replace(insideAWord) {
            if (hasLetter(it.groupValues[1])) it.groupValues[1] else it.value
        }
    }

    private fun cutWords(text: String): String {
        val words = word.findAll(text).toList()
        if (words.size < MANY) return text
        val same = words.map { found -> Py.casefold(found.value).trim { it in MARKS } }
        val kept = StringBuilder()
        var position = 0
        var first = 0
        while (first < words.size) {
            val found = runAt(same, first)
            if (found == null) {
                first++
                continue
            }
            val (length, end) = found
            // The last one is kept: it has the right sign after it.
            kept.append(text, position, words[first].range.first)
            kept.append(text, words[end - length].range.first, words[end - 1].range.last + 1)
            position = words[end - 1].range.last + 1
            val rest = same.subList(end, same.size)
            if (rest.isNotEmpty() && rest.size < length && rest == same.subList(first, first + rest.size)) {
                position = text.length // stopped in the middle of the phrase
                break
            }
            first = end
        }
        return kept.toString() + text.substring(position)
    }

    /** The number of words that are repeated from here on, and where that ends. */
    private fun runAt(same: List<String>, first: Int): Pair<Int, Int>? {
        for (length in 1..LONGEST_PHRASE) {
            if (first + length > same.size) break
            val phrase = same.subList(first, first + length)
            var end = first + length
            while (end + length <= same.size && same.subList(end, end + length) == phrase) end += length
            val times = (end - first) / length
            if (times >= (if (length >= 3) MANY_PHRASES else MANY) && hasLetter(phrase.joinToString(""))) {
                return length to end
            }
        }
        return null
    }

    private fun hasLetter(text: String): Boolean =
        // Also the vowel signs of Nepali, which are not letters.
        text.codePoints().anyMatch { Character.isLetter(it) || it in 0x0900..0x0963 }
}
