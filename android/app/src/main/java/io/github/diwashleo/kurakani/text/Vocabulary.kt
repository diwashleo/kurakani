package io.github.diwashleo.kurakani.text

/**
 * The hint that tells Whisper which unusual words to expect: the user's own ones, and places,
 * brands and names of Nepal. The same as kurakani/vocabulary.py.
 */
object Vocabulary {
    private const val MAX_TOKENS = 200
    private const val NO_SPEECH = 0.5 // above this, Whisper itself thinks that nobody spoke
    private val word = Regex("[\\p{L}\\p{N}]+")
    private val builtIn = Shared.table("expected_words").let { it.list("places") + it.list("brands") + it.list("names") }

    fun buildHint(userWords: List<String>): String {
        val chosen = mutableListOf<String>()
        val seen = HashSet<String>()
        for (entry in userWords + builtIn) {
            val one = Py.split(entry).joinToString(" ")
            if (one.isEmpty() || Py.casefold(one) in seen) continue
            // A shorter one further down may still fit.
            if (estimateTokens((chosen + one).joinToString(", ")) >= MAX_TOKENS) continue
            chosen += one
            seen += Py.casefold(one)
        }
        return chosen.joinToString(", ")
    }

    private fun estimateTokens(text: String): Int = text.codePointCount(0, text.length) / 2 + 1

    /** Whether the text only repeats words of the hint that were not spoken. */
    fun isEcho(text: String, hint: String, noSpeech: Double): Boolean {
        var words = words(text)
        val entries = hint.split(",").map(::words).filter { it.isNotEmpty() }.distinct().sortedByDescending { it.size }
        if (words.isEmpty() || entries.isEmpty()) return false
        var found = 0
        while (words.isNotEmpty()) {
            val entry = entries.firstOrNull { words.take(it.size) == it } ?: return false
            words = words.drop(entry.size)
            found++
        }
        return found >= 3 || noSpeech > NO_SPEECH
    }

    private fun words(text: String): List<String> = word.findAll(Py.casefold(text)).map { it.value }.toList()
}
