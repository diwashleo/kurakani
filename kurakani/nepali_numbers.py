"""Spoken Nepali numbers as digits: "पैँतिस सय" as "3500".

Only for text in Roman letters (romanize.py). A single number below ten stays a word, as
people write it: "एक जना" is "ek jana". Anything unclear stays as it is, such as
"दुई तीन हजार" (two or three thousand). लाख and more stay words: "5 लाख".
"""

import re

from .english_letters import fold
from .shared import RULES

_TABLES = RULES["numbers"]
NUMBERS = {
    fold(word): int(number) for number, words in _TABLES["words"].items() for word in words
}
_SCALES = {fold(word): scale for word, scale in _TABLES["scales"].items()}
_SIX, _SEVENTEEN = fold("छ"), fold("सत्र")  # also "is" and "session"
# "साढे तीन हजार" is 3500, not 3000: such numbers stay words.
_FRACTIONS = {fold(word) for word in _TABLES["fractions"]}
# A number with one of these behind it: "पचासमा", "दसवटा".
_BEHIND = re.compile(f"({'|'.join(_TABLES['behind'])})+")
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
