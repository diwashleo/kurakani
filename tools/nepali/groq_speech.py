"""--groq-speech: the FLEURS clips through Groq's cloud Whisper, to see whether cloud
speech is good enough for Nepali.

Sends only the FLEURS clips (public, CC-BY-4.0), never anyone's own recordings. Uses
only the key in KURAKANI_NEPALI_GROQ_KEY, never Kurakani's saved key: without it,
nothing is sent. Answers are kept in results/groq/, so a stopped run carries on and
--compare-nepali puts them in the report.
"""

import io
import json
import os
import time
import wave
from pathlib import Path

import numpy as np

from .english_letters import GROQ_URL, KEY_VARIABLE
from .fleurs import GROUP as FLEURS_GROUP, SPEAKER as FLEURS_SPEAKER
from .storage import RATE, Recording, list_recordings, read_wav

# Report name: (Groq model, language, or None to let Groq detect it). Auto first: the
# Nepali runs take their "detected" from it, as Kurakani would detect, then hear.
RUNS = {
    "Groq large-v3 auto": ("whisper-large-v3", None),
    "Groq large-v3 Nepali": ("whisper-large-v3", "ne"),
    "Groq turbo auto": ("whisper-large-v3-turbo", None),
    "Groq turbo Nepali": ("whisper-large-v3-turbo", "ne"),
}
# What --groq-speech sends. Groq's free plan allows 100 audio requests a day per
# model, and Kurakani's own dictation uses whisper-large-v3-turbo on the same account,
# so the test leaves turbo alone and sends only the run Kurakani would use.
DEFAULT_RUNS = ("Groq large-v3 auto",)
ABOUT = {
    None: "Groq cloud, detects the language itself; FLEURS clips only",
    "ne": "Groq cloud, told the language is Nepali; FLEURS clips only",
}
LONGEST_WAIT = 3600  # seconds; Groq's audio limit per hour can need many minutes


def results_folder(folder: Path) -> Path:
    return folder / "results" / "groq"


def cache_path(folder: Path, run: str) -> Path:
    return results_folder(folder) / (run.lower().replace(" ", "-") + ".json")


def language_code(name: str) -> str:
    """Groq answers "english" or "en"; anything else counts as Nepali here."""
    return "en" if (name or "").strip().lower() in ("en", "english") else "ne"


def wav_bytes(audio: np.ndarray) -> bytes:
    samples = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(samples.tobytes())
    return buffer.getvalue()


def fleurs_only(recordings: list[Recording]) -> list[Recording]:
    return [r for r in recordings if r.speaker == FLEURS_SPEAKER and r.group == FLEURS_GROUP]


