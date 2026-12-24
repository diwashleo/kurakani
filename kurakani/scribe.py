"""Speech to text with ElevenLabs Scribe, used when an ElevenLabs key is saved.

Scribe understands Nepali and English, also mixed in one sentence, so it gets every
dictation. It is told to expect Nepali with English as a second language: in tests,
English sentences came out right as well, and nothing has to detect the language.

The audio goes to ElevenLabs from memory. It is never written to disk.
"""

import functools
import logging
import threading
import time

import numpy as np
import requests

from .cleanup import (
    CANNOT_CONNECT, KEY_REJECTED, KEYRING_SERVICE, LIMIT_REACHED, WORKING,
    ProviderError, Skipped, _retry_after, _test, _within, looks_like_key,
)
from .english_letters import has_devanagari, read_all_words, separate_endings, to_english_letters
from .letters import foreign_letters, is_one_word_of_a_neighbour, to_nepali_letters
from .repeats import cut_runaway
from .transcribe import Heard

log = logging.getLogger(__name__)

URL = "https://api.elevenlabs.io/v1/speech-to-text"
MODEL = "scribe_v3"
KEYRING_USER = "elevenlabs-api-key"
AUDIO_NOTE = "Your audio is sent to ElevenLabs."
SAMPLE_RATE = 16_000
SECONDS = 10  # plus a quarter of the length of the audio, for the upload
# After the free limit or a rejected key, the next attempt. Until then no audio is
# uploaded in vain, and no dictation has to wait for the refusal.
BLOCKED_SECONDS = 3600
_FORM = [
    ("model_id", MODEL),
    ("file_format", "pcm_s16le_16"),
    ("language_code", "ne"),
    ("secondary_language_codes", "en"),
    ("tag_audio_events", "false"),
    ("numbers_format", "digits"),
]
# For a second try, after an answer in the letters of another language or one that got
# stuck on a word.
_FORM_NEPALI = [field for field in _FORM if field[0] != "secondary_language_codes"]


