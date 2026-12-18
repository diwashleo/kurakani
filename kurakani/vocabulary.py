"""The hint that tells the speech model which unusual words to expect.

It comes from the built-in words in nepali_words.py and the "right" words of the
user's dictionary. Whisper sometimes writes out the hint when nobody spoke, so
is_echo() spots that.
"""

import re
from collections.abc import Callable, Iterable

from .nepali_words import BRANDS, NAMES, PLACES

MAX_TOKENS = 200
# Above this, Whisper itself thinks that nobody spoke.
NO_SPEECH = 0.5


def build_hint(
    user_words: Iterable[str], count_tokens: Callable[[str], int],
    limit: int = MAX_TOKENS,
) -> str:
    """The words as one line, as many as fit in the limit.

    The user's own words come first, then places, then brands, then names.
    """
    chosen: list[str] = []
    seen: set[str] = set()
    for word in [*user_words, *PLACES, *BRANDS, *NAMES]:
        word = " ".join(str(word).split())
        if not word or word.casefold() in seen:
            continue
        if count_tokens(", ".join([*chosen, word])) >= limit:
            continue  # a shorter one further down may still fit
        chosen.append(word)
        seen.add(word.casefold())
    return ", ".join(chosen)


def estimate_tokens(text: str) -> int:
    """Without the model's own tokenizer: rather too many than too few."""
    return len(text) // 2 + 1


def is_echo(text: str, hint: str, no_speech: float) -> bool:
    """Whether the text only repeats words of the hint that were not spoken.

    A list of three or more hint words, with nothing else, was copied from the
    hint. One or two are kept, unless Whisper doubts that anyone spoke.
    """
    words = _words(text)
    entries = sorted(
        {tuple(_words(entry)) for entry in hint.split(",")} - {()}, key=len, reverse=True
    )
    if not words or not entries:
        return False
    found = 0
    while words:
        entry = next((e for e in entries if tuple(words[:len(e)]) == e), None)
        if entry is None:
            return False  # a word that is not in the hint
        words = words[len(entry):]
        found += 1
    return found >= 3 or no_speech > NO_SPEECH


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold())
