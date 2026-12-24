"""Spoken Nepali numbers as digits: "पैँतिस सय" as "3500".

Only for text in Roman letters (romanize.py). A single number below ten stays a word, as
people write it: "एक जना" is "ek jana". Anything unclear stays as it is, such as
"दुई तीन हजार" (two or three thousand). लाख and more stay words: "5 लाख".
"""

import re

from .english_letters import fold

_WORDS = """
1 एक|2 दुई|3 तीन|4 चार|5 पाँच|6 छ|7 सात|8 आठ|9 नौ|10 दश दस|11 एघार|12 बाह्र|13 तेह्र|14 चौध
15 पन्ध्र|16 सोह्र|17 सत्र|18 अठार|19 उन्नाइस|20 बीस|21 एक्काइस एक्काईस|22 बाइस बाईस
23 तेइस तेईस|24 चौबीस|25 पच्चीस पचीस|26 छब्बीस|27 सत्ताइस सत्ताईस|28 अट्ठाइस अठ्ठाइस अठ्ठाईस
29 उनन्तीस उनान्तीस|30 तीस|31 एकतीस एकत्तीस|32 बत्तीस|33 तेत्तीस तेतीस|34 चौँतीस चौतीस
35 पैँतीस पैतीस|36 छत्तीस|37 सैँतीस सैतीस|38 अठतीस अठ्तीस अड्तीस|39 उनन्चालीस उनान्चालीस
40 चालीस|41 एकचालीस|42 बयालीस|43 त्रिचालीस|44 चवालीस चौवालीस|45 पैँतालीस पैतालीस
46 छयालीस|47 सतचालीस सत्चालीस|48 अठचालीस अठ्चालीस अड्चालीस|49 उनन्चास उनान्चास|50 पचास
51 एकाउन्न|52 बाउन्न|53 त्रिपन्न|54 चउन्न चौवन्न|55 पचपन्न|56 छपन्न|57 सन्ताउन्न
58 अन्ठाउन्न|59 उनन्साठी उनान्साठी|60 साठी|61 एकसट्ठी एकसठ्ठी|62 बयसट्ठी बासट्ठी बयसठ्ठी
63 त्रिसट्ठी त्रिसठ्ठी|64 चौसट्ठी चौसठ्ठी|65 पैँसट्ठी पैसट्ठी पैँसठ्ठी|66 छयसट्ठी छयसठ्ठी
67 सतसट्ठी सतसठ्ठी|68 अठसट्ठी अठसठ्ठी|69 उनन्सत्तरी उनान्सत्तरी|70 सत्तरी|71 एकहत्तर
72 बहत्तर|73 त्रिहत्तर|74 चौहत्तर|75 पचहत्तर|76 छयहत्तर|77 सतहत्तर|78 अठहत्तर|79 उनासी
80 असी अस्सी|81 एकासी|82 बयासी|83 त्रियासी|84 चौरासी|85 पचासी|86 छयासी|87 सतासी|88 अठासी
89 उनान्नब्बे|90 नब्बे|91 एकानब्बे|92 बयानब्बे|93 त्रियानब्बे|94 चौरानब्बे|95 पन्चानब्बे
96 छयानब्बे|97 सन्तानब्बे|98 अन्ठानब्बे|99 उनान्सय
"""
NUMBERS = {
    fold(word): int(number)
    for number, *words in (entry.split() for entry in re.split(r"[|\n]", _WORDS.strip()))
    for word in words
}
_SCALES = {fold(w): s for w, s in {"सय": "S", "हजार": "H", "लाख": "L", "करोड": "K"}.items()}
_SIX, _SEVENTEEN = fold("छ"), fold("सत्र")  # also "is" and "session"
# "साढे तीन हजार" is 3500, not 3000: such numbers stay words.
_FRACTIONS = {fold(w) for w in ("साढे", "साढ़े", "सवा", "पौने", "डेढ", "अढाई", "आधा")}
# A number with one of these behind it: "पचासमा", "दसवटा".
_BEHIND = re.compile(
    "(हरू|हरु|लाई|बाट|देखि|सम्म|सँग|संग|भन्दा|तिर|मा|को|का|की|ले|नै|पछि|अघि|भित्र|वटा|ओटा|जना|पटक)+"
)
_PUNCTUATION = ".,?!:;\"'()“”‘’।"
_ORDER = re.compile("(?:NK)?(?:NL)?(?:NH)?(?:NS)?N?")


def _split(token: str) -> tuple[str, str, str]:
    """The word, what Nepali wrote onto it, and the punctuation."""
    word = token.rstrip(_PUNCTUATION)
    mark = token[len(word):]
    for match in _BEHIND.finditer(word):
        core = word[: match.start()]
        if match.end() == len(word) and (fold(core) in NUMBERS or fold(core) in _SCALES):
            return core, match.group(), mark
    return word, "", mark


def _value(run: list[str], kinds: str) -> str | None:
    """The run in digits, or None if it is not one clear number."""
    if not _ORDER.fullmatch(kinds):
        return None
    numbers = [
        int(word) if word.isdecimal() else NUMBERS.get(fold(word), 0) for word in run
    ]
    if kinds == "N":
        word = run[0]
        if word.isdecimal() or numbers[0] < 10 or fold(word) == _SEVENTEEN:
            return None
        return str(numbers[0])
    if any(number > 99 for number in numbers):
        return None
    big, small = [], 0
    for i in range(0, len(run), 2):
        kind = kinds[i + 1 : i + 2]
        if kind in ("K", "L"):
            big += [str(numbers[i]), run[i + 1]]
        else:
            small += numbers[i] * {"H": 1000, "S": 100, "": 1}[kind]
    return " ".join(big + ([str(small)] if small else []))


def to_digits(text: str) -> str:
    """The text with its numbers of ten and more in digits."""
    parts = re.split(r"(\s+)", text)  # words at 0, 2, 4...
    out: list[str] = []
    i = 0
    while i < len(parts):
        run, kinds, end, tail = [], "", i, ""
        while end < len(parts):
            word, behind, mark = _split(parts[end])
            key = fold(word)
            if key in _SCALES:
                kind = _SCALES[key]
            elif key == _SIX:
                # "पाँच सय छ" is "there are 500". Only "छ सय" is a number.
                following = _split(parts[end + 2])[0] if end + 2 < len(parts) else ""
                if behind or mark or fold(following) not in _SCALES:
                    break
                kind = "N"
            elif key in NUMBERS or re.fullmatch("[0-9]+", word):
                kind = "N"
            else:
                break
            run.append(word)
            kinds += kind
            end += 2
            tail = (" " + behind if behind else "") + mark
            if tail or "\n" in "".join(parts[end - 1 : end]):
                break
        before = _split(parts[i - 2])[0] if i >= 2 else ""
        digits = _value(run, kinds) if run and fold(before) not in _FRACTIONS else None
        if digits is not None:
            out.append(digits + tail)
        elif run:
            out.append("".join(parts[i : end - 1]))
        else:
            out.append(parts[i])
            end = i + 2
        out += parts[end - 1 : end]  # the space
        i = end
    return "".join(out)
