package io.github.diwashleo.kurakani.text

/**
 * Tidies up dictated English without changing any real word: the built-in rules that are used
 * without Groq, or if it fails. The same as clean_by_rules() in kurakani/cleanup.py.
 */
object EnglishCleanup {
    private const val S = Py.S
    private const val W = Py.WORD
    private val tables = Shared.table("cleanup")
    internal val scales: Map<String, Long> =
        tables.getJSONObject("scales").let { t -> t.keys().asSequence().associateWith { t.getLong(it) } }
    internal val numbers: Map<String, Int> = buildMap {
        put("oh", 0)
        tables.list("small_numbers").forEachIndexed { value, word -> put(word, value) }
        tables.list("ordinals").forEachIndexed { value, word -> put(word, value) }
        tables.list("tens").forEachIndexed { i, word -> put(word, 10 * (i + 2)) }
        tables.list("tens").forEachIndexed { i, word -> put(word.dropLast(1) + "ieth", 10 * (i + 2)) }
    }

    // Not as part of a longer word: "uh-huh" and "uh-oh" stay.
    private const val FILLER = "(?<![$W'’\\-])(?:u+m+|u+h+|er|erm+|hmm+)(?![$W'’]|-[$W])"
    private val fillers = Py.ignoringCase("$FILLER(?:[$SPACE_COMMA]+$FILLER)*")

    // A comma after these belongs to them, not to the filler: "So, um, I think".
    private val introductions = tables.list("introductions").toSet()

    // The next item of a list follows: "apples, um, pears, and plums".
    private val listAhead = Regex("[$W'’\\-]+(?:,|$S+(?:and|or)$S)")
    private val validRepeats = tables.list("valid_repeats").toSet()

    // Repeating these is an accident even with a comma in between: "I, I think".
    private val stutters = tables.list("stutters").toSet()
    private val repeated = Py.ignoringCase(
        "(?<![$W'’.\\-])([${Py.LETTER}]+(?:['’\\-][${Py.LETTER}]+)*)((?:,?$S+\\1)+)(?![$W'’\\-])"
    )

    // A full stop after these does not end a sentence.
    private val abbreviations = tables.list("abbreviations").toSet()

    private val spaceOrComma = Regex("[$SPACE_COMMA]")
    private val emptyBrackets = Regex("\\($S*\\)")
    private val twoDashes = Regex("([—–])$S*[—–]")
    private val commas = Regex(",(?:$S*,)+")
    private val commaBeforeMark = Regex(",$S*(?=[.!?;:])")
    private val spaceBeforeMark = Regex("$S+(?=[,!?;:…)]|\\.(?![$W]))") // not before ".5" or ".env"
    private val spaceAfterBracket = Regex("\\($S+")
    private val token = Regex("${Py.NOT_S}+")
    private val markFirst = Regex("^(?:[$SPACE_COMMA;!?…]|\\.(?![$W]))+")
    private val address = Regex("[/@\\\\]|www\\.")
    private val closedUp = Regex("([,;!?])(?=[${Py.LETTER}])")
    private val closedUpStop = Regex("([a-z]{2}\\.)(?=[A-Z][a-z])")
    private val smallI = Regex(
        "(?<![$W'’.@/\\\\(\\-])i(?=['’](?:m|ve|ll|d|s)(?![$W])|[$SPACE_COMMA;:!?)\"”]|\\.(?![$W])|\\z)"
    )
    private val spaces = Regex("$S+")
    private val specialWord = Regex("[$W][.@/\\\\_][$W]")

    /** Empty if only fillers were said. */
    fun clean(raw: String): String {
        var text = Py.split(raw).joinToString(" ")
        text = removeFillers(text)
        text = collapseRepeats(text)
        text = fixSpacing(text)
        return if (Py.anyAlnum(text)) addFullStop(capitalize(text)) else ""
    }

