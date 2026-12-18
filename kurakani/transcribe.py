"""Speech to text. All model code lives here.

The rest of the app only uses the functions without an underscore.
"""

import logging
import os
import shutil
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from .config import MODEL_DIR

# Must be set before huggingface_hub is imported.
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

log = logging.getLogger(__name__)

_MODEL_FILES = (
    "config.json", "preprocessor_config.json", "model.bin", "tokenizer.json"
)

Progress = Callable[[float], None]  # receives the downloaded share, 0 to 1


class Loaded(NamedTuple):
    model: Any
    device: str
    language: str
    name: str = ""


class Heard(NamedTuple):
    """What a speech model wrote, and how sure it is that nobody spoke: 0 to 1."""

    text: str
    no_speech: float = 0.0


BEAM_SIZE = 5
SPEED_CLIP_SECONDS = 5
# The models the app offers, with their download source.
_REPOS = {
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "small": "Systran/faster-whisper-small",
    "medium": "Systran/faster-whisper-medium",
}
# Only to find their files, so that they can be deleted.
_OLD_REPOS = {
    "tiny": "Systran/faster-whisper-tiny", "base": "Systran/faster-whisper-base",
}


_loaded: Loaded | None = None


def load(
    model: str, language: str, compute_type: str, on_progress: Progress | None = None
) -> Loaded:
    """Load a model, downloading it first if needed. use() puts it to work."""
    import ctranslate2

    path = _model_path(model, on_progress)

    # faster-whisper has no Metal backend, so a Mac always uses the CPU.
    if sys.platform != "darwin" and ctranslate2.get_cuda_device_count() > 0:
        try:
            return _load_on("cuda", path, language, compute_type)._replace(name=model)
        except (RuntimeError, ValueError) as exc:
            log.warning("CUDA is not usable, falling back to the CPU: %s", exc)
    return _load_on("cpu", path, language, compute_type)._replace(name=model)


def use(loaded: Loaded) -> None:
    global _loaded
    _loaded = loaded


def in_use() -> Loaded | None:
    return _loaded


def device() -> str | None:
    """Where the model runs: "cpu" or "cuda". None if none is loaded yet."""
    return _loaded.device if _loaded is not None else None


def is_downloaded(model: str) -> bool:
    if Path(model).is_dir():
        return True
    repo = _repo(model)
    return repo is not None and (_folder(repo) / _MARKER).exists()


def transcribe(audio: np.ndarray, hint: str = "") -> str:
    """Turn 16kHz mono float32 audio into text. Empty if nobody spoke."""
    return hear(audio, hint).text


def hear(audio: np.ndarray, hint: str = "", loaded: Loaded | None = None) -> Heard:
    """Like transcribe(), with the hint as words to expect."""
    loaded = loaded or _loaded
    if loaded is None:
        raise RuntimeError("No model is in use yet")
    segments, _ = loaded.model.transcribe(
        audio,
        language=loaded.language,
        beam_size=BEAM_SIZE,
        # Without this, Whisper invents phrases when it is given silence.
        vad_filter=True,
        # Each dictation stands on its own, and this makes Whisper repeat itself.
        condition_on_previous_text=False,
        hotwords=hint or None,
    )
    segments = list(segments)
    text = " ".join(segment.text.strip() for segment in segments).strip()
    no_speech = max((segment.no_speech_prob for segment in segments), default=1.0)
    return Heard(text, no_speech if text else 1.0)


