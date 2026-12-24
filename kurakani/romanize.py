"""Nepali in casual Roman letters: "भोलि meeting छ।" as "bholi meeting cha."

Each Nepali word is looked up in a list of common words with their usual spellings (in
word_lists), and rules spell all others. It happens on this computer, takes less than a
millisecond, and leaves English words, the order and the punctuation alone. Spoken
numbers become digits (nepali_numbers.py).
Groq was tried for this, and was right less often.
"""

import functools
import logging
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .logs import CONSOLE_ONLY
from .nepali_numbers import to_digits

log = logging.getLogger(__name__)

WORDS_PATH = Path(__file__).resolve().parent / "word_lists" / "romanized-words-v1.txt"


# --- The style. Everything that is a matter of taste is here ------------------------


@dataclass(frozen=True)
class Style:
    """How sounds are written that people spell in different ways.

    The word list writes x for छ and X for च्छ, so that these also hold for its words.
    """
    chha: str = "ch"  # छ: cha, huncha, garchu. "chh" or "x" are other habits
    chchha: str = "chh"  # च्छ: achha
    first_aa: str = "aa"  # आ at the start of a word: aaja, aama
    pha: str = "f"  # फ: feri
    ksha: str = "ksh"  # क्ष: kshetra
    gya: str = "gy"  # ज्ञ: gyan


CASUAL = Style()


# --- The rules -------------------------------------------------------------------

_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "x", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "F", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "w",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
}
_SIGNS = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "ॄ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॅ": "e", "ॉ": "o", "ॆ": "e", "ॊ": "o",
}
_VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऍ": "e", "ऑ": "o",
}
_HALANT = "्"
_LIPS = "पफबभम"
# ँ is only heard as an n after "a" and before these: पाँच, but not in जाँदा or आउँछ.
_NASAL_BEFORE = "कखगघचजझटठडढतथध"

# What Nepali writes onto a word, with the usual spelling.
_ENDINGS = dict(sorted({
    "हरू": "haru", "हरु": "haru", "लाई": "lai", "लाइ": "lai", "बाट": "bata",
    "देखि": "dekhi", "सम्म": "samma", "सँग": "sanga", "संग": "sanga", "सङ्ग": "sanga",
    "सँगै": "sangai", "संगै": "sangai", "सित": "sita", "भन्दा": "bhanda", "तिर": "tira",
    "मा": "ma", "को": "ko", "का": "ka", "की": "ki", "ले": "le", "नै": "nai", "मै": "mai",
    "पछि": "paxi", "अघि": "aghi", "मध्ये": "madhye", "भित्र": "bhitra", "बीच": "bich",
    "मुनि": "muni", "माथि": "mathi", "सहित": "sahit", "अनुसार": "anusar", "भरि": "bhari",
    "जस्तो": "jasto", "जस्तै": "jastai", "चाहिँ": "chahi", "चाहिं": "chahi", "कै": "kai",
    "वाला": "wala", "वाली": "wali", "प्रति": "prati", "बारे": "bare", "मात्र": "matra",
    "द्वारा": "dwara", "तर्फ": "tarFa", "स्वरूप": "swarup",
}.items(), key=lambda item: -len(item[0])))

# Endings of verbs whose last "a" is spoken: गरेर, आएन, जाँदैन, गर्दिन, पठाउन, आउँछ.
# And words like समय and भारतीय.
_SPOKEN_END = re.compile("(?:[ेए]र|[ेए]न|दैन|[\u094dँ]दिन|[ाआोुउ]उन|छ|[इि]सक|[^ािीुूेैोौआ]य|ीय)$")
# Only in words from other languages, where nothing follows: रिपोर्ट, फिल्म.
_FOREIGN_ENDS = {"नट", "नड", "रट", "रड", "सट", "लट", "लड", "नस", "कस", "रस", "पस", "फट", "कट", "लम"}
_DEVANAGARI_WORD = re.compile("[\u0900-\u0963\u0970-\u097f\u200c\u200d]+")
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _normal(word: str) -> str:
    word = unicodedata.normalize("NFD", word)
    word = re.sub("[\u093c\u200c\u200d\u093dः]", "", word)  # nukta, joiners, ऽ, visarga
    return unicodedata.normalize("NFC", word).replace("त्त्व", "त्व")


def _syllables(word: str) -> list[list]:
    """[consonants, vowel, whether ं or ँ follows]. The vowel is None for the silent
    "a" candidates, and "" where a halant ends the word."""
    found: list[list] = []
    onset = ""
    i = 0
    while i < len(word):
        char = word[i]
        if char in _CONSONANTS:
            onset += char
            after = word[i + 1 : i + 2]
            if after == _HALANT:
                i += 1
                if i + 1 >= len(word):
                    found.append([onset, "", ""])
                    onset = ""
            elif after in _SIGNS and after:
                i += 1
                found.append([onset, _SIGNS[after], ""])
                onset = ""
            else:
                found.append([onset, None, ""])
                onset = ""
        elif char in _VOWELS:
            found.append(["", char, ""])
        elif char in "ंँ" and found:
            found[-1][2] = char
        i += 1
    return found


def _spell_onset(onset: str) -> str:
    out = ""
    i = 0
    while i < len(onset):
        two = onset[i : i + 2]
        if two == "कष":
            out, i = out + "K", i + 2
        elif two == "जञ":
            out, i = out + "G", i + 2
        elif two == "चछ":
            out, i = out + "X", i + 2
        elif two[0] == "ङ" and len(two) == 2 and two[1] in "कखगघ":
            out, i = out + "n", i + 1
        else:
            letter = _CONSONANTS[onset[i]]
            if onset[i] == "व" and (onset[i - 1 : i] == "र" or onset[i + 1 : i + 2] == "य"):
                letter = "b"  # पर्व, व्यक्ति
            out, i = out + letter, i + 1
    return out


