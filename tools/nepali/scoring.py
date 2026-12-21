"""Scores for the Nepali test tool: word and character errors, English words and
language detection. Only the standard library, so that the tests run anywhere.
"""

import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from typing import NamedTuple

# --- Normalizing ---------------------------------------------------------------

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_INVISIBLE = dict.fromkeys(map(ord, "\u200c\u200d\ufeff"))  # joiners in Devanagari
_CHANDRABINDU, _ANUSVARA = "\u0901", "\u0902"  # both are used for the same sound
_JOINING = set("'’‘-‐‑")  # removed without a space: Sita's, Wi-Fi
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3})")


def normalize(text: str) -> str:
    """Text as it is compared: no punctuation, lower case, the same digits.

    Devanagari digits become 0-9, chandrabindu becomes anusvara, and the
    invisible joiners are dropped, because people write these either way.
    """
    text = unicodedata.normalize("NFC", text).translate(_INVISIBLE).translate(_DIGITS)
    text = _THOUSANDS.sub("", text.replace(_CHANDRABINDU, _ANUSVARA).lower())
    kept = []
    for char in text:
        if char in _JOINING:
            continue
        kind = unicodedata.category(char)[0]
        kept.append(" " if kind in "PSZC" or char.isspace() else char)
    return " ".join("".join(kept).split())


def words(text: str) -> list[str]:
    return normalize(text).split()


def script(word: str) -> str:
    """ "devanagari", "latin" or "other" (such as digits)."""
    if any("\u0900" <= char <= "\u097f" for char in word):
        return "devanagari"
    if any("a" <= char <= "z" for char in word.lower()):
        return "latin"
    return "other"


# --- Errors --------------------------------------------------------------------

class Errors(NamedTuple):
    errors: int
    total: int  # words or characters in the reference

    @property
    def rate(self) -> float:
        return self.errors / self.total if self.total else 0.0


