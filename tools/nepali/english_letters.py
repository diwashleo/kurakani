"""English words back in English letters: "त्यो फाइल इमेलमा पठाउ" as
"त्यो file email मा पठाउ". Nepali speech models write English words in
Devanagari, and Kurakani should write them in English letters.

Two ways are tested:
- list: a word list on this computer (word_lists/english-words-v1.txt). Offline and
  instant, but it only knows the words on the list. The list is frozen: its
  fingerprint is checked, so a test can't be passed by quietly adding words.
- groq: a Groq language model rewrites the text. Only the text is sent, never
  audio, and only with a key in KURAKANI_NEPALI_GROQ_KEY, never Kurakani's own.
"""

import hashlib
import os
import re
import time
import unicodedata
from pathlib import Path

WORDS_PATH = Path(__file__).resolve().parent / "word_lists" / "english-words-v1.txt"
# The fingerprint of each frozen list. A changed list needs a new version.
FROZEN = {
    "english-words-v1.txt": "1b8d582108592b7ea3406e54b0a7061fdaaa3ac608780dcf43e2dab926b73e31",
}
KEY_VARIABLE = "KURAKANI_NEPALI_GROQ_KEY"
GROQ_URL = "https://api.groq.com/openai/v1"
GROQ_MODEL = "openai/gpt-oss-20b"  # Kurakani's cleanup model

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
    if frozen and hashlib.sha256(path.read_bytes()).hexdigest() != frozen:
        raise ValueError(f"{path.name} was changed after it was frozen. Make a new version.")
    table: dict[str, str] = {}
    for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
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


# --- Groq ------------------------------------------------------------------------

PROMPT = """You get one dictated message in Nepali, written in Devanagari. Some words in it are English words, written in Devanagari by the speech recognizer, such as फाइल, इमेल, मिटिङ, पासवर्ड, अफिस.

Rewrite only those English words in English letters, with their normal English spelling (file, email, meeting, password, office). Write brand names as the brand does (Facebook, WiFi, eSewa, Khalti, TikTok). When a Nepali ending is joined to an English word, put a space before the ending: इमेलमा becomes "email मा", फाइलहरूलाई becomes "file हरूलाई".

Keep every Nepali word in Devanagari, including names of people and places in Nepal and English words that have become ordinary Nepali, such as कलम. Do not translate, correct, add or remove anything else. Keep the punctuation. Reply with the message only."""


class GroqLetters:
    """A Groq language model that puts English words back in English letters.
    Uses only the key in KURAKANI_NEPALI_GROQ_KEY: never Kurakani's saved key."""

    def __init__(self, key: str, model: str = GROQ_MODEL, session=None, wait=time.sleep):
        import requests

        self._key = key
        self.model = model
        self._session = session or requests.Session()
        self._wait = wait

    @classmethod
    def from_environment(cls) -> "GroqLetters | None":
        key = os.environ.get(KEY_VARIABLE, "").strip()
        return cls(key) if key else None

    def convert(self, text: str) -> tuple[str, float]:
        """(the rewritten text, seconds the answer took)."""
        if not text.strip():
            return text, 0.0
        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": text}],
        }
        if "gpt-oss" in self.model:
            body |= {"reasoning_effort": "low", "include_reasoning": False}
        for attempt in range(6):
            started = time.perf_counter()
            response = self._session.post(
                f"{GROQ_URL}/chat/completions", json=body, timeout=60,
                headers={"Authorization": f"Bearer {self._key}"},
            )
            seconds = time.perf_counter() - started
            if response.status_code == 429 and attempt < 5:  # the free limit: wait
                self._wait(min(float(response.headers.get("retry-after") or 10), 60))
                continue
            if response.status_code == 401:
                raise RuntimeError(f"Groq rejected the key in {KEY_VARIABLE}.")
            if response.status_code != 200:
                raise RuntimeError(f"Groq answered HTTP {response.status_code}: {response.text[:200]}")
            choice = response.json()["choices"][0]
            answer = re.sub(r"<think>.*?(</think>|\Z)", "", choice["message"].get("content") or "",
                            flags=re.DOTALL).strip()
            if choice.get("finish_reason") == "length" or not answer:
                raise RuntimeError("Groq's answer was cut off or empty.")
            return answer, seconds
        raise RuntimeError("Groq's free limit was still reached after several waits.")
