"""English words back in English letters: "त्यो फाइल इमेलमा पठाउ" as
"त्यो file email मा पठाउ". Nepali speech engines write many English words in
Devanagari, and Kurakani writes them in English letters.

It uses two word lists on this computer (in word_lists): offline and instant, but it
only knows the words on them. The lists are frozen: their fingerprints are checked.
The comparison in tools/nepali uses only the first one, so that its results stay
comparable.
"""

import hashlib
import re
import unicodedata
from pathlib import Path

WORDS_PATH = Path(__file__).resolve().parent / "word_lists" / "english-words-v1.txt"
MORE_WORDS_PATH = WORDS_PATH.with_name("english-words-v2.txt")
# The fingerprint of each frozen list. A changed list needs a new version.
FROZEN = {
    "english-words-v1.txt": "1b8d582108592b7ea3406e54b0a7061fdaaa3ac608780dcf43e2dab926b73e31",
    "english-words-v2.txt": "f5f3100e28b6a08623c97d625f29153f090b0ffda26644c072df2e6028465399",
}
_DEVANAGARI = re.compile("[\u0900-\u097f]")

# Endings that Nepali writes onto a word, longest first. Two can follow each other:
# "फाइलहरूलाई".
ENDINGS = sorted(
    {
        "हरू", "हरु", "लाई", "बाट", "देखि", "सम्म", "सँग", "संग", "सङ्ग", "सित", "भन्दा",
        "तिर", "मा", "को", "का", "की", "ले", "नै", "मै", "वाला", "वाली", "चाहिँ", "चाहिं",
    },
    key=len, reverse=True,
)
# A verb written onto the word: "रिस्टार्टगर्नु", "डाउनलोडभयो".
VERBS = ("गर", "भय", "भए", "हुन", "हुँद")
_PUNCTUATION = "।॥,.?!:;\"'()[]"

_SAME = str.maketrans({
    "ई": "इ", "ी": "ि", "ऊ": "उ", "ू": "ु", "ँ": "ं", "श": "स", "ष": "स", "व": "ब",
    "ऐ": "ए", "ै": "े", "औ": "ओ", "ौ": "ो", "ण": "न", "ॅ": "े", "ॉ": "ो", "ऑ": "ओ",
    "ऍ": "ए", "-": "",
})


def has_devanagari(text: str) -> bool:
    return _DEVANAGARI.search(text) is not None


def fold(word: str) -> str:
    """A word in Devanagari, with spelling differences that don't change its sound
    taken out: इमेल and ईमेल, मिटिङ and मिटिंग become the same."""
    word = unicodedata.normalize("NFD", word).replace("\u093c", "")  # nukta
    word = unicodedata.normalize("NFC", word.replace("\u200c", "").replace("\u200d", ""))
    word = re.sub("[ङञणनम]\u094d(?=[क-ह])", "ं", word)  # half nasal: ङ्क as ंक
    return word.translate(_SAME).rstrip("\u094d")


def read_words(path: Path = WORDS_PATH) -> dict[str, str]:
    """Folded Devanagari -> English, from lines like "email = इमेल, ईमेल"."""
    frozen = FROZEN.get(path.name)
    # Git on Windows may change the line endings, which does not matter.
    content = path.read_bytes().replace(b"\r\n", b"\n")
    if frozen and hashlib.sha256(content).hexdigest() != frozen:
        raise ValueError(f"{path.name} was changed after it was frozen. Make a new version.")
    table: dict[str, str] = {}
    for number, line in enumerate(content.decode("utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith(("#", "[")):
            continue
        english, _, spellings = line.partition("=")
        if not spellings.strip():
            raise ValueError(f"{path.name}, line {number}: write it as: english = देवनागरी")
        for spelling in spellings.split(","):
            key = " ".join(fold(part) for part in spelling.split())
            if key:
                table[key] = english.strip()
    return table


def read_all_words() -> dict[str, str]:
    return read_words(WORDS_PATH) | read_words(MORE_WORDS_PATH)


def _split(word: str, table: dict[str, str]) -> tuple[str, str] | None:
    """(English, the rest) if the word is a listed one with endings or a verb on it."""
    folded = fold(word)
    if folded in table:
        return table[folded], ""
    for cut in range(len(word) - 1, 1, -1):
        core, rest = word[:cut], word[cut:]
        if fold(core) in table and _is_ending(rest):
            return table[fold(core)], rest
    return None


def _is_ending(rest: str) -> bool:
    if rest.startswith(VERBS):
        return True
    for _ in range(3):
        ending = next((e for e in ENDINGS if rest.startswith(e)), None)
        if ending is None:
            return False
        rest = rest[len(ending):]
        if not rest:
            return True
    return False


def to_english_letters(text: str, table: dict[str, str] | None = None) -> str:
    """The text with each listed English word in English letters, and its Nepali
    ending as a word of its own: "इमेलमा" as "email मा"."""
    table = read_words() if table is None else table
    tokens = text.split()
    out = []
    i = 0
    while i < len(tokens):
        lead, word, tail = _strip(tokens[i])
        # Two words for one English word: "फेस बुक", "थ्याङ्क यु".
        if i + 1 < len(tokens) and not tail:
            lead2, word2, tail2 = _strip(tokens[i + 1])
            if not lead2:
                pair = _split_pair(word, word2, table)
                if pair:
                    out.append(lead + " ".join(filter(None, pair)) + tail2)
                    i += 2
                    continue
        found = _split(word, table) if word else None
        if found:
            english, rest = found
            out.append(lead + english + (" " + rest if rest else "") + tail)
        else:
            out.append(tokens[i])
        i += 1
    return " ".join(out)


# English letters with Devanagari right behind them. "।" is not part of a word.
_JOINED = re.compile("(?<=[A-Za-z])[\u0900-\u0963\u200c\u200d]+")


def separate_endings(text: str) -> str:
    """ "brandको" as "brand को", like the endings of the words on the lists."""
    return _JOINED.sub(
        lambda match: (" " if _is_ending(match.group()) else "") + match.group(), text
    )


def _split_pair(first: str, second: str, table: dict[str, str]):
    for cut in range(len(second), 1, -1):
        core, rest = second[:cut], second[cut:]
        key = fold(first) + " " + fold(core)
        if key in table and (not rest or _is_ending(rest)):
            return table[key], rest
    return None


def _strip(token: str) -> tuple[str, str, str]:
    """(punctuation before, the word, punctuation after)."""
    start, end = 0, len(token)
    while start < end and token[start] in _PUNCTUATION:
        start += 1
    while end > start and token[end - 1] in _PUNCTUATION:
        end -= 1
    return token[:start], token[start:end], token[end:]
