package io.github.diwashleo.kurakani.text

/** A correction of the personal dictionary: "pie torch" becomes "PyTorch". */
data class Entry(val wrong: String, val right: String)

/** Corrects words that the transcription gets wrong. The same as kurakani/dictionary.py. */
object Dictionary {
    // Models also write the two Unicode hyphens.
    private const val HYPHEN = "[\\-‐‑]"
    private val wordGap = Regex("${Py.S}+|(?<=${Py.NOT_S})$HYPHEN(?=${Py.NOT_S})")
    private const val APOSTROPHES = "'’"
    private const val JOINERS = "\u200c\u200d" // invisible, used inside words
    private val contractionEndings = setOf("s", "t", "re", "ve", "ll", "d", "m")

    val examples: List<Entry> by lazy {
        val list = Shared.rules.getJSONArray("dictionary_examples")
        List(list.length()) { i -> list.getJSONObject(i).let { Entry(it.getString("wrong"), it.getString("right")) } }
    }

    private class Found(val length: Int, val start: Int, val index: Int, val end: Int, val right: String)

    /** Of two entries for the same words, the later wins. */
    fun apply(text: String, entries: List<Entry>): String {
        val found = mutableListOf<Found>()
        entries.forEachIndexed { index, entry ->
            if (problemWith(entry) != null) return@forEachIndexed
            val length = keyOf(entry.wrong).let { it.codePointCount(0, it.length) }
            for (match in pattern(entry.wrong).findAll(text)) {
                val range = match.groups[1]!!.range
                if (isWhole(text, range.first, range.last + 1)) {
                    found += Found(length, range.first, index, range.last + 1, entry.right)
                }
            }
        }
        // Longest first. Everything is matched against the original text, so no replacement
        // can be changed by another entry.
        val chosen = mutableListOf<Found>()
        for (one in found.sortedWith(compareBy({ -it.length }, { it.start }, { -it.index }, { it.end }))) {
            if (chosen.all { one.end <= it.start || one.start >= it.end }) chosen += one
        }
        val out = StringBuilder()
        var position = 0
        for (one in chosen.sortedBy { it.start }) {
            out.append(text, position, one.start).append(one.right)
            position = one.end
        }
        return out.append(text, position, text.length).toString()
    }

    /** Why an entry cannot be used, or null if it is fine. */
    fun problemWith(entry: Entry): String? {
        if (Py.strip(entry.wrong).isEmpty()) return "\"wrong\" is blank"
        if (Py.strip(entry.right).isEmpty()) return "\"right\" is blank"
        if (entry.wrong.codePoints().noneMatch(::isWordPart)) return "\"wrong\" contains no letters or numbers"
        return null
    }

    /** The same for all spellings that match the same text. */
    fun keyOf(wrong: String): String =
        Py.casefold(Py.strip(wrong).split(wordGap).joinToString(" ").replace("’", "'"))

    private fun pattern(wrong: String): Regex {
        val words = Py.strip(wrong).split(wordGap).map { word ->
            word.split('\'', '’').joinToString("[$APOSTROPHES]") { if (it.isEmpty()) "" else Regex.escape(it) }
        }
        // As a lookahead, so that overlapping places are all found.
        return Py.ignoringCase("(?=(${words.joinToString("(?:${Py.S}+|$HYPHEN)")}))")
    }

    private fun isWordPart(point: Int): Boolean = Character.isLetter(point) || Py.isAlnum(point) ||
        when (Character.getType(point).toByte()) {
            Character.NON_SPACING_MARK, Character.COMBINING_SPACING_MARK, Character.ENCLOSING_MARK -> true
            else -> point < 0x10000 && point.toChar() in JOINERS
        }

    /** Whether this is not just a part of a longer word. */
    private fun isWhole(text: String, start: Int, end: Int): Boolean {
        if (start > 0 && isWordPart(text.codePointBefore(start))) return false
        if (end < text.length && isWordPart(text.codePointAt(end))) return false
        // "don't" is one word, so neither "don" nor "t" may match in it. But 's, as in
        // "cloud code's", and a French l' or d' may be attached to a match.
        if (end < text.length && text[end] in APOSTROPHES) {
            val after = text.substring(end + 1)
            if (after.isNotEmpty() && after[0].lowercaseChar() == 't' &&
                (after.length == 1 || !isWordPart(after.codePointAt(1)))
            ) {
                return false
            }
        }
        return !(start > 1 && text[start - 1] in APOSTROPHES && isWordPart(text.codePointBefore(start - 1)) &&
            Py.lower(text.substring(start, end)) in contractionEndings)
    }
}
