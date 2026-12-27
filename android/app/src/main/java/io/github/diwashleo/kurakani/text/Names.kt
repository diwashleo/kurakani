package io.github.diwashleo.kurakani.text

/**
 * English words and names inside Nepali in Roman letters: "kasto cha Weather Kathmanduko?"
 * becomes "kasto cha weather Kathmandu ko?". A word that is on no list may be a name, so it
 * stays as the speech service wrote it. The same as kurakani/names.py.
 */
object Names {
    private val tables = Shared.table("names")
    // "Nabil Bank", but not after a person. "Doctor Sharma", "South Korea".
    private val afterAName = tables.list("after_a_name").toSet()
    private val beforeAName = tables.list("before_a_name").toSet()
    private val postpositions = tables.list("postpositions")
    // These also end English words, such as "single" and "comma".
    private val onlyAfterNames = tables.list("only_after_names").toSet()
    private val expected = Shared.table("expected_words")
    private val people = expected.list("names").map(Py::lower).toSet()

    private const val NOT_BEFORE = "${Py.WORD}@./\\\\#\\&'’"
    private const val NOT_BEHIND = "(?![${Py.WORD}@/\\\\\\&]|\\.[${Py.WORD}])"

    // "Weather", but not a part of WhatsApp, Main.py, @Someone or 'Quoted'.
    private val capital = Regex("(?<![$NOT_BEFORE])[A-Z][a-z]+(?:['’][a-z]+)?$NOT_BEHIND")
    private val joined = Regex("(?<![$NOT_BEFORE\\-])[A-Za-z]+(?:${postpositions.joinToString("|")})$NOT_BEHIND")
    private val starts = Regex("[.!?…\\n]|[\"“‘]\\z")
    private val wordBefore = Regex("([A-Za-z]+) \\z")
    private val wordBehind = Regex("\\A ([A-Z][A-Za-z]+)")
    private val longPlural = Regex("(?:s|x|z|ch|sh|o)es\\z")

    private class Known {
        val names = HashSet<String>()
        /** The English words that are looked up in Devanagari too. */
        val listed = HashSet<String>()
        val ordinary = HashSet<String>()
        val phrases = tables.list("phrases").toMutableList()

        init {
            val english = EnglishLetters.words.values.toMutableList()
            for (name in listOf("places", "brands", "names").flatMap(expected::list)) {
                if (" " in name) phrases += name else names += Py.lower(name)
            }
            for (line in lines("romanized-words-v1.txt")) {
                val roman = Py.strip(line.substringAfter("=", ""))
                if (roman.startsWith("^")) names += roman.drop(1)
                if (roman.startsWith("+")) english += roman.drop(1)
            }
            for (entry in english) {
                if (entry == Py.lower(entry)) listed += Py.split(entry)
                else if (" " in entry) phrases += entry
                else names += Py.lower(entry)
            }
            for (line in lines("common-english-words-v1.txt")) ordinary += Py.split(line)
            ordinary += listed
            ordinary -= names
            listed -= names
        }

        private fun lines(name: String) =
            Shared.read("word_lists/$name").lines().filter { it.isNotBlank() && !it.startsWith("#") }
    }

    private val known by lazy { Known() }

    /** Whether it is an English word that is not a name. Also "meetings", "planned". */
    fun isOrdinary(text: String): Boolean {
        val word = Py.lower(text.replace("’", "'"))
        if (word in known.names) return false
        if (word in known.ordinary) return true
        if ("'" in word) {
            val stem = word.substringBefore("'")
            return isOrdinary(if (word.substringAfter("'") == "t") stem.dropLast(1) else stem) // doesn't: does
        }
        return stems(word).any { it.length > 2 && it in known.ordinary }
    }

    private fun stems(word: String): List<String> {
        if (word.endsWith("ies") || word.endsWith("ied") || word.endsWith("ily")) return listOf(word.dropLast(3) + "y")
        if (word.endsWith("s") && !word.endsWith("ss")) {
            // "boxes", but not James from "jam"
            return listOf(word.dropLast(1), if (longPlural.containsMatchIn(word)) word.dropLast(2) else "")
        }
        if (word.endsWith("ly")) return listOf(word.dropLast(2), word.dropLast(1) + "e") // slowly, simply
        for (ending in listOf("ing", "ed")) {
            if (word.endsWith(ending)) {
                val stem = word.dropLast(ending.length)
                val twice = stem.length > 1 && stem.last() == stem[stem.length - 2]
                return listOf(stem, stem + "e", if (twice) stem.dropLast(1) else "")
            }
        }
        return emptyList()
    }

    /** "Kathmanduko" as "Kathmandu ko", if the word before it is known. */
    fun separatePostpositions(text: String): String = text.replace(joined) { match ->
        val whole = match.value
        val ending = postpositions.first(whole::endsWith)
        val stem = whole.dropLast(ending.length)
        val word = Py.lower(stem)
        val splits = stem.length > 2 && Py.lower(whole) !in known.names && !isOrdinary(whole) &&
            (stem[0] in 'A'..'Z' && word in known.names || ending !in onlyAfterNames && word in known.listed)
        if (splits) "$stem $ending" else whole
    }

    /** A small letter for each ordinary English word that does not start a sentence.
     * ownWords are those of the user's dictionary, which stay as they are. */
    fun smallLettersInside(text: String, ownWords: List<String> = emptyList()): String {
        val kept = keptPhrases(ownWords).findAll(text).map { it.range }.toList()

        return text.replace(capital) { match ->
            val word = match.value
            val range = match.range
            val stays = kept.any { it.first <= range.last && range.first <= it.last } || !isOrdinary(word) ||
                startsSentence(text, range.first) || isPartOfAName(word, text, range)
            if (stays) word else Py.lower(word.take(1)) + word.drop(1)
        }
    }

    @Volatile private var lastPattern: Pair<List<String>, Regex>? = null

    private fun keptPhrases(ownWords: List<String>): Regex {
        lastPattern?.let { (words, pattern) -> if (words == ownWords) return pattern }
        val phrases = known.phrases + ownWords.map(Py::strip).filter { it.isNotEmpty() }
        val any = phrases.distinct().sortedByDescending { it.length }.joinToString("|") { Regex.escape(it) }
        return Regex("(?<![${Py.WORD}])(?:$any)(?![${Py.WORD}])").also { lastPattern = ownWords to it }
    }

    private fun startsSentence(text: String, start: Int): Boolean {
        var last = start // where the word before this one ends
        while (last > 0) {
            val point = text.codePointBefore(last)
            if (Py.isAlnum(point) || point == '_'.code) break
            last -= Character.charCount(point)
        }
        return last == 0 || starts.containsMatchIn(text.substring(last, start))
    }

    private fun isPartOfAName(word: String, text: String, range: IntRange): Boolean {
        val before = wordBefore.find(text.substring(0, range.first))?.groupValues?.get(1)
        if (word in afterAName && before != null && before[0] in 'A'..'Z' &&
            Py.lower(before) !in people && !isOrdinary(before)
        ) {
            return true
        }
        val behind = wordBehind.find(text.substring(range.last + 1))?.groupValues?.get(1)
        return word in beforeAName && behind != null && !isOrdinary(behind)
    }
}
