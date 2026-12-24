"""Cuts off runaway repeats: now and then a speech model gets stuck and writes the same
thing hundreds of times, with or without spaces, such as हजुरPCRPCRPCRPCR...

People repeat words on purpose too ("no, no, no", बिस्तारै बिस्तारै), so only a number of
times that nobody says is cut, down to one. Digits and signs are left alone: 1000000.
"""

import re

# In a row. A phrase of three words or more needs fewer.
MANY, MANY_PHRASES = 16, 8
LONGEST_PHRASE = 20  # words
_INSIDE_A_WORD = re.compile(r"(\S{1,60}?)\1{%d,}" % (MANY - 1))
_WORD = re.compile(r"\S+")


def cut_runaway(text: str) -> str:
    """The text with only one of each runaway repeat."""
    return _cut_words(_WORD.sub(lambda word: _cut_inside(word.group()), text))


def _cut_inside(word: str) -> str:
    def cut(run: re.Match) -> str:
        return run.group(1) if _has_letter(run.group(1)) else run.group()

    run = _INSIDE_A_WORD.search(word)
    if run and _has_letter(run.group(1)) and run.group(1).startswith(word[run.end():]):
        # The last one is often incomplete, or has no comma after it.
        return word[:run.start()] + run.group(1).rstrip(",")
    return _INSIDE_A_WORD.sub(cut, word)


def _cut_words(text: str) -> str:
    words = list(_WORD.finditer(text))
    if len(words) < MANY:
        return text
    same = [word.group().casefold().strip(".,!?;:।\"'") for word in words]
    kept, position, first = [], 0, 0
    while first < len(words):
        found = _run_at(same, first)
        if found is None:
            first += 1
            continue
        length, end = found
        # The last one is kept: it has the right sign after it.
        kept.append(text[position:words[first].start()])
        kept.append(text[words[end - length].start():words[end - 1].end()])
        position = words[end - 1].end()
        rest = same[end:]
        if rest and len(rest) < length and rest == same[first:first + len(rest)]:
            position = len(text)  # stopped in the middle of the phrase
            break
        first = end
    return "".join(kept) + text[position:]


def _run_at(same: list[str], first: int) -> tuple[int, int] | None:
    """The number of words that are repeated from here on, and where that ends."""
    for length in range(1, LONGEST_PHRASE + 1):
        phrase, end = same[first:first + length], first + length
        while same[end:end + length] == phrase:
            end += length
        times = (end - first) // length
        if times >= (MANY_PHRASES if length >= 3 else MANY) and _has_letter("".join(phrase)):
            return length, end
    return None


def _has_letter(text: str) -> bool:
    # Also the vowel signs of Nepali, which are not letters to Python.
    return any(c.isalpha() or "\u0900" <= c <= "\u0963" for c in text)
