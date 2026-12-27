"""English words and names inside Nepali in Roman letters.

"kasto cha Weather Kathmanduko?" becomes "kasto cha weather Kathmandu ko?": inside a
sentence only names and brands have a capital letter, and what Nepali writes onto an
English word or a name becomes a word of its own.

Whether a word is ordinary is looked up in the lists in shared/word_lists. A word that is
not there may be a name, so it stays as the speech service wrote it.
"""

import functools
import re
from collections.abc import Iterable
from typing import NamedTuple

from .english_letters import read_all_words
from .shared import RULES, WORD_LISTS

ORDINARY_PATH = WORD_LISTS / "common-english-words-v1.txt"
ROMANIZED_PATH = WORD_LISTS / "romanized-words-v1.txt"
_TABLES = RULES["names"]
_PHRASES = _TABLES["phrases"]
# "Nabil Bank", "Patan Hospital": part of the name, but not after a person.
_AFTER_A_NAME = set(_TABLES["after_a_name"])
# "Doctor Sharma", "South Korea"
_BEFORE_A_NAME = set(_TABLES["before_a_name"])
_POSTPOSITIONS = _TABLES["postpositions"]
# These also end English words, such as "single" and "comma".
_ONLY_AFTER_NAMES = set(_TABLES["only_after_names"])
_PEOPLE = {name.casefold() for name in RULES["expected_words"]["names"]}

# "Weather", but not a part of WhatsApp, Main.py, @Someone or 'Quoted'.
_CAPITAL = re.compile(r"(?<![\w@./\\#&'’])[A-Z][a-z]+(?:['’][a-z]+)?(?![\w@/\\&]|\.\w)")
_JOINED = re.compile(
    rf"(?<![\w@./\\#&'’-])[A-Za-z]+(?:{'|'.join(_POSTPOSITIONS)})(?![\w@/\\&]|\.\w)"
)
_STARTS = re.compile(r"[.!?…\n]|[\"“‘]\Z")
_WORD_BEFORE = re.compile(r"([A-Za-z]+) \Z")
_WORD_BEHIND = re.compile(r" ([A-Z][A-Za-z]+)")


class _Known(NamedTuple):
    ordinary: set[str]
    listed: set[str]  # the English words that are looked up in Devanagari too
    names: set[str]
    phrases: list[str]


@functools.lru_cache(maxsize=1)
def _known() -> _Known:
    names = {name.casefold() for part in ("places", "brands", "names")
             for name in RULES["expected_words"][part] if " " not in name}
    ordinary: set[str] = set()
    listed: set[str] = set()
    phrases = list(_PHRASES)
    english = list(read_all_words().values())
    for line in ROMANIZED_PATH.read_text("utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            roman = line.partition("=")[2].strip()
            if roman.startswith("^"):
                names.add(roman[1:])
            elif roman.startswith("+"):
                english.append(roman[1:])
    for entry in english:
        if entry.islower():
            listed.update(entry.split())
        elif " " in entry:
            phrases.append(entry)
        else:
            names.add(entry.casefold())
    for line in ORDINARY_PATH.read_text("utf-8").splitlines():
        if not line.startswith("#"):
            ordinary.update(line.split())
    phrases += [brand for brand in RULES["expected_words"]["brands"] if " " in brand]
    return _Known((ordinary | listed) - names, listed - names, names, phrases)


def is_ordinary(word: str) -> bool:
    """Whether it is an English word that is not a name. Also "meetings", "planned"."""
    known = _known()
    word = word.replace("’", "'").lower()
    if word in known.names:
        return False
    if word in known.ordinary:
        return True
    if "'" in word:
        stem, _, ending = word.partition("'")
        return is_ordinary(stem[:-1] if ending == "t" else stem)  # doesn't: does
    return any(len(stem) > 2 and stem in known.ordinary for stem in _stems(word))


def _stems(word: str) -> list[str]:
    for ending, replacement in (("ies", "y"), ("ied", "y"), ("ily", "y")):
        if word.endswith(ending):
            return [word[:-3] + replacement]
    if word.endswith("s") and not word.endswith("ss"):
        # "boxes", but not James from "jam"
        return [word[:-1], word[:-2] if re.search("(?:s|x|z|ch|sh|o)es$", word) else ""]
    if word.endswith("ly"):
        return [word[:-2], word[:-1] + "e"]  # slowly, simply
    for ending in ("ing", "ed"):
        if word.endswith(ending):
            stem = word[: -len(ending)]
            return [stem, stem + "e", stem[:-1] if stem[-1:] == stem[-2:-1] else ""]
    return []


def separate_postpositions(text: str) -> str:
    """ "Kathmanduko" as "Kathmandu ko", if the word before it is known."""
    def split(match: re.Match) -> str:
        known = _known()
        whole = match.group()
        if whole.lower() in known.names or is_ordinary(whole):
            return whole
        ending = next(e for e in _POSTPOSITIONS if whole.endswith(e))
        stem = whole[: -len(ending)]
        if len(stem) > 2 and (
            stem[0].isupper() and stem.lower() in known.names
            or ending not in _ONLY_AFTER_NAMES and stem.lower() in known.listed
        ):
            return f"{stem} {ending}"
        return whole

    return _JOINED.sub(split, text)


def _pattern_of(phrases: Iterable[str]) -> re.Pattern:
    longest_first = sorted(set(phrases), key=lambda phrase: (-len(phrase), phrase))
    return re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, longest_first))})(?!\w)")


def small_letters_inside(text: str, own_words: Iterable[str] = ()) -> str:
    """The text with a small letter for each ordinary English word that does not start a
    sentence. own_words are those of the user's dictionary, which stay as they are."""
    own = [word.strip() for word in own_words if word.strip()]
    kept = [match.span() for match in _pattern_of(_known().phrases + own).finditer(text)]

    def write(match: re.Match) -> str:
        word, start, end = match.group(), match.start(), match.end()
        if any(a < end and start < b for a, b in kept) or not is_ordinary(word):
            return word
        last = start  # where the word before this one ends
        while last and not (text[last - 1].isalnum() or text[last - 1] == "_"):
            last -= 1
        if last == 0 or _STARTS.search(text[last:start]):
            return word
        before = _WORD_BEFORE.search(text[:start])
        if word in _AFTER_A_NAME and before and before[1][0].isupper() \
                and before[1].lower() not in _PEOPLE and not is_ordinary(before[1]):
            return word
        behind = _WORD_BEHIND.match(text, end)
        if word in _BEFORE_A_NAME and behind and not is_ordinary(behind[1]):
            return word
        return word[0].lower() + word[1:]

    return _CAPITAL.sub(write, text)