class GroqSpeech:
    def __init__(self, key: str, session=None, wait=time.sleep):
        import requests

        self._key = key
        self._new_session = (lambda: session) if session else requests.Session
        self._session = self._new_session()
        self._wait = wait
        self._told = ""

    @classmethod
    def from_environment(cls) -> "GroqSpeech | None":
        key = os.environ.get(KEY_VARIABLE, "").strip()
        return cls(key) if key else None

    def hear(self, recording: Recording, model: str, language: str | None) -> dict:
        if recording.speaker != FLEURS_SPEAKER or recording.group != FLEURS_GROUP:
            raise ValueError("Only FLEURS clips are sent to Groq.")
        data = {"model": model, "response_format": "verbose_json", "temperature": "0"}
        if language:
            data["language"] = language
        audio = wav_bytes(read_wav(recording.wav))
        import requests

        dropped = 0
        for attempt in range(40):
            started = time.perf_counter()
            try:
                response = self._session.post(
                    f"{GROQ_URL}/audio/transcriptions", data=data, timeout=120,
                    files={"file": ("clip.wav", audio, "audio/wav")},
                    headers={"Authorization": f"Bearer {self._key}"},
                )
            except (requests.ConnectionError, requests.Timeout):
                # Groq closes idle connections during long waits: start a new one.
                dropped += 1
                if dropped > 5:
                    raise RuntimeError("The connection to Groq kept dropping.") from None
                print("  The connection dropped: trying again in 10 s", flush=True)
                self._session = self._new_session()
                self._wait(10)
                continue
            seconds = time.perf_counter() - started
            if response.status_code == 429 and attempt < 39:  # the free limit: wait
                wait = min(float(response.headers.get("retry-after") or 20), LONGEST_WAIT)
                reason = _limit_reason(response)
                if wait > 60 and reason != self._told:  # say once which limit it is
                    print(f"  Groq says: {reason}", flush=True)
                    if "per day" in reason:
                        print("  This is Groq's daily limit: about one clip is allowed every "
                              f"{wait / 60:.0f} minutes. Leave this window open, or close it "
                              "and run the same command tomorrow: nothing is lost.", flush=True)
                    self._told = reason
                print(f"  Groq's free limit: waiting {wait:.0f} s", flush=True)
                self._wait(wait)
                continue
            if response.status_code == 401:
                raise RuntimeError(f"Groq rejected the key in {KEY_VARIABLE}.")
            if response.status_code != 200:
                raise RuntimeError(f"Groq answered HTTP {response.status_code}: {response.text[:200]}")
            answer = response.json()
            said = answer.get("language", "")
            return {
                "text": (answer.get("text") or "").strip(),
                "seconds": round(seconds, 3),
                "top_language": said,
                "detected": language_code(said) if language is None else "",
            }
        raise RuntimeError("Groq's free limit was still reached after many waits.")


def _limit_reason(response) -> str:
    """Groq's own words about which limit was reached (they hold no key)."""
    try:
        return str(response.json()["error"]["message"])[:300]
    except Exception:
        return ""


def groq_speech(folder: Path, fresh: bool = False, client: GroqSpeech | None = None,
                runs: tuple[str, ...] = DEFAULT_RUNS) -> int:
    client = client or GroqSpeech.from_environment()
    if client is None:
        print(f"No key in {KEY_VARIABLE}, so nothing was sent. See the README.")
        return 1
    clips = fleurs_only(list_recordings(folder))
    if not clips:
        print("No FLEURS clips yet. Use --import-fleurs first.")
        return 1
    results_folder(folder).mkdir(parents=True, exist_ok=True)
    for run in runs:
        model, language = RUNS[run]
        path = cache_path(folder, run)
        cache = json.loads(path.read_text("utf-8")) if path.exists() and not fresh else {}
        cache.update({"model": model, "language": language, "about": ABOUT[language]})
        results = cache.setdefault("results", {})
        todo = [r for r in clips if r.key not in results]
        print(f"\n{run}: {len(todo)} of {len(clips)} clips to send")
        for number, recording in enumerate(todo, 1):
            try:
                results[recording.key] = client.hear(recording, model, language)
            except RuntimeError as exc:
                print(f"{exc}\nWhat was heard so far is saved; run this again to carry on.")
                return 1
            path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), "utf-8")
            print(f"  {number}/{len(todo)} {recording.id}: {results[recording.key]['seconds']:.1f} s",
                  flush=True)
    print("\nDone. Tell Claude, or run --compare-nepali for the report.")
    return 0


def saved_runs(folder: Path) -> dict[str, dict]:
    """Report name -> {"about", "results"}, with each Nepali run's "detected" taken from
    the auto run of the same model."""
    runs = {}
    for run in RUNS:
        path = cache_path(folder, run)
        if path.exists():
            runs[run] = json.loads(path.read_text("utf-8"))
    for run, (model, language) in RUNS.items():
        if run not in runs or language is None:
            continue
        auto = next((runs[r]["results"] for r, (m, l) in RUNS.items()
                     if m == model and l is None and r in runs), {})
        for key, result in runs[run]["results"].items():
            result["detected"] = auto.get(key, {}).get("detected") or "ne"
    return runs
