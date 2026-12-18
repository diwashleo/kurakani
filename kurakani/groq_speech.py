"""Speech to text with Groq, used when a Groq key is saved.

The audio goes to Groq as a WAV file built in memory. It is never written to disk.
"""

import io
import logging
import time
import wave

import numpy as np

from collections.abc import Callable

from .cleanup import SPEECH_MODELS, Groq, ProviderError, Skipped
from .transcribe import Heard

log = logging.getLogger(__name__)

SECONDS = 10
SAMPLE_RATE = 16_000


def to_wav(audio: np.ndarray) -> bytes:
    """16 kHz mono 16-bit WAV, from float32 audio between -1 and 1."""
    samples = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(SAMPLE_RATE)
        file.writeframes(samples.tobytes())
    return buffer.getvalue()


class GroqSpeech(Groq):
    """Raises Skipped without a key or after the free limit, ProviderError on failure."""

    name = "Groq"
    spares = SPEECH_MODELS
    setting = "groq_speech_model"

    def __init__(
        self, model: str, language: str, key: str | None = None,
        on_replaced: Callable[[str, str], None] | None = None,
    ):
        super().__init__(model, key, on_replaced)
        self._language = language

    def has_key(self) -> bool:
        try:
            return self._load_key() is not None
        except ProviderError:
            return False

    def hear(self, audio: np.ndarray, hint: str = "") -> Heard:
        if self._load_key() is None:
            raise Skipped("no Groq key saved")
        wait = self._blocked_until - time.monotonic()
        if wait > 0:
            raise Skipped(f"Groq's free limit was reached, trying again in {wait:.0f} s")
        wav = to_wav(audio)

        def send(model: str):
            form = {
                "model": model,
                "language": self._language,
                "response_format": "verbose_json",
                "temperature": "0",
            }
            if hint:
                form["prompt"] = hint
            return self._request(
                "POST", "/audio/transcriptions", form=form,
                files={"file": ("dictation.wav", wav, "audio/wav")},
                seconds=SECONDS,
            )

        response = self.with_spare(send)
        try:
            answer = response.json()
            text = answer["text"]
            segments = answer.get("segments") or []
            no_speech = max(
                (float(segment.get("no_speech_prob", 0)) for segment in segments),
                default=0.0,
            )
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ProviderError(f"unexpected answer from Groq: {exc}") from None
        if not isinstance(text, str):
            raise ProviderError("the answer contained no text")
        text = text.strip()
        return Heard(text, no_speech if text else 1.0)
