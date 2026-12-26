package io.github.diwashleo.kurakani.text

import io.github.diwashleo.kurakani.text.EnglishLetters.fold

/**
 * Cleans up dictated Nepali, also mixed with English, on this phone: takes out the sounds of
 * thinking and what the speaker corrected, but only if it is clear what replaces what.
 * The same as kurakani/nepali_cleanup.py.
 */
object NepaliCleanup {
    private const val S = Py.S
    private const val SPACE = Py.SPACE
    private const val MARKS = "।.!?…"
    private const val END = "(?=[$SPACE,$MARKS]|\\z)"
    private const val LATIN = "u+h+m*|u+m+|h?mm+|erm+"

    // "अँ" at the start of a sentence can mean yes, so there it stays. "अ" never does.
    private const val ALWAYS = "(?:अ+ऽ*|उ+म+्?म?|अ+म+्म|ह+म+्म+|$LATIN)$END"
    private const val FILLER = "(?:अँ+|अं+|$ALWAYS)$END"
    private const val DOTS = "(?:,|…|\\.{2,})?"
    private val fillers = Py.ignoringCase("(?<=[^$SPACE$MARKS])(,?)(?:$S+$FILLER$DOTS)+")
    private val fillerFirst =
        Py.ignoringCase("(^|[$MARKS]$S+)(?:$ALWAYS$DOTS$S*(?![$SPACE$MARKS]|\\z))+")

    // "हिजो हामी अ हिजो हामी": started again after thinking.
    private val again = Py.ignoringCase(
        "(?<!${Py.NOT_S})([^$SPACE,$MARKS]+(?:$S+[^$SPACE,$MARKS]+){0,3}),?(?:$S+$FILLER$DOTS)+$S+\\1$END"
    )

    // "तपाईं?आज"
    private val noSpace =
        Regex("(?<=[\u0900-\u097f][?!।])(?=[${Py.LETTER}])|(?<=[A-Za-z][?!।])(?=[\u0904-\u0963])")

    private const val NO = "(?:होइन|हैन)"
    private const val SORRY = "(?:sorry|सरी|सोरी)"
    private val marker = Py.ignoringCase(
        "(?<!${Py.NOT_S})(?:$SORRY(?:,?$S+$SORRY)*(?:,?$S+ए)?(?:,?$S+$NO(?=,|$S+$NO))*" +
            "|ए,?$S+$NO(?:,?$S+$NO)*|$NO,?$S+$NO|no$S+wait|i$S+mean),?(?=$S)"
    )

    // Said to the end, so "sorry" after it is probably an apology: "ढिला भयो sorry म...".
    private val finished = Regex(
        "(?:छ|छु|छौ|छौँ|छौं|छन्|छस्|्यो|यो|यौ|यौँ|यौं|ए|एँ|ेँ|ें|े|िन|ैन|ेन|एन|ेको|एको|ेका|एका|न्|नन्|हो|ला|उ|ऊ|नु|ोस्|स्)\\z"
    )
    private val days = Shared.table("nepali_cleanup").list("days").map(::fold).toSet()
    private val longEndings = Shared.table("nepali_cleanup").list("long_endings").map(::fold)
    private val sentenceGap = Regex("(?<=[$MARKS])$S+|\\n+")
    private val noWords = setOf(fold("होइन"), fold("हैन"))

    fun clean(text: String): String {
        var result = text.replace(noSpace, " ")
        result = result.replace(again) { it.groupValues[1] }
        result = removeFillers(result)
        return Py.splitKeeping(result, sentenceGap)
            .mapIndexed { i, part -> if (i % 2 == 1) part else makeCorrections(part) }
            .joinToString("")
    }

    private fun removeFillers(text: String): String {
        val started = text.replace(fillerFirst) { it.groupValues[1] }
        return started.replace(fillers) { match ->
            val rest = started.substring(match.range.last + 1).trimStart { Py.isSpace(it) }
            if (rest.isNotEmpty() && rest[0] !in MARKS) match.groupValues[1] else ""
        }
    }

    private fun makeCorrections(sentence: String): String {
        var result = sentence
        repeat(5) {
            val corrected = marker.findAll(result).firstNotNullOfOrNull { match ->
                val before = Py.split(result.substring(0, match.range.first))
                val after = Py.split(result.substring(match.range.last + 1))
                if (before.isNotEmpty() && after.isNotEmpty()) correct(before, after) else null
            } ?: return result
            result = corrected.joinToString(" ")
        }
        return result
    }

    private fun key(word: String): String = Py.casefold(fold(word.trim { it in ",$MARKS" }))

    /** The words of both, without what was replaced. Null if that is not clear. */
    private fun correct(before: List<String>, after: List<String>): List<String>? {
        val old = before.map(::key)
        val new = after.map(::key)
        if (new.size > 2 && new[1] in noWords && new[0] in old) {
            // "अस्ति हामी sorry अस्ति होइन हिजो": not अस्ति but हिजो.
            var at = old.lastIndexOf(new[0])
            var words = after.drop(2)
            var keys = new.drop(2)
            if (keys.getOrNull(1) == keys[0]) {
                words = words.drop(1)
                keys = keys.drop(1)
            }
            val tail = old.drop(at + 1)
            if (tail.isNotEmpty() && tail.none { it in keys.take(4) }) {
                val kept = before.subList(at + 1, before.size - 1) + before.last().trimEnd(',')
                return before.take(at) + words.take(1) + kept + words.drop(1)
            }
            if (at > 0 && old[at - 1] == keys[0]) at--
            return before.take(at) + words
        }

        // The same words again with something changed: "Sarah लाई sorry Sam लाई".
        for (size in minOf(6, old.size, new.size) downTo 2) {
            val a = old.takeLast(size)
            val b = new.take(size)
            val same = a.zip(b).count { (x, y) -> x == y }
            if (a.last() == b.last() && a != b && same * 2 >= size) return before.dropLast(size) + after
        }
        if (sameKind(old.last(), new[0])) return before.dropLast(1) + after
        // Started again from an earlier word: "हामी भोलि sorry हामी पर्सि जान्छौं".
        if (new[0] in old.takeLast(5) &&
            (old.last() == new[0] || !finished.containsMatchIn(before.last().trim(',')) || old.last() in new)
        ) {
            return before.take(old.lastIndexOf(new[0])) + after
        }
        return null
    }

    /** Whether one word can only replace the other: two days, two numbers, or two words such
     * as सीतालाई and गीतालाई. */
    private fun sameKind(a: String, b: String): Boolean {
        if (a == b) return false
        if (a in days && b in days) return true
        if (isNumber(a) && isNumber(b)) return true
        return longEndings.any { a.endsWith(it) && b.endsWith(it) && a.length > it.length && b.length > it.length }
    }

    private fun isNumber(word: String): Boolean =
        Py.isDecimal(word) || NepaliNumbers.numbers[word].let { it != null && it != 1 && it != 6 }
}
