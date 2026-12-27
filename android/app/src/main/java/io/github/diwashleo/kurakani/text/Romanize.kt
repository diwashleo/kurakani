package io.github.diwashleo.kurakani.text

/**
 * Nepali in casual Roman letters: "भोलि meeting छ।" as "bholi meeting cha." A list of common
 * words, and rules for all others. The same as kurakani/romanize.py.
 */
object Romanize {
    private val tables = Shared.table("romanized")
    private val style = tables.map("style")
    private val consonants = tables.map("consonants").mapKeys { it.key[0] }
    private val signs = tables.map("signs").mapKeys { it.key[0] }
    private val vowels = tables.map("vowels")
    private val endings = tables.map("endings").toList().sortedByDescending { it.first.length }
    private val foreignEnds = tables.list("foreign_ends").toSet()
    private val lips = tables.getString("lips")
    private val nasalBefore = tables.getString("nasal_before")
    private val same = tables.map("same")

    private const val HALANT = '\u094d'
    private const val DIGITS = "०१२३४५६७८९"

    // Endings of verbs whose last "a" is spoken: गरेर, आएन, जाँदैन. And words like समय.
    private val spokenEnd =
        Regex("(?:[ेए]र|[ेए]न|दैन|[\u094dँ]दिन|[ाआोुउ]उन|छ|[इि]सक|[^ािीुूेैोौआ]य|ीय)\\z")
    private val devanagariWord = Regex("[\u0900-\u0963\u0970-\u097f\u200c\u200d]+")
    private val dropped = Regex("[\u093c\u200c\u200d\u093d\u0903]") // nukta, joiners, ऽ, visarga
    private val halfNasal = Regex("[ङञणनम]\u094d(?=[क-ह])")
    private val spaceBeforeStop = Regex("${Py.S}+(?=[।॥])")
    private val stops = Regex("[।॥]+")

    /** Lines like "हुन्छ = hunxa". "^" marks a name and "+" an English word. */
    private class Words {
        val exact = HashMap<String, String>()
        private val folded = HashMap<String, String>()

        init {
            for (line in Shared.read("word_lists/romanized-words-v1.txt").lineSequence().map(Py::strip)) {
                if (line.isEmpty() || line.startsWith("#")) continue
                val word = normal(Py.strip(line.substringBefore("=")))
                val roman = Py.strip(line.substringAfter("="))
                exact[word] = roman
                folded.putIfAbsent(fold(word), roman)
            }
        }

        fun find(word: String): String? = exact[word] ?: folded[fold(word)]
    }

    private val words by lazy { Words() }

    /** Every Nepali word in Roman letters, and numbers in digits. English words only change
     * their first letter: see Names. */
    fun byRules(text: String, ownWords: List<String> = emptyList()): String {
        val roman = NepaliNumbers.toDigits(plainSigns(EnglishLetters.separateEndings(text)))
            .replace(devanagariWord) { spellWord(it.value) }
        return Names.smallLettersInside(Names.separatePostpositions(roman), ownWords)
    }

    fun spellWord(word: String): String {
        val roman = roman(normal(word))
        return when {
            roman.startsWith("^") -> inStyle(roman.substring(1)).let { it.take(1).uppercase() + it.drop(1) }
            roman.startsWith("+") -> {
                val english = roman.substring(1).substringBefore(" ")
                english + inStyle(roman.substring(1 + english.length))
            }
            else -> inStyle(roman)
        }
    }

    private fun normal(word: String): String =
        Py.nfc(Py.nfd(word).replace(dropped, "")).replace("त्त्व", "त्व")

    /** The same for different ways to write one word: शहर and सहर, लिङ्ग and लिंग. */
    private fun fold(word: String): String =
        Py.translate(word.replace(halfNasal, "ं"), same).trimEnd(HALANT)

    private fun plainSigns(text: String): String {
        val digits = text.map { if (it in DIGITS) '0' + DIGITS.indexOf(it) else it }.joinToString("")
        return digits.replace(spaceBeforeStop, "").replace(stops, ".")
    }

    private fun inStyle(spelling: String): String = spelling
        .replace("X", style.getValue("chchha")).replace("x", style.getValue("chha"))
        .replace("A", style.getValue("first_aa")).replace("F", style.getValue("pha"))
        .replace("K", style.getValue("ksha")).replace("G", style.getValue("gya"))

