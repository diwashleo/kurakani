"""--scribe: every recording through ElevenLabs Scribe (scribe_v3), the cloud speech
engine, in two settings, to see whether it can be Kurakani's Nepali engine.

The key is read only from the OS keychain (service "elevenlabs"), never from files,
the environment or the chat: save it with --save-elevenlabs-key, which hides the
typing. Without a key nothing is sent. Audio goes as 16 kHz mono 16-bit PCM, as
Kurakani records it. Answers are kept in results/scribe/, so a stopped run carries
on and --compare-nepali puts them in the report.
"""

import json
import os
import time
from pathlib import Path

import numpy as np

from .storage import Recording, list_recordings, read_wav

URL = "https://api.elevenlabs.io/v1/speech-to-text"
MODEL = "scribe_v3"
KEYRING_SERVICE = "elevenlabs"
KEYRING_USER = "api-key"

# Report name: (language_code, secondary_language_codes); None lets Scribe detect.
RUNS = {
    "Scribe auto": (None, ()),
    "Scribe ne+en": ("ne", ("en",)),
}
ABOUT = {
    "Scribe auto": "ElevenLabs scribe_v3, detects the language itself",
    "Scribe ne+en": "ElevenLabs scribe_v3, told Nepali with English as a second language",
}
LONGEST_WAIT = 300


def load_key() -> str | None:
    import keyring

    key = keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
    return key.strip() if key else None


def save_key() -> int:
    """Asks for the key with hidden typing and keeps it in the OS keychain."""
    import getpass

    import keyring

    key = getpass.getpass("ElevenLabs API key (the typing is hidden): ").strip()
    if not key:
        print("Nothing typed, so nothing was saved.")
        return 1
    if not key.startswith("sk_"):
        print("That is not an API key: ElevenLabs keys start with sk_. The key's ID or name "
              "will not work. Copy the key shown when it is created, then try again.")
        return 1
    keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key)
    print("Saved in the Windows Credential Manager as \"elevenlabs\". Tell Claude: key saved.")
    return 0


def language_code(code: str) -> str:
    """Scribe answers "en", "eng", "ne" or "nep"; anything but English counts as Nepali."""
    return "en" if (code or "").strip().lower() in ("en", "eng", "english") else "ne"


def pcm_bytes(audio: np.ndarray) -> bytes:
    return (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()


def _stamp(recording: Recording) -> str:
    status = recording.wav.stat()
    return f"{status.st_size}-{status.st_mtime_ns}"


class Scribe:
    def __init__(self, key: str, session=None, wait=time.sleep):
        import requests

        self._key = key
        self._new_session = (lambda: session) if session else requests.Session
        self._session = self._new_session()
        self._wait = wait

    @classmethod
    def from_keychain(cls) -> "Scribe | None":
        key = load_key()
        return cls(key) if key else None

    def hear(self, audio: np.ndarray, language: str | None, secondary: tuple[str, ...]) -> dict:
        import requests

        data = [("model_id", MODEL), ("file_format", "pcm_s16le_16"),
                ("tag_audio_events", "false"), ("numbers_format", "digits")]
        if language:
            data.append(("language_code", language))
        data += [("secondary_language_codes", code) for code in secondary]
        body = pcm_bytes(audio)
        dropped = 0
        for attempt in range(20):
            started = time.perf_counter()
            try:
                response = self._session.post(
                    URL, data=data, timeout=120,
                    files={"file": ("audio.pcm", body, "application/octet-stream")},
                    headers={"xi-api-key": self._key},
                )
            except (requests.ConnectionError, requests.Timeout):
                dropped += 1
                if dropped > 5:
                    raise RuntimeError("The connection to ElevenLabs kept dropping.") from None
                print("  The connection dropped: trying again in 10 s", flush=True)
                self._session = self._new_session()
                self._wait(10)
                continue
            seconds = time.perf_counter() - started
            if response.status_code == 429 and attempt < 19:
                wait = min(float(response.headers.get("retry-after") or 15), LONGEST_WAIT)
                print(f"  ElevenLabs asks to wait {wait:.0f} s: {response.text[:200]}", flush=True)
                self._wait(wait)
                continue
            if response.status_code == 401:
                raise RuntimeError("ElevenLabs rejected the key. Save it again with --save-elevenlabs-key.")
            if response.status_code == 400 and "invalid_api_key" in response.text:
                raise RuntimeError("ElevenLabs says the saved key is not a valid API key "
                                   "(keys start with sk_). Save it again with --save-elevenlabs-key.")
            if response.status_code != 200:
                raise RuntimeError(f"ElevenLabs answered HTTP {response.status_code}: {response.text[:300]}")
            answer = response.json()
            said = answer.get("language_code", "")
            return {
                "text": (answer.get("text") or "").strip(),
                "seconds": round(seconds, 3),
                "top_language": said,
                "english": round(float(answer.get("language_probability") or 0.0), 3)
                if language_code(said) == "en" else 0.0,
                "detected": language_code(said),
            }
        raise RuntimeError("ElevenLabs kept asking to wait.")


def results_folder(folder: Path) -> Path:
    return folder / "results" / "scribe"


def cache_path(folder: Path, run: str) -> Path:
    return results_folder(folder) / (run.lower().replace(" ", "-").replace("+", "-") + ".json")


def scribe(folder: Path, fresh: bool = False, client: Scribe | None = None,
           runs: tuple[str, ...] = tuple(RUNS)) -> int:
    client = client or Scribe.from_keychain()
    if client is None:
        print("No ElevenLabs key in the keychain, so nothing was sent. "
              "Use --save-elevenlabs-key first.")
        return 1
    recordings = list_recordings(folder)
    if not recordings:
        print("No recordings yet.")
        return 1
    results_folder(folder).mkdir(parents=True, exist_ok=True)
    for run in runs:
        language, secondary = RUNS[run]
        path = cache_path(folder, run)
        cache = json.loads(path.read_text("utf-8")) if path.exists() and not fresh else {}
        cache.update({"model": MODEL, "about": ABOUT[run]})
        results = cache.setdefault("results", {})
        todo = [r for r in recordings if results.get(r.key, {}).get("stamp") != _stamp(r)]
        audio_minutes = sum(r.seconds for r in todo) / 60
        print(f"\n{run}: {len(todo)} of {len(recordings)} recordings to send "
              f"({audio_minutes:.1f} minutes of audio)")
        for number, recording in enumerate(todo, 1):
            try:
                heard = client.hear(read_wav(recording.wav), language, secondary)
            except RuntimeError as exc:
                print(f"{exc}\nWhat was heard so far is saved; run this again to carry on.")
                return 1
            results[recording.key] = {**heard, "stamp": _stamp(recording),
                                      "audio_seconds": round(recording.seconds, 2)}
            temporary = path.with_name(path.name + ".tmp")
            temporary.write_text(json.dumps(cache, ensure_ascii=False, indent=1), "utf-8")
            os.replace(temporary, path)
            print(f"  {number}/{len(todo)} {recording.key}: {heard['seconds']:.1f} s  "
                  f"[{heard['top_language']}]", flush=True)
    print("\nDone.")
    return 0


def saved_runs(folder: Path) -> dict[str, dict]:
    runs = {}
    for run in RUNS:
        path = cache_path(folder, run)
        if path.exists():
            runs[run] = json.loads(path.read_text("utf-8"))
    return runs