def to_pcm(audio: np.ndarray) -> bytes:
    """16 kHz mono 16-bit samples, from float32 audio between -1 and 1."""
    return (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()


class Scribe:
    """Raises Skipped without a key or while blocked, ProviderError on failure."""

    def __init__(self, key: str | None = None):
        """Without a key, the saved one is used."""
        self._session = requests.Session()  # reuses the connection: faster
        self._key_lock = threading.Lock()
        self._key = key
        self._key_loaded = key is not None
        self._blocked_until = 0.0

    def has_key(self) -> bool:
        try:
            return self._load_key() is not None
        except ProviderError:
            return False

    def hear(self, audio: np.ndarray) -> Heard:
        key = self._load_key()
        if key is None:
            raise Skipped("no ElevenLabs key saved")
        wait = self._blocked_until - time.monotonic()
        if wait > 0:
            raise Skipped(f"ElevenLabs refused, trying again in {wait:.0f} s")
        text = self._ask(key, audio, _FORM)
        stuck = cut_runaway(text) != text
        if stuck or (foreign_letters(text) and not is_one_word_of_a_neighbour(text)):
            log.info(
                "ElevenLabs %s: asking again for Nepali",
                "got stuck on a word" if stuck else "answered in another language",
            )
            try:
                again = self._ask(key, audio, _FORM_NEPALI)
            except ProviderError as exc:
                log.warning("The second try failed: %s", exc)
            else:
                if again and _wrong_letters(again) < _wrong_letters(text):
                    text = again
        text = in_english_letters(to_nepali_letters(cut_runaway(text)))
        return Heard(text, 0.0 if text else 1.0)

    def _ask(self, key: str, audio: np.ndarray, form: list[tuple[str, str]]) -> str:
        response = self._send(
            key, to_pcm(audio), SECONDS + len(audio) / SAMPLE_RATE / 4, form
        )
        try:
            text = response.json()["text"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError(
                f"unexpected answer from ElevenLabs: {type(exc).__name__}"
            ) from None
        if not isinstance(text, str):
            raise ProviderError("the answer contained no text")
        return text.strip()

    def _load_key(self) -> str | None:
        with self._key_lock:
            if not self._key_loaded:
                try:
                    key = load_key()
                except Exception as exc:
                    raise ProviderError(f"cannot read the keychain: {exc}") from None
                if key is not None and not is_key(key):
                    # Would otherwise be quoted in an error from the HTTP library.
                    raise ProviderError(
                        "the saved key is damaged. Save it again in the settings",
                        result=KEY_REJECTED,
                    )
                self._key, self._key_loaded = key, True
            return self._key

    def _send(
        self, key: str, body: bytes, seconds: float, form: list[tuple[str, str]]
    ) -> requests.Response:
        def post() -> requests.Response:
            return self._session.post(
                URL, data=form, headers={"xi-api-key": key},
                files={"file": ("dictation.pcm", body, "application/octet-stream")},
                timeout=seconds + 1,  # _within() stops waiting earlier
                allow_redirects=False,
            )

        def post_again_if_dropped() -> requests.Response:
            try:
                return post()
            except requests.Timeout:
                raise
            except requests.ConnectionError:
                # Often only the kept connection, closed since the last dictation.
                return post()

        try:
            response = _within(seconds, post_again_if_dropped)
            self._check(response)
            return response
        except ProviderError:
            raise
        except Exception as exc:
            message = str(exc).replace(key, "[API key]")
            raise ProviderError(
                f"{type(exc).__name__}: {message}", result=CANNOT_CONNECT
            ) from None

    def _check(self, response: requests.Response) -> None:
        code = response.status_code
        if code == 200:
            return
        status = _status_of(response)
        if status == "quota_exceeded" or code == 402:  # also comes as a 401
            self._block(BLOCKED_SECONDS)
            raise ProviderError("the free limit was reached", result=LIMIT_REACHED)
        if status == "missing_permissions":
            self._block(BLOCKED_SECONDS)
            raise ProviderError(
                "the key has no access to Speech to Text", result=KEY_REJECTED
            )
        if code == 401 or "api_key" in status:
            self._block(BLOCKED_SECONDS)
            raise ProviderError("the key was rejected", result=KEY_REJECTED)
        if code == 429:
            self._block(_retry_after(response.headers.get("Retry-After")))
            raise ProviderError("too many requests", result=LIMIT_REACHED)
        raise ProviderError(f"HTTP {code}{f' ({status})' if status else ''}")

    def _block(self, seconds: float) -> None:
        self._blocked_until = time.monotonic() + seconds


def _wrong_letters(text: str) -> int:
    kept = cut_runaway(text)
    return len(text) - len(kept) + foreign_letters(kept)


def _status_of(response: requests.Response) -> str:
    """The short name ElevenLabs gives an error, such as "quota_exceeded", or "".

    Its longer message is left out: it could end up in the log.
    """
    try:
        detail = response.json()["detail"]
        names = [detail.get("status"), detail.get("code")]
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""
    names = [n for n in names if isinstance(n, str) and n.isidentifier() and len(n) < 60]
    return names[0] if names else ""


@functools.lru_cache(maxsize=1)
def _word_list() -> dict[str, str]:
    return read_all_words()


def in_english_letters(text: str) -> str:
    """Never raises: at worst, the text comes back unchanged."""
    if not has_devanagari(text):
        return text
    try:
        return separate_endings(to_english_letters(text, _word_list()))
    except Exception as exc:
        # Without the details, which might quote the text.
        log.error("The list of English words failed: %s", type(exc).__name__)
        return text


def failure_message(error: ProviderError) -> str:
    reason = "cannot connect" if error.result == CANNOT_CONNECT else error
    return (
        f"ElevenLabs does not work right now: {reason}. Until it does, Kurakani "
        "understands English only."
    )


def test_key(key: str | None) -> str:
    """Whether the key works, in plain words. Sends one second of silence."""
    if key is not None and not is_key(key):
        return KEY_REJECTED
    result = _test(lambda: Scribe(key).hear(np.zeros(SAMPLE_RATE, np.float32)))
    return result if result != WORKING else f"Nepali and English: {WORKING}"


# --- The ElevenLabs API key, kept in the OS keychain ------------------------------


def is_key(key: str) -> bool:
    """ElevenLabs also shows an ID for each key, which is easily mistaken for it."""
    return key.startswith("sk_") and looks_like_key(key)


def has_key() -> bool:
    try:
        return load_key() is not None
    except Exception as exc:
        log.warning("Cannot read the keychain: %s", exc)
        return False


def load_key() -> str | None:
    import keyring

    key = keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
    return key.strip() if key else None


def save_key(key: str) -> None:
    import keyring

    keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key)


def delete_key() -> None:
    import keyring

    if load_key() is not None:
        keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