    /** With the signs of the word list. */
    private fun roman(word: String): String {
        words.find(word)?.let { return it }
        for ((ending, roman) in endings) {
            if (!word.endsWith(ending)) continue
            val stem = word.dropLast(ending.length)
            if (stem.length > 1 && stem.last() != HALANT) {
                val start = roman(stem)
                // "mess ma" and "Kathmandu ma", as with English words in English letters:
                // "Zoom ma". But "gharma", and "file haruma".
                val space = if (start[0] in "^+" && " " !in start) " " else ""
                return start + space + roman
            }
        }
        if (word.startsWith("न") && word.length > 3) {
            val rest = words.exact[word.substring(1)]
            if (rest != null && rest[0] !in "^+") return "na$rest" // not: नदिन, नगरेको
        }
        return spell(word)
    }

    /** vowel is null for an "a" that is not written, and "" where a halant ends the word. */
    private class Syllable(val onset: String, val vowel: String?, var nasal: Char? = null)

    private fun syllables(word: String): List<Syllable> {
        val found = mutableListOf<Syllable>()
        var onset = ""
        var i = 0
        while (i < word.length) {
            val char = word[i]
            if (char in consonants) {
                onset += char
                val after = word.getOrNull(i + 1)
                if (after == HALANT) {
                    i++
                    if (i + 1 >= word.length) {
                        found += Syllable(onset, "")
                        onset = ""
                    }
                } else {
                    val sign = after?.let { signs[it] }
                    if (sign != null) i++
                    found += Syllable(onset, sign)
                    onset = ""
                }
            } else if (char.toString() in vowels) {
                found += Syllable("", char.toString())
            } else if (char in "ंँ" && found.isNotEmpty()) {
                found.last().nasal = char
            }
            i++
        }
        return found
    }

    private fun spellOnset(onset: String): String {
        val out = StringBuilder()
        var i = 0
        while (i < onset.length) {
            val two = onset.substring(i, minOf(i + 2, onset.length))
            when {
                two == "कष" -> { out.append("K"); i += 2 }
                two == "जञ" -> { out.append("G"); i += 2 }
                two == "चछ" -> { out.append("X"); i += 2 }
                two.length == 2 && two[0] == 'ङ' && two[1] in "कखगघ" -> { out.append("n"); i++ }
                else -> {
                    val soft = onset[i] == 'व' && (onset.getOrNull(i - 1) == 'र' || onset.getOrNull(i + 1) == 'य')
                    out.append(if (soft) "b" else consonants.getValue(onset[i])) // पर्व, व्यक्ति
                    i++
                }
            }
        }
        return out.toString()
    }

    /** One word without endings, by the rules alone. */
    private fun spell(word: String): String {
        val parts = syllables(word)
        val last = parts.size - 1
        // The last "a" is silent (घर), but not after two consonants (मित्र) or alone (छ).
        var lastIsSilent = false
        if (last > 0 && parts[last].vowel == null) {
            val onset = parts[last].onset
            val single = onset.length == 1 || onset.takeLast(2) in foreignEnds
            lastIsSilent = single && parts[last].nasal == null && !spokenEnd.containsMatchIn(word)
        }
        val out = StringBuilder()
        parts.forEachIndexed { i, part ->
            var letters = spellOnset(part.onset)
            if (i == 0 && part.onset.startsWith("व") &&
                (part.vowel == "i" || part.vowel == "ri" || part.onset.getOrNull(1) == 'र')
            ) {
                letters = "b" + letters.drop(1) // विचार, वृद्ध
            }
            out.append(letters)
            val vowel = part.vowel
            if (vowel == null) {
                if (!(i == last && lastIsSilent)) out.append("a")
            } else if (vowel in vowels) {
                out.append(if (vowel == "आ" && i == 0) "A" else if (vowel == "ए" && i > 0) "ye" else vowels.getValue(vowel))
            } else {
                out.append(vowel)
            }
            val following = if (i < last) parts[i + 1].onset.firstOrNull() else null
            if (following != null) {
                if (part.nasal == 'ं') {
                    out.append(if (following in lips) "m" else "n")
                } else if (part.nasal == 'ँ' && following in nasalBefore && out.endsWith("a")) {
                    out.append("n")
                }
            }
        }
        return out.toString()
    }
}
