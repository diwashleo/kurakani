package io.github.diwashleo.kurakani.text

/** The steps between what was heard and what is typed, as in kurakani/main.py. */
object Writing {
    /** The answer of ElevenLabs, with only one of each runaway repeat, only Nepali and English
     * letters, and English words in English letters. */
    fun fromElevenLabs(answer: String): String =
        EnglishLetters.inEnglishLetters(Letters.toNepaliLetters(Repeats.cutRunaway(answer)))

    /** The cleanup that needs no internet. */
    fun cleanByRules(text: String): String =
        if (EnglishLetters.hasDevanagari(text)) NepaliCleanup.clean(text) else EnglishCleanup.clean(text)

    /** The last steps: the letters Nepali is written in, and the personal dictionary. */
    fun finish(cleaned: String, romanized: Boolean, entries: List<Entry>): String {
        var text = cleaned
        if (romanized && EnglishLetters.hasDevanagari(text)) {
            // Entries for words in Devanagari would no longer be found afterwards.
            text = Dictionary.apply(text, entries.filter { EnglishLetters.hasDevanagari(it.wrong) })
            text = Romanize.byRules(text, entries.map { it.right })
        }
        return Dictionary.apply(text, entries)
    }
}
