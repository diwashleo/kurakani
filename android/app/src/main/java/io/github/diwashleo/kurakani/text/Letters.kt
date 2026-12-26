package io.github.diwashleo.kurakani.text

/**
 * Only the letters of Nepali and English. The speech service is told to expect these, and
 * still answers now and then in the letters of a neighbour of Nepal: মিঠু for मिठो.
 * The same as kurakani/letters.py.
 */
object Letters {
    private val tables = Shared.table("letters")
    private val foreign = Regex("[${tables.getString("foreign")}]")
    private val special = tables.map("special")
    private val dotBelow = tables.getString("dot_below")
    private val spaces = Regex("${Py.S}+")
    private val spaceBeforeMark = Regex("${Py.S}+([,.?!।])")

    // Unicode has the same letter at the same place in each alphabet from Bengali to
    // Malayalam, as in Devanagari.
    private const val FIRST = 0x0980
    private const val LAST = 0x0D7F
    private const val SIZE = 0x80
    private const val DEVANAGARI = 0x0900

    /** How many letters are neither Nepali nor English. */
    fun foreignLetters(text: String): Int = foreign.findAll(text).count()

    /** Whether toNepaliLetters() is enough: the rest shows it was heard right. */
    fun isOneWordOfANeighbour(text: String): Boolean {
        val all = Py.split(text)
        val words = all.filter { foreignLetters(it) > 0 }
        return words.size == 1 && all.size > 1 &&
            foreign.findAll(words[0]).all { it.value[0].code in FIRST..LAST }
    }

    /** Letters of the neighbours become the Nepali letters with the same sound. Others,
     * such as Korean ones, are taken out. */
    fun toNepaliLetters(text: String): String {
        if (foreignLetters(text) == 0) return text
        val letters = text.map(::toNepaliLetter).joinToString("")
        val result = Py.strip(letters.replace(spaces, " ").replace(spaceBeforeMark) { it.groupValues[1] })
        return if (Py.anyAlnum(result)) result else ""
    }

    private fun toNepaliLetter(letter: Char): String {
        val text = letter.toString()
        if (!foreign.matches(text)) return text
        special[text]?.let { return it }
        if (letter in dotBelow || letter.code !in FIRST..LAST) return ""
        return (DEVANAGARI + (letter.code - FIRST) % SIZE).toChar().toString()
    }
}