def align(ref: list, hyp: list) -> list[tuple[str, int | None, int | None]]:
    """The cheapest edit from ref to hyp, as (kind, ref index, hyp index) steps.

    kind is "ok", "sub" (substituted), "del" (missing in hyp) or "ins" (extra in hyp).
    """
    rows, cols = len(ref), len(hyp)
    cost = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(rows + 1):
        cost[i][0] = i
    for j in range(cols + 1):
        cost[0][j] = j
    for i in range(1, rows + 1):
        for j in range(1, cols + 1):
            cost[i][j] = min(
                cost[i - 1][j] + 1,
                cost[i][j - 1] + 1,
                cost[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]),
            )
    steps = []
    i, j = rows, cols
    while i or j:
        if i and j and cost[i][j] == cost[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            steps.append(("ok" if ref[i - 1] == hyp[j - 1] else "sub", i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i and cost[i][j] == cost[i - 1][j] + 1:
            steps.append(("del", i - 1, None))
            i -= 1
        else:
            steps.append(("ins", None, j - 1))
            j -= 1
    return steps[::-1]


def _distance(ref: list, hyp: list) -> int:
    return sum(kind != "ok" for kind, _, _ in align(ref, hyp))


def word_errors(reference: str, heard: str) -> Errors:
    ref = words(reference)
    return Errors(_distance(ref, words(heard)), len(ref))


def char_errors(reference: str, heard: str) -> Errors:
    ref = normalize(reference)
    return Errors(_distance(list(ref), list(normalize(heard))), len(ref))


# --- English words -------------------------------------------------------------

ENGLISH, DEVANAGARI, WRONG = "english", "devanagari", "wrong"

# Devanagari letters by their sound, roughly in English letters. Aspiration is
# left out, as English spelling has none: ख is k, like the k in "Khalti".
# Letters with a dot below (nukta) are split first, and the dot is ignored.
_SOUNDS = {
    **dict.fromkeys("कख", "k"), **dict.fromkeys("गघ", "g"), "ङ": "n",
    **dict.fromkeys("चछ", "c"), **dict.fromkeys("जझ", "j"), "ञ": "n",
    **dict.fromkeys("टठतथ", "t"), **dict.fromkeys("डढदध", "d"),
    **dict.fromkeys("णन", "n"),
    **dict.fromkeys("पफ", "p"), **dict.fromkeys("बभव", "b"), "म": "m",
    "य": "y", "र": "r", "ल": "l", **dict.fromkeys("शषस", "s"),
    "ह": "h",
    **dict.fromkeys("अआा", "a"), **dict.fromkeys("इईिी", "i"),
    **dict.fromkeys("उऊुू", "u"), **dict.fromkeys("ऋृ", "r"),
    **dict.fromkeys("एऐेैऍॅ", "e"), **dict.fromkeys("ओऔोौऑॉ", "o"),
    **dict.fromkeys("ंँ", "n"), "ः": "h",
}


def _sounds_of_latin(word: str) -> str:
    word = word.lower()
    word = re.sub(r"ache$", "ek", word)  # headache
    for spelling, sound in (
        ("ph", "p"), ("ch", "C"), ("sh", "s"), ("ck", "k"), ("gn", "n"), ("ng", "n"),
    ):
        word = word.replace(spelling, sound)
    word = re.sub(r"([kgjtdpb])h", r"\1", word)  # Khalti, Thamel, Bhairahawa
    word = re.sub(r"c(?=[eiy])", "s", word)  # face, city
    word = re.sub(r"g(?=[eiy])", "j", word)  # message, large
    for spelling, sound in (
        ("c", "k"), ("C", "c"), ("q", "k"), ("x", "ks"), ("z", "j"),
        ("f", "p"), ("v", "b"), ("w", "b"),
    ):
        word = word.replace(spelling, sound)
    return word


def _skeleton(word: str) -> str:
    """The consonants of a word, by sound. Kept similar across the two scripts."""
    sounds = (
        "".join(_SOUNDS.get(char, "") for char in unicodedata.normalize("NFD", word))
        if script(word) == "devanagari"
        else _sounds_of_latin(word)
    )
    # y is left out, like a vowel: "ब्याङ्क" for bank. s, z and j are one sound,
    # as English often says s as z: "प्लिज" for please, "क्लोज" for closed.
    consonants = re.sub(r"[^a-z]|[aeiouy]", "", sounds).replace("z", "s").replace("j", "s")
    return re.sub(r"(.)\1+", r"\1", consonants)


def likeness(english: str, other: str) -> float:
    """How much a word, in either script, sounds like this English word: 0 to 1."""
    a, b = _skeleton(english), _skeleton(other)
    if not a or not b:
        return float(english == other)
    if max(len(a), len(b)) <= 2 and min(len(a), len(b)) == 1:
        return float(a[0] == b[0])
    if script(other) == "devanagari" and len(a) >= 2 and 0 < len(b) - len(a) <= 3:
        # A short Nepali ending written onto the word: "इमेलमा", "क्लाइन्टसंग".
        return max(
            SequenceMatcher(None, a, b[:end]).ratio() for end in range(len(a) - 1, len(b) + 1)
        )
    return SequenceMatcher(None, a, b).ratio()


def sounds_alike(english: str, other: str) -> bool:
    return likeness(english, other) >= 0.75


def english_result(english: str, candidates: list[str]) -> str:
    """How an English word came out: in English letters, in Devanagari, or wrong."""
    found = WRONG
    for candidate in candidates:
        if not candidate:
            continue
        kind = script(candidate)
        if kind == "latin" and (candidate == english or sounds_alike(english, candidate)):
            return ENGLISH
        if kind == "devanagari" and sounds_alike(english, candidate):
            found = DEVANAGARI
    return found


class EnglishWord(NamedTuple):
    word: str
    result: str
    heard: str  # what it was written as, or ""
    index: int = 0  # its place among the words of the reference
    heard_at: tuple = ()  # the places of the heard words it was written as
    joined: tuple = ()  # reference words written in the same heard word, such as को in "वाइफाइको"


def english_words(reference: str, heard: str) -> list[EnglishWord]:
    """Each word in English letters in the reference, and how it came out."""
    ref, hyp = words(reference), words(heard)
    steps = align(ref, hyp)
    paired = {i: j for kind, i, j in steps if kind in ("ok", "sub")}
    # A Nepali word of the sentence, heard right, is never an English word,
    # even where the alignment puts it next to one.
    nepali = {word for word in ref if script(word) != "latin"}
    found = []
    for position, (_, i, j) in enumerate(steps):
        if i is None or script(ref[i]) != "latin":
            continue
        after = _extra_words(steps[position + 1:])
        before = _extra_words(steps[:position][::-1])[::-1]
        places: list[tuple[tuple, tuple]] = []  # (heard places, joined reference words)
        if j is not None:
            places += [((j,), ()), ((j, *after), ()), ((*before, j), ())]
            # Where words were left out or added, it can sit one place over.
            places += [((k,), ()) for k in (j - 1, j + 1) if 0 <= k < len(hyp)]
            if i + 1 in paired:
                # Split, with the Nepali word after it: "Facebook मा" as "फेस बुकमा".
                places.append(((j, paired[i + 1]), _joined(ref, hyp, i + 1, paired[i + 1])))
        else:
            # Often joined to the Nepali word next to it: "WiFi को" as "वाइफाइको".
            places += [
                ((paired[n],), _joined(ref, hyp, n, paired[n]))
                for n in (i + 1, i - 1) if n in paired
            ]
        places += [((k,), ()) for k in (*after[:1], *before[-1:])]
        candidates = [
            (at, joined) for at, joined in places
            if not (len(at) == 1 and hyp[at[0]] in nepali)
        ]
        texts = ["".join(hyp[k] for k in at) for at, _ in candidates]
        result = english_result(ref[i], texts)
        best, best_likeness = None, -1.0
        for (at, joined), text in zip(candidates, texts):
            if result != WRONG and english_result(ref[i], [text]) == result:
                if likeness(ref[i], text) > best_likeness:
                    best, best_likeness = (at, joined, text), likeness(ref[i], text)
        if best is None:
            aligned = hyp[j] if j is not None else ""
            found.append(EnglishWord(ref[i], WRONG, aligned, i))
        else:
            at, joined, text = best
            found.append(EnglishWord(ref[i], result, text, i, at, joined))
    return found


def _joined(ref: list[str], hyp: list[str], n: int, k: int) -> tuple:
    """The Nepali word ref[n], if the heard word hyp[k] carries it: "को" in "वाइफाइको"."""
    carries = hyp[k] != ref[n] and (hyp[k].endswith(ref[n]) or hyp[k].startswith(ref[n]))
    return (n,) if carries else ()


def _extra_words(steps) -> list[int]:
    """The places of the words that were added, at the start of these steps."""
    extra = []
    for kind, _, j in steps:
        if kind != "ins":
            break
        extra.append(j)
    return extra


def word_errors_devanagari_ok(reference: str, heard: str) -> Errors:
    """Word errors when an English word written in Devanagari counts as right:
    "फाइल" for "file". Each such word in the reference is changed into how it was
    heard, and the rest is scored as usual."""
    ref, hyp = words(reference), words(heard)
    replaced: dict[int, list[str]] = {}
    left_out: set[int] = set()
    for word in english_words(reference, heard):
        if word.result == DEVANAGARI:
            replaced[word.index] = [hyp[k] for k in word.heard_at]
            left_out.update(word.joined)
    changed = []
    for i, word in enumerate(ref):
        if i in replaced:
            changed += replaced[i]
        elif i not in left_out:
            changed.append(word)
    return Errors(_distance(changed, hyp), len(ref))


def count_english(reference: str, heard: str) -> Counter:
    return Counter(word.result for word in english_words(reference, heard))


# --- Language detection --------------------------------------------------------

# Whisper often takes Nepali for one of these. Kurakani only needs English or
# Nepali, so they count as Nepali.
CLOSE_TO_NEPALI = frozenset(
    {"ne", "hi", "mr", "sa", "bn", "pa", "gu", "ur", "as", "sd", "si", "bo"}
)


# Auto-detect: English only when Whisper is this sure of it. Chosen on the first 50
# sentences and the FLEURS clips, never the new set: the midpoint between the highest
# English score of a sentence spoken in Nepali (0.771) and of the second-lowest
# English sentence (0.984). Close languages (Hindi, Marathi...) all count as Nepali.
ENGLISH_AT = 0.88


def auto_language(english_probability: float) -> str:
    """ "en" or "ne" for one dictation, from Whisper's probability of English."""
    return "en" if english_probability >= ENGLISH_AT else "ne"


def choose_language(probabilities: dict[str, float]) -> str:
    """ "en" or "ne", from Whisper's probability of each language."""
    english = probabilities.get("en", 0.0)
    nepali = sum(p for language, p in probabilities.items() if language in CLOSE_TO_NEPALI)
    return "en" if english >= nepali else "ne"