def speech_seconds(audio: np.ndarray) -> float:
    """How much of the audio is speech, by the voice detector that Whisper uses."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    if not audio.any():
        return 0.0
    parts = get_speech_timestamps(audio, VadOptions())
    return sum(part["end"] - part["start"] for part in parts) / 16_000


def count_tokens(text: str) -> int:
    """By the tokenizer of the model in use, or an estimate if there is none."""
    from .vocabulary import estimate_tokens

    tokenizer = getattr(_loaded.model, "hf_tokenizer", None) if _loaded else None
    if tokenizer is None:
        return estimate_tokens(text)
    return len(tokenizer.encode(" " + text, add_special_tokens=False).ids)


def speed_check(loaded: Loaded) -> float:
    """Seconds it takes to transcribe a clip of SPEED_CLIP_SECONDS.

    Whisper reads every clip as 30 seconds, so most of the time goes into that,
    and noise measures it as well as speech would.
    """
    noise = np.random.default_rng(0).normal(0, 0.05, SPEED_CLIP_SECONDS * 16_000)
    started = time.perf_counter()
    segments, _ = loaded.model.transcribe(
        noise.astype(np.float32), language=loaded.language, beam_size=BEAM_SIZE,
        vad_filter=False, condition_on_previous_text=False, max_new_tokens=40,
    )
    list(segments)
    return time.perf_counter() - started


def delete(model: str) -> bool:
    """Delete the downloaded files of a model. Returns whether there were any."""
    repo = _repo(model)
    if repo is None or Path(model).is_dir():
        return False  # a folder of the user's own is never deleted
    folder = _folder(repo)
    if not folder.is_dir():
        return False
    shutil.rmtree(folder)
    log.info("Deleted the %s model: %s", model, folder)
    return True


def _load_on(device: str, path: str, language: str, compute_type: str) -> Loaded:
    from faster_whisper import WhisperModel
    from faster_whisper.vad import get_vad_model

    started = time.perf_counter()
    model = WhisperModel(path, device=device, compute_type=compute_type)
    # Missing CUDA libraries only show up on first use. Running the model once
    # reveals that now, and also makes the first real dictation faster.
    segments, _ = model.transcribe(
        np.zeros(16_000, np.float32), language=language, beam_size=1, temperature=0
    )
    list(segments)
    get_vad_model()  # cached; loading it later would stall the HUD for a moment
    log.info(
        "Model ready on %s (%s) in %.1f s",
        device, compute_type, time.perf_counter() - started,
    )
    return Loaded(model, device, language)


_MARKER = ".complete"


def _repo(model: str) -> str | None:
    if "/" in model:
        return model
    if model in _REPOS or model in _OLD_REPOS:
        # The settings window asks for these, and that import takes seconds.
        return _REPOS.get(model) or _OLD_REPOS[model]
    from faster_whisper.utils import _MODELS

    return _MODELS.get(model)


def _folder(repo: str) -> Path:
    return MODEL_DIR / repo.replace("/", "--")


def _model_path(model: str, on_progress: Progress | None) -> str:
    """Local folder of the model. Goes online only if it is not cached yet."""
    if Path(model).is_dir():
        return model

    repo = _repo(model)
    if repo is None:
        from faster_whisper.utils import _MODELS

        raise ValueError(f"Unknown model {model!r}. Use one of: {', '.join(_MODELS)}")

    folder = _folder(repo)
    marker = folder / _MARKER
    if not marker.exists():
        log.info("Downloading model %r to %s (first run only)", model, folder)
        _download(repo, folder, on_progress)
        marker.touch()
    return str(folder)


def _download(repo: str, folder: Path, on_progress: Progress | None) -> None:
    """Fetch the model files one by one, each with a progress bar in bytes.

    faster-whisper's own downloader hides its progress, and downloading the
    repo in one call only counts files, which looks stuck on the large one.
    """
    from huggingface_hub import HfApi, hf_hub_download
    from huggingface_hub.utils import logging as hf_logging
    from huggingface_hub.utils import tqdm

    class Bar(tqdm):
        """The usual progress bar, which also reports to on_progress.

        It counts by itself, because tqdm does not without a console.
        """

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._done = kwargs.get("initial") or 0

        def update(self, n=1):
            self._done += n or 0
            # The other files are tiny.
            if on_progress is not None and (self.total or 0) > 10_000_000:
                on_progress(min(1.0, self._done / self.total))
            return super().update(n)

    hf_logging.set_verbosity_error()  # hides advice to log in; no login needed
    for name in HfApi().list_repo_files(repo):
        if name in _MODEL_FILES or name.startswith("vocabulary."):
            hf_hub_download(repo, name, local_dir=folder, tqdm_class=Bar)