    private fun removeFillers(raw: String): String {
        var text = raw
        var position = 0
        while (true) {
            val match = (if (position <= text.length) fillers.find(text, position) else null) ?: break
            if (isUpper(match.value)) { // ER and UM are abbreviations
                position = match.range.last + 1
                continue
            }
            var left = Py.rstrip(text.substring(0, match.range.first))
            var right = text.substring(match.range.last + 1).trimStart { Py.isSpace(it) }
            val commaLeft = left.endsWith(",")
            val commaRight = right.startsWith(",")
            left = left.trimEnd(',', ' ')
            right = right.trimStart(',', ' ')
            val joint: String
            if (left.isEmpty() || left.last() in ".!?…:;") {
                // It began a sentence. "Um." or "Hmm?" was a whole one.
                right = right.trimStart { it in ".!?…, " }
                joint = if (left.isEmpty()) "" else " "
            } else if (right.isEmpty() || right[0] in ".!?…;:)" || left.last() == '(') {
                joint = ""
            } else if (commaLeft && (!commaRight || commaBelongs(left, right))) {
                joint = ", "
            } else {
                joint = " "
            }
            position = left.length
            text = left + joint + right
        }
        text = text.replace(emptyBrackets, "")
        // What "I think — um — that" leaves.
        return text.replace(twoDashes) { it.groupValues[1] }
    }

    private fun commaBelongs(left: String, right: String): Boolean {
        val lastWord = Py.lower(left.split(spaceOrComma).last())
        return lastWord in introductions || lastWord in numbers || isDigit(lastWord.last()) ||
            listAhead.matchesAt(right, 0)
    }

    private fun isDigit(char: Char): Boolean =
        char.isDigit() || (char.category == CharCategory.OTHER_NUMBER && Character.getNumericValue(char) in 0..9)

    private fun isUpper(text: String): Boolean = text.any { it.isUpperCase() } && text.none { it.isLowerCase() }

    private fun collapseRepeats(text: String): String = buildString {
        var position = 0
        // Android does not see İ as an upper case i, unlike Python and Java.
        for (match in repeated.findAll(text.replace('İ', 'i'))) {
            append(text, position, match.range.first).append(collapseRepeat(match, text))
            position = match.range.last + 1
        }
        append(text, position, text.length)
    }

    private fun collapseRepeat(match: MatchResult, text: String): String {
        val word = text.substring(match.groups[1]!!.range)
        val lower = Py.lower(word)
        val keep = lower in validRepeats ||
            lower.split("-").any { it in numbers || it in scales } ||
            (word.length == 1 && isUpper(word) && word != "I") || // spelling: A A A
            ("," in match.groupValues[2] && lower !in stutters) // "location, location"
        return if (keep) text.substring(match.range) else word
    }

    private fun fixSpacing(raw: String): String {
        var text = raw.replace(commas, ",")
        text = text.replace(commaBeforeMark, "")
        text = text.replace(spaceBeforeMark, "")
        text = text.replace(spaceAfterBracket, "(")
        text = text.replace(token) { openUp(it.value) }
        return Py.rstrip(text.replace(markFirst, ""))
    }

    /** Puts missing spaces back after punctuation: "hello,world". */
    private fun openUp(token: String): String {
        if (address.containsMatchIn(token)) return token
        // "done.Next", but not "example.com" or "U.S."
        return token.replace(closedUp) { it.value + " " }.replace(closedUpStop) { it.value + " " }
    }

    private fun capitalize(raw: String): String {
        val tokens = Py.splitKeeping(raw.replace(smallI, "I"), spaces).toMutableList()
        var startsSentence = true
        for (i in tokens.indices) {
            val core = tokens[i].trim { it in "\"'“”‘’()[] \t\n" }
            if (core.isEmpty()) continue
            // Leave iPhone, example.com and main.py alone.
            val special = core.drop(1).any { it.isUpperCase() } || specialWord.containsMatchIn(core)
            if (startsSentence && core[0].isLowerCase() && !special) {
                val at = tokens[i].indexOf(core[0])
                tokens[i] = tokens[i].substring(0, at) + core[0].uppercase() + tokens[i].substring(at + 1)
            }
            startsSentence = core.last() in ".!?" && !core.endsWith("..") &&
                Py.lower(core.trimEnd('.')) !in abbreviations
        }
        return tokens.joinToString("")
    }

    private fun addFullStop(text: String): String {
        val end = text.trimEnd { it in "\"'”’)]" }.lastOrNull()
        if (end != null && end in ".!?…:") return text
        return text.trimEnd { it in ",;-–— " } + "."
    }
}

private const val SPACE_COMMA = Py.SPACE + ","
