"""Live preview text from a small streaming model. All Vosk code lives here.

The preview is only ever shown, never pasted. This module is imported only when
live_preview is on.
"""

import json
import logging
import os
import shutil
import tempfile
import threading
import time
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path

import numpy as np
import soxr

from .audio import TARGET_RATE, LiveAudio, Recorder
from .config import MODEL_DIR

log = logging.getLogger(__name__)

MODEL_NAME = "vosk-model-small-en-us-0.15"
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"

BACKLOG_SECONDS = 1.0  # older audio is dropped if Vosk falls behind
POLL_SECONDS = 0.05
# Vosk cannot be interrupted, so it gets small pieces. This is how long it can
# go on working, at most, after the key is released.
PIECE_SECONDS = 0.1


class _Session:
    """The preview of one recording."""

    def __init__(self, number: int, audio: LiveAudio):
        self.number = number
        self.audio = audio
        self.active = True
        self.text = ""
        self.lock = threading.Lock()


class Preview:
    def __init__(
        self,
        show: Callable[[int, str], None],  # receives recording number and text
        on_failure: Callable[[], None],
        on_progress: Callable[[float], None] = lambda share: None,  # of the download
    ):
        """Load the model, downloading it first if needed."""
        import vosk

        vosk.SetLogLevel(-1)
        self._show = show
        self._on_failure = on_failure
        self._new_recognizer = vosk.KaldiRecognizer

        started = time.perf_counter()
        self._model = vosk.Model(str(_model_folder(on_progress)))
        # The first use is slow, so get it over with.
        recognizer = self._new_recognizer(self._model, TARGET_RATE)
        recognizer.AcceptWaveform(bytes(2 * TARGET_RATE))
        log.info("Preview model ready in %.1f s", time.perf_counter() - started)

        self._session: _Session | None = None
        self._wake = threading.Event()
        self._closing = False
        self._thread = threading.Thread(target=self._work, name="preview", daemon=True)
        self._thread.start()

    # Any thread. These return at once.

    def start(self, number: int, recorder: Recorder) -> None:
        if self._thread.is_alive():
            self._session = _Session(number, recorder.follow(BACKLOG_SECONDS))
            self._wake.set()

    def stop(self) -> str | None:
        """End the current preview and return its last text, if there was one."""
        session, self._session = self._session, None
        if session is None:
            return None
        with session.lock:
            session.active = False
            return session.text

    def close(self) -> None:
        self._closing = True
        self.stop()
        self._wake.set()

    # Worker thread.

    def _work(self) -> None:
        try:
            while True:
                self._wake.wait()
                self._wake.clear()
                if self._closing:
                    return
                session = self._session
                if session is not None:
                    self._preview(session)
        except Exception:
            log.exception("The live preview failed. Dictation works without it")
            self._on_failure()

    def _preview(self, session: _Session) -> None:
        audio = session.audio
        recognizer = self._new_recognizer(self._model, TARGET_RATE)
        # Keeps its state between calls, so there are no clicks at the joins.
        resampler = soxr.ResampleStream(audio.rate, TARGET_RATE, 1, dtype="float32")
        finished: list[str] = []

        for mono in self._pieces(session):
            piece = resampler.resample_chunk(mono)
            pcm = (np.clip(piece, -1, 1) * 32767).astype(np.int16).tobytes()
            partial = ""
            if recognizer.AcceptWaveform(pcm):
                # A pause ended this segment, and Vosk starts afresh.
                finished.append(json.loads(recognizer.Result())["text"])
            else:
                partial = json.loads(recognizer.PartialResult())["partial"]
            self._publish(session, " ".join(filter(None, [*finished, partial])))

    def _pieces(self, session: _Session) -> Iterator[np.ndarray]:
        """Short mono pieces of the recording, until it ends."""
        audio = session.audio
        piece_frames = int(PIECE_SECONDS * audio.rate)
        if audio.preroll:
            mono = np.concatenate(audio.preroll)[audio.skip_frames :].mean(axis=1)
            for start in range(0, len(mono), piece_frames):
                if not session.active:
                    return
                yield mono[start : start + piece_frames]

        while session.active:
            # Take only what is needed now. The rest stays in the bounded queue,
            # where it is dropped if it gets too old.
            buffers, frames = [], 0
            while audio.incoming and frames < piece_frames:
                buffers.append(audio.incoming.popleft())
                frames += len(buffers[-1])
            if buffers:
                yield np.concatenate(buffers).mean(axis=1)
            else:
                time.sleep(POLL_SECONDS)

    def _publish(self, session: _Session, text: str) -> None:
        # The lock guarantees that nothing is shown after stop() has returned.
        with session.lock:
            if session.active and text != session.text:
                session.text = text
                self._show(session.number, text)


def _model_folder(on_progress: Callable[[float], None]) -> Path:
    folder = MODEL_DIR / MODEL_NAME
    if folder.is_dir():
        return folder

    import requests  # these two come with vosk
    from tqdm import tqdm

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    prefix = ".partial-"
    for leftover in MODEL_DIR.glob(f"{prefix}*"):
        shutil.rmtree(leftover, ignore_errors=True)

    log.info("Downloading the preview model to %s (first run only)", folder)
    # Only a complete model ever gets the final name.
    with tempfile.TemporaryDirectory(
        prefix=prefix, dir=MODEL_DIR, ignore_cleanup_errors=True
    ) as temporary:
        archive = Path(temporary) / "model.zip"
        with requests.get(MODEL_URL, stream=True, timeout=15) as response:
            response.raise_for_status()
            size = int(response.headers.get("Content-Length", 0)) or None
            done = 0
            with open(archive, "wb") as file, tqdm(
                total=size, unit="B", unit_scale=True, desc=MODEL_NAME
            ) as progress:
                for block in response.iter_content(1 << 16):
                    file.write(block)
                    progress.update(len(block))
                    done += len(block)
                    if size:
                        on_progress(done / size)
        with zipfile.ZipFile(archive) as contents:
            contents.extractall(temporary)
        _rename(Path(temporary) / MODEL_NAME, folder)
    return folder


def _rename(source: Path, target: Path) -> None:
    for attempt in range(10):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            # Windows antivirus may still be scanning the new files.
            if attempt == 9:
                raise
            time.sleep(0.5)
