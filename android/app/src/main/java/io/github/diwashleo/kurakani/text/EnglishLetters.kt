package io.github.diwashleo.kurakani.text

/**
 * English words back in English letters: "त्यो फाइल इमेलमा पठाउ" as "त्यो file email मा पठाउ".
 * The same as kurakani/english_letters.py, with the same word lists.
 */
object EnglishLetters {
    private val tables = Shared.table("english_words")
    private val endings = tables.list("endings").sortedByDescending { it.length }
    private val verbs = tables.list("verbs")
    private val punctuation = tables.getString("punctuation")
    private val same = tables.map("same")
    private val devanagari = Regex("[\u0900-\u097f]")
    private val halfNasal = Regex("[ङञणनम]\u094d(?=[क-ह])")

    // English letters with Devanagari right behind them. "।" is not part of a word.
    private val joined = Regex("(?<=[A-Za-z])[\u0900-\u0963\u200c\u200d]+")

    /** Folded Devanagari -> English. */
    val words: Map<String, String> by lazy {
        readWords("word_lists/english-words-v1.txt") + readWords("word_lists/english-words-v2.txt")
    }

    fun hasDevanagari(text: String): Boolean = devanagari.containsMatchIn(text)

    /** A word in Devanagari, without spelling differences that don't change its sound:
     * इमेल and ईमेल, मिटिङ and मिटिंग become the same. */
    fun fold(word: String): String {
        val plain = Py.nfd(word).replace("\u093c", "").replace("\u200c", "").replace("\u200d", "")
        return Py.translate(Py.nfc(plain).replace(halfNasal, "ं"), same).trimEnd('\u094d')
    }

    fun readWords(name: String): Map<String, String> {
        val table = LinkedHashMap<String, String>()
        for (line in Shared.read(name).lineSequence().map(Py::strip)) {
            if (line.isEmpty() || line.startsWith("#") || line.startsWith("[")) continue
            val english = Py.strip(line.substringBefore("="))
            for (spelling in line.substringAfter("=").split(",")) {
                val key = Py.split(spelling).joinToString(" ", transform = ::fold)
                if (key.isNotEmpty()) table[key] = english
            }
        }
        return table
    }

    /** What is done with every answer of ElevenLabs. */
    fun inEnglishLetters(text: String): String =
        if (hasDevanagari(text)) separateEndings(toEnglishLetters(text)) else text

    /** Each listed English word in English letters, and its Nepali ending as a word of its
     * own: "इमेलमा" as "email मा". */
    fun toEnglishLetters(text: String, table: Map<String, String> = words): String {
        val tokens = Py.split(text)
        val out = mutableListOf<String>()
        var i = 0
        while (i < tokens.size) {
            val (lead, word, tail) = strip(tokens[i])
            // Two words for one English word: "फेस बुक", "थ्याङ्क यु".
            if (i + 1 < tokens.size && tail.isEmpty()) {
                val (lead2, word2, tail2) = strip(tokens[i + 1])
                val pair = if (lead2.isEmpty()) splitPair(word, word2, table) else null
                if (pair != null) {
                    out += lead + listOf(pair.first, pair.second).filter { it.isNotEmpty() }.joinToString(" ") + tail2
                    i += 2
                    continue
                }
            }
            val found = if (word.isNotEmpty()) split(word, table) else null
            out += if (found != null) {
                val (english, rest) = found
                lead + english + (if (rest.isNotEmpty()) " $rest" else "") + tail
            } else {
                tokens[i]
            }
            i++
        }
        return out.joinToString(" ")
    }

    /** "brandको" as "brand को". */
    fun separateEndings(text: String): String =
        text.replace(joined) { (if (isEnding(it.value)) " " else "") + it.value }

    /** (English, the rest) if the word is a listed one with endings or a verb on it. */
    private fun split(word: String, table: Map<String, String>): Pair<String, String>? {
        table[fold(word)]?.let { return it to "" }
        for (cut in word.length - 1 downTo 2) {
            val rest = word.substring(cut)
            if (isEnding(rest)) table[fold(word.substring(0, cut))]?.let { return it to rest }
        }
        return null
    }

    private fun splitPair(first: String, second: String, table: Map<String, String>): Pair<String, String>? {
        val start = fold(first) + " "
        for (cut in second.length downTo 2) {
            val rest = second.substring(cut)
            if (rest.isEmpty() || isEnding(rest)) {
                table[start + fold(second.substring(0, cut))]?.let { return it to rest }
            }
        }
        return null
    }

    private fun isEnding(text: String): Boolean {
        if (verbs.any { text.startsWith(it) }) return true
        var rest = text
        repeat(3) {
            val ending = endings.firstOrNull { rest.startsWith(it) } ?: return false
            rest = rest.substring(ending.length)
            if (rest.isEmpty()) return true
        }
        return false
    }

    /** (punctuation before, the word, punctuation after). */
    private fun strip(token: String): Triple<String, String, String> {
        var start = 0
        var end = token.length
        while (start < end && token[start] in punctuation) start++
        while (end > start && token[end - 1] in punctuation) end--
        return Triple(token.substring(0, start), token.substring(start, end), token.substring(end))
    }
}
