"""Cleans up dictated Nepali, also mixed with English, on this computer.

It takes out the sounds of thinking ("अ", "अँ", "um") and what the speaker corrected:
"भोलि sorry पर्सि आउँछु" becomes "पर्सि आउँछु". Nepali repeats words on purpose
(बिस्तारै बिस्तारै), says होइन and हैन for many other reasons, and says sorry to
apologize. So a correction is only made if it is clear what replaces what. Otherwise
every word stays.
"""

import re

from .english_letters import fold
from .nepali_numbers import NUMBERS

_END = r"(?=[\s,।.!?…]|$)"
_LATIN = r"u+h+m*|u+m+|h?mm+|erm+"
# "अँ" at the start of a sentence can mean yes, so there it stays. "अ" never does,
# unless it is all that was said.
_ALWAYS = rf"(?:अ+ऽ*|उ+म+्?म?|अ+म+्म|ह+म+्म+|{_LATIN}){_END}"
_FILLER = rf"(?:अँ+|अं+|{_ALWAYS}){_END}"
_DOTS = r"(?:,|…|\.{2,})?"
_FILLERS = re.compile(
    rf"(?<=[^\s।.!?…])(?P<comma>,?)(?:\s+{_FILLER}{_DOTS})+", re.IGNORECASE
)
_FILLER_FIRST = re.compile(
    rf"(^|[।.!?…]\s+)(?:{_ALWAYS}{_DOTS}\s*(?![\s।.!?…]|$))+", re.IGNORECASE
)
# "हिजो हामी अ हिजो हामी": started again after thinking.
_AGAIN = re.compile(
    rf"(?<!\S)(?P<said>[^\s,।.!?…]+(?:\s+[^\s,।.!?…]+){{0,3}}),?(?:\s+{_FILLER}{_DOTS})+\s+(?P=said){_END}",
    re.IGNORECASE,
)
# "तपाईं?आज"
_NO_SPACE = re.compile("(?<=[\u0900-\u097f][?!।])(?=[^\\W\\d_])|(?<=[A-Za-z][?!।])(?=[\u0904-\u0963])")

_NO = "(?:होइन|हैन)"
_MARKER = re.compile(
    rf"(?<!\S)(?:(?:sorry|सरी|सोरी)(?:,?\s+(?:sorry|सरी|सोरी))*(?:,?\s+ए)?(?:,?\s+{_NO}(?=,|\s+{_NO}))*"
    rf"|ए,?\s+{_NO}(?:,?\s+{_NO})*|{_NO},?\s+{_NO}|no\s+wait|i\s+mean),?(?=\s)",
    re.IGNORECASE,
)
# Said to the end, so "sorry" after it is probably an apology: "ढिला भयो sorry म...".
_FINISHED = re.compile(
    "(?:छ|छु|छौ|छौँ|छौं|छन्|छस्|्यो|यो|यौ|यौँ|यौं|ए|एँ|ेँ|ें|े|िन|ैन|ेन|एन|ेको|एको|ेका|एका|न्|नन्|हो|ला|उ|ऊ|नु|ोस्|स्)$"
)
_DAYS = {
    fold(word) for word in
    "अस्ति हिजो आज भोलि पर्सि बिहान दिउँसो साँझ बेलुका राति आइतबार सोमबार मंगलबार मङ्गलबार "
    "बुधबार बिहीबार शुक्रबार शनिबार".split()
}
_LONG_ENDINGS = ("हरूलाई", "लाई", "बाट", "सँग", "संग", "देखि", "सम्म")


def clean_nepali(text: str) -> str:
    text = _NO_SPACE.sub(" ", text)
    text = _AGAIN.sub(lambda match: match["said"], text)
    text = remove_fillers(text)
    parts = re.split(r"((?<=[।.!?…])\s+|\n+)", text)
    return "".join(
        part if i % 2 else _make_corrections(part) for i, part in enumerate(parts)
    )


def remove_fillers(text: str) -> str:
    """Without the sounds of thinking."""
    def joint(match: re.Match) -> str:
        rest = text[match.end():].lstrip()
        return match["comma"] if rest and rest[0] not in "।.!?…" else ""

    text = _FILLER_FIRST.sub(r"\1", text)
    return _FILLERS.sub(joint, text)


def _make_corrections(sentence: str) -> str:
    for _ in range(5):
        for match in _MARKER.finditer(sentence):
            before, after = sentence[: match.start()].split(), sentence[match.end():].split()
            corrected = _correct(before, after) if before and after else None
            if corrected is not None:
                sentence = " ".join(corrected)
                break
        else:
            break
    return sentence


def _key(word: str) -> str:
    word = word.strip(",।.!?…")
    return fold(word).casefold()


def _correct(before: list[str], after: list[str]) -> list[str] | None:
    """The words of both, without what was replaced. None if that is not clear."""
    old, new = [_key(word) for word in before], [_key(word) for word in after]
    if len(new) > 2 and new[1] in (fold("होइन"), fold("हैन")) and new[0] in old:
        # "अस्ति हामी sorry अस्ति होइन हिजो": not अस्ति but हिजो.
        at = _last(old, new[0])
        after, new = after[2:], new[2:]
        if new[0] in new[1:2]:
            after, new = after[1:], new[1:]
        tail = old[at + 1 :]
        if tail and not set(tail) & set(new[:4]):
            kept = before[at + 1 : -1] + [before[-1].rstrip(",")]
            return before[:at] + after[:1] + kept + after[1:]
        if at and old[at - 1] == new[0]:
            at -= 1
        return before[:at] + after

    # The same words again with something changed: "Sarah लाई sorry Sam लाई".
    for size in range(min(6, len(old), len(new)), 1, -1):
        a, b = old[-size:], new[:size]
        same = sum(x == y for x, y in zip(a, b))
        if a[-1] == b[-1] and a != b and same * 2 >= size:
            return before[:-size] + after
    if _same_kind(old[-1], new[0]):
        return before[:-1] + after
    # Started again from an earlier word: "हामी भोलि sorry हामी पर्सि जान्छौं".
    if new[0] in old[-5:] and (
        old[-1] == new[0] or not _FINISHED.search(before[-1].strip(",")) or old[-1] in new
    ):
        return before[: _last(old, new[0])] + after
    return None


def _last(words: list[str], word: str) -> int:
    return len(words) - 1 - words[::-1].index(word)


def _same_kind(a: str, b: str) -> bool:
    """Whether one word can only replace the other: two days, two numbers, or two
    words such as सीतालाई and गीतालाई."""
    if a == b:
        return False
    if a in _DAYS and b in _DAYS:
        return True
    if all(word.isdecimal() or word in NUMBERS and NUMBERS[word] not in (1, 6) for word in (a, b)):
        return True
    return any(
        a.endswith(fold(e)) and b.endswith(fold(e)) and len(a) > len(fold(e)) < len(b)
        for e in _LONG_ENDINGS
    )
