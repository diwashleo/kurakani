"""Where the tool keeps recordings, models and reports: a folder outside the project,
so that no audio can end up in git.
"""

import json
import os
import re
import unicodedata
import wave
from pathlib import Path
from typing import NamedTuple

import numpy as np

RATE = 16_000
PROJECT = Path(__file__).resolve().parents[2]
# Beside the project folder, such as E:\kurakani-nepali.
DEFAULT_FOLDER = PROJECT.parent / "kurakani-nepali"


class Recording(NamedTuple):
    speaker: str
    id: str
    group: str
    language: str  # the language spoken: "ne" or "en"
    text: str  # what was said, as it should be written
    wav: Path
    seconds: float
    source: str  # "recorded", or the name of the imported file

    @property
    def key(self) -> str:
        return f"{self.speaker}/{self.id}"


def data_folder(chosen: str | None = None) -> Path:
    folder = Path(chosen or os.environ.get("KURAKANI_NEPALI_FOLDER") or DEFAULT_FOLDER)
    folder = folder.expanduser().resolve()
    if folder == PROJECT or PROJECT in folder.parents:
        raise ValueError(
            f"{folder} is inside the project. Choose a folder outside it, so that "
            "no recording ends up in git."
        )
    return folder


def safe_name(name: str) -> str:
    """A speaker's name as it can be used in a file name."""
    kept = "".join(
        char if unicodedata.category(char)[0] in "LMN" or char in "-_" else " "
        for char in name
    )
    cleaned = re.sub(r"\s+", "-", kept.strip()).strip("-_")
    if not cleaned:
        raise ValueError("Please enter a name with at least one letter or digit.")
    return cleaned[:40]


def recordings_folder(folder: Path, speaker: str) -> Path:
    return folder / "recordings" / speaker


def write_wav(path: Path, audio: np.ndarray) -> None:
    """16 kHz mono 16-bit WAV, from float audio between -1 and 1."""
    samples = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with wave.open(str(temporary), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(samples.tobytes())
    os.replace(temporary, path)


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as file:
        if (file.getnchannels(), file.getsampwidth(), file.getframerate()) != (1, 2, RATE):
            raise ValueError(f"{path} is not 16 kHz mono 16-bit")
        data = file.readframes(file.getnframes())
    return np.frombuffer(data, "<i2").astype(np.float32) / 32768


def save_recording(
    folder: Path, speaker: str, sentence_id: str, group: str, language: str,
    text: str, audio: np.ndarray, source: str,
) -> Recording:
    """The WAV file, and beside it what was said, so later edits of the list don't matter."""
    place = recordings_folder(folder, speaker)
    wav = place / f"{sentence_id}.wav"
    write_wav(wav, audio)
    recording = Recording(
        speaker, sentence_id, group, language, text, wav, round(len(audio) / RATE, 2), source
    )
    details = recording._asdict()
    details["wav"] = wav.name
    (place / f"{sentence_id}.json").write_text(
        json.dumps(details, ensure_ascii=False, indent=1), "utf-8"
    )
    return recording


def list_recordings(folder: Path) -> list[Recording]:
    found = []
    for details_path in sorted((folder / "recordings").glob("*/*.json")):
        details = json.loads(details_path.read_text("utf-8"))
        wav = details_path.with_name(details["wav"])
        if wav.exists():
            details["wav"] = wav
            found.append(Recording(**details))
    return found