def _spell(word: str) -> str:
    """One word without endings, by the rules alone. With the signs of the word list."""
    parts = _syllables(word)
    last = len(parts) - 1
    spoken = [vowel is None for _, vowel, _ in parts]  # an "a" that is not written
    # The last one is silent (घर), but not after two consonants (मित्र) or alone (छ).
    # In the middle of a word it is nearly always spoken; the list has the others.
    if last > 0 and spoken[last]:
        onset, _, nasal = parts[last]
        single = len(onset) == 1 or onset[-2:] in _FOREIGN_ENDS
        if single and not nasal and not _SPOKEN_END.search(word):
            spoken[last] = False
    out = ""
    for i, (onset, vowel, nasal) in enumerate(parts):
        letters = _spell_onset(onset)
        if i == 0 and onset[:1] == "व" and (vowel in ("i", "ri") or onset[1:2] == "र"):
            letters = "b" + letters[1:]  # विचार, वृद्ध
        out += letters
        if vowel is None:
            out += "a" if spoken[i] else ""
        elif vowel in _VOWELS:
            if vowel == "आ" and i == 0:
                out += "A"
            elif vowel == "ए" and i:
                out += "ye"  # गएको: gayeko
            else:
                out += _VOWELS[vowel]
        else:
            out += vowel
        following = parts[i + 1][0][:1] if i < last else ""
        if nasal == "ं" and following:
            out += "m" if following in _LIPS else "n"
        elif nasal == "ँ" and following and following in _NASAL_BEFORE and out.endswith("a"):
            out += "n"
    return out


def _in_style(spelling: str, style: Style) -> str:
    for sign, letters in (
        ("X", style.chchha), ("x", style.chha), ("A", style.first_aa), ("F", style.pha),
        ("K", style.ksha), ("G", style.gya),
    ):
        spelling = spelling.replace(sign, letters)
    return spelling


# --- The word list -----------------------------------------------------------------


_SAME = str.maketrans({"ी": "ि", "ई": "इ", "ू": "ु", "ऊ": "उ", "श": "स", "ष": "स", "ण": "न", "ँ": "ं"})


def _fold(word: str) -> str:
    """The same for different ways to write one word: शहर and सहर, लिङ्ग and लिंग.
    Not for words that sound different: खायो and खायौ."""
    word = re.sub("[ङञणनम]\u094d(?=[क-ह])", "ं", word)
    return word.translate(_SAME).rstrip(_HALANT)


class Words:
    """Lines like "हुन्छ = hunxa". A name starts with "^": "^नेपाल = nepal" is Nepal.
    "+" is an English word: "मेस = +mess"."""

    def __init__(self, path: Path = WORDS_PATH):
        self.exact: dict[str, str] = {}
        self._folded: dict[str, str] = {}
        for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            nepali, _, roman = (part.strip() for part in line.partition("="))
            if not nepali or not re.fullmatch(r"[\^+]?[A-Za-z]+", roman):
                raise ValueError(f"{path.name}, line {number}: write it as: छ = xa")
            word = _normal(nepali)
            if self.exact.get(word, roman) != roman:
                raise ValueError(f"{path.name}, line {number}: {nepali} has two spellings")
            self.exact[word] = roman
            # For other ways to write the same word: हरु and हरू, शहर and सहर.
            self._folded.setdefault(_fold(word), roman)

    def find(self, word: str) -> str | None:
        return self.exact.get(word) or self._folded.get(_fold(word))


@functools.lru_cache(maxsize=1)
def _words() -> Words:
    return Words()


def _roman(word: str, words: Words) -> str:
    """With the signs of the word list."""
    found = words.find(word)
    if found:
        return found
    for ending, roman in _ENDINGS.items():
        stem = word[: -len(ending)]
        if word.endswith(ending) and len(stem) > 1 and stem[-1] != _HALANT:
            stem = _roman(stem, words)
            # "mess ma", as with English words in English letters: "Zoom ma".
            space = " " if stem.startswith("+") and " " not in stem else ""
            return stem + space + roman
    if word.startswith("न") and len(word) > 3:
        rest = words.exact.get(word[1:], "+")
        if rest[0] not in "^+":
            return "na" + rest  # not: नदिन, नगरेको
    return _spell(word)


def spell_word(word: str, style: Style = CASUAL, words: Words | None = None) -> str:
    """One Nepali word, always in the same way."""
    roman = _roman(_normal(word), words or _words())
    if roman.startswith("^"):
        roman = _in_style(roman[1:], style)
        return roman[:1].upper() + roman[1:]
    if roman.startswith("+"):
        english, space, ending = roman[1:].partition(" ")
        return english + space + _in_style(ending, style)
    return _in_style(roman, style)


def _plain_signs(text: str) -> str:
    """Digits as 0-9, and । as a full stop."""
    text = re.sub(r"\s+(?=[।॥])", "", text.translate(_DIGITS))
    return re.sub("[।॥]+", ".", text)


def by_rules(text: str, style: Style = CASUAL) -> str:
    """The text with every Nepali word in Roman letters, and numbers in digits. Leaves
    everything else alone."""
    return _DEVANAGARI_WORD.sub(
        lambda match: spell_word(match.group(), style), to_digits(_plain_signs(text))
    )


def convert(text: str) -> str:
    """by_rules() for a dictation. Never raises: at worst, the text stays as it is."""
    started = time.perf_counter()
    try:
        result = by_rules(text)
    except Exception:
        log.exception("Could not write the Nepali in Roman letters")
        return text
    log.info("Romanized in %.0f ms", (time.perf_counter() - started) * 1000)
    log.info("  romanized: %s", result, extra=CONSOLE_ONLY)
    return result
