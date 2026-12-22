"""Two ways to put English words back in English letters, for the comparison:

- list: Kurakani's own word list (kurakani/english_letters.py). Offline and instant,
  but it only knows the words on the list.
- groq: a Groq language model rewrites the text. Only the text is sent, never
  audio, and only with a key in KURAKANI_NEPALI_GROQ_KEY, never Kurakani's own.
"""

import os
import re
import time

from kurakani.english_letters import (  # noqa: F401
    FROZEN, WORDS_PATH, fold, read_words, to_english_letters,
)

KEY_VARIABLE = "KURAKANI_NEPALI_GROQ_KEY"
GROQ_URL = "https://api.groq.com/openai/v1"
GROQ_MODEL = "openai/gpt-oss-20b"  # Kurakani's cleanup model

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
