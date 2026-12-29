"""Microphone capture with pre-roll. Audio only ever lives in memory."""

import ctypes
import logging
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import NamedTuple

import numpy as np
import soxr

try:
    import sounddevice as sd
except OSError:
    # Only Linux takes PortAudio from the system. open() says that it is missing.
    sd = None

from . import permissions

log = logging.getLogger(__name__)

TARGET_RATE = 16_000  # what Whisper expects
RING_SECONDS = 1.5
MOST_CHANNELS = 2
STALE_SECONDS = 1.0  # no buffer for this long means the microphone is gone


class AudioError(Exception):
    """The microphone is unavailable or stopped delivering audio."""


class LiveAudio(NamedTuple):
    """A running recording, for someone who wants to follow along."""

    preroll: list[np.ndarray]
    skip_frames: int  # to leave out at the start of the pre-roll
    rate: int
    incoming: deque[np.ndarray]  # filled from now on, dropping the oldest


def init_thread() -> None:
    """Prepare a background thread for using Recorder.

    WASAPI needs COM, which Windows sets up per thread. PortAudio only does so
    on the main thread; elsewhere the native stream would fail to open.
    """
    if sys.platform == "win32":
        coinit_apartmentthreaded = 2  # the mode PortAudio uses
        ctypes.WinDLL("ole32").CoInitializeEx(None, coinit_apartmentthreaded)


def _default_input_device() -> dict:
    """The default microphone, described at its native rate where possible.

    On Windows, PortAudio defaults to the MME API, which reports 44.1kHz
    whatever the hardware does. WASAPI reports the real rate.
    """
    if sys.platform == "win32":
        for api in sd.query_hostapis():
            if "WASAPI" in api["name"] and api["default_input_device"] >= 0:
                return sd.query_devices(api["default_input_device"])
    return sd.query_devices(kind="input")


def microphone_names() -> list[str]:
    """Every microphone once, although Windows lists each under several systems."""
    devices = list(sd.query_devices())
    for api in sd.query_hostapis():
        if sys.platform == "win32" and "WASAPI" in api["name"]:
            devices = [devices[index] for index in api["devices"]]
            break
    return list(
        dict.fromkeys(d["name"] for d in devices if d["max_input_channels"] > 0)
    )


def _named_input_device(name: str) -> dict | None:
    found = [
        d for d in sd.query_devices()
        if d["name"] == name and d["max_input_channels"] > 0
    ]
    for device in found:
        if "WASAPI" in sd.query_hostapis(device["hostapi"])["name"]:
            return device
    return found[0] if found else None


class Recorder:
    """One input stream, open for the whole session, feeding a ring buffer."""

    def __init__(
        self,
        preroll_ms: int,
        on_level: Callable[[float], None] | None = None,
        microphone: str = "",
    ):
        self._preroll_seconds = preroll_ms / 1000
        self.microphone = microphone  # used from the next open(). "" is the default
        self.microphone_missing = False  # if so, the default is used instead
        # Called with the RMS level (0..1) of every buffer, on the audio
        # thread. It must return quickly.
        self.on_level = on_level

        self._lock = threading.Lock()
        self._ring: deque[np.ndarray] = deque()
        self._ring_frames = 0
        self._ring_limit = 0
        self._recording: list[np.ndarray] | None = None
        self._skip_frames = 0
        self._live: deque[np.ndarray] | None = None
        self._last_buffer_at = 0.0
        self._overflows = 0
        self._rate = 0
        self._stream: sd.InputStream | None = None

    def open(self) -> None:
        # Without it, macOS would deliver nothing but silence.
        problem = permissions.problem("microphone")
        if problem is not None:
            raise AudioError(problem)
        if sd is None:
            raise AudioError(
                "PortAudio is missing, which records the microphone. Install it with: "
                "sudo apt install libportaudio2"
            )
        try:
            device = None
            if self.microphone:
                device = _named_input_device(self.microphone)
            self.microphone_missing = bool(self.microphone) and device is None
            if device is None:
                device = _default_input_device()
            try:
                self._open_stream(device)
            except sd.PortAudioError:
                fallback = sd.query_devices(kind="input")
                if fallback["index"] == device["index"]:
                    raise
                log.warning("Cannot open the microphone natively, using fallback")
                self._open_stream(fallback)
                self.microphone_missing = bool(self.microphone)
        except (sd.PortAudioError, ValueError) as exc:
            raise AudioError(f"Cannot open the default microphone: {exc}") from exc

    def _open_stream(self, device: dict) -> None:
        self._rate = int(device["default_samplerate"])
        self._set_ring_limit()
        channels = device["max_input_channels"]
        if sys.platform == "linux":
            # The default device claims up to 128, nearly all of them silent. Their
            # average would be far too quiet.
            channels = min(channels, MOST_CHANNELS)
        stream = sd.InputStream(
            device=device["index"],
            samplerate=self._rate,
            channels=channels,
            dtype="float32",
            callback=self._callback,
        )
        try:
            stream.start()
        except sd.PortAudioError:
            stream.close()
            raise
        self._stream = stream
        log.info("Microphone: %s, %d Hz", device["name"], self._rate)

    def _set_ring_limit(self) -> None:
        # A pre-roll longer than the ring needs a longer ring.
        ring_seconds = max(RING_SECONDS, self._preroll_seconds)
        self._ring_limit = int(ring_seconds * self._rate)

    def set_preroll(self, milliseconds: int) -> None:
        with self._lock:
            self._preroll_seconds = milliseconds / 1000
            self._set_ring_limit()

    def close(self) -> None:
        if self._stream is not None:
            stream, self._stream = self._stream, None
            stream.close()

    def reopen(self) -> None:
        """Recover after the microphone was unplugged or the PC slept."""
        with self._lock:
            self._recording = None
            self._ring.clear()
            self._ring_frames = 0
        try:
            self.close()
        except sd.PortAudioError:
            pass  # the device behind the stream is already gone
        self.find_devices()
        self.open()

    def find_devices(self) -> None:
        """Notice newly connected microphones. The stream must be closed."""
        # PortAudio only lists devices at initialisation, so restart it.
        sd._terminate()
        sd._initialize()

    def _callback(self, indata, frames, _time_info, status) -> None:
        buffer = indata.copy()  # PortAudio reuses indata after we return
        with self._lock:
            self._last_buffer_at = time.perf_counter()
            if status.input_overflow:
                self._overflows += 1
            if self._recording is not None:
                self._recording.append(buffer)
                if self._live is not None:
                    self._live.append(buffer)
            self._ring.append(buffer)
            self._ring_frames += frames
            while self._ring_frames - len(self._ring[0]) >= self._ring_limit:
                self._ring_frames -= len(self._ring.popleft())
        if self.on_level is not None:
            self.on_level(float(np.sqrt(np.mean(np.square(buffer)))))

    def start(self) -> None:
        """Start recording, beginning with the pre-roll already in the ring."""
        with self._lock:
            self._recording = list(self._ring)
            self._live = None
            preroll_frames = int(self._preroll_seconds * self._rate)
            self._skip_frames = max(0, self._ring_frames - preroll_frames)
            self._overflows = 0

    def follow(self, max_seconds: float) -> LiveAudio:
        """Get a copy of the current recording, live, starting at the pre-roll.

        If the reader falls behind by max_seconds, it loses the oldest audio.
        The recording itself is not affected.
        """
        with self._lock:
            if self._recording is None:
                raise AudioError("There is no recording to follow")
            preroll = list(self._recording)
            frames = len(preroll[-1]) if preroll else self._rate // 100
            buffers = max(1, round(max_seconds * self._rate / frames))
            self._live = deque(maxlen=buffers)
            return LiveAudio(preroll, self._skip_frames, self._rate, self._live)

    def cancel(self) -> None:
        with self._lock:
            self._recording = None

    def stop(self) -> np.ndarray:
        """Finish recording and return it as 16kHz mono float32."""
        # Sound made just before the key came up is still inside the audio
        # driver. Wait for it, or the last word gets clipped.
        if self._stream is not None:
            time.sleep(min(self._stream.latency + 0.02, 0.3))

        with self._lock:
            buffers, self._recording = self._recording, None
            skip = self._skip_frames
            overflows = self._overflows
            silent_for = time.perf_counter() - self._last_buffer_at
        if not buffers or silent_for > STALE_SECONDS:
            raise AudioError("The microphone stopped delivering audio")
        if overflows:
            log.warning("Audio was dropped %d time(s) in this recording", overflows)

        audio = np.concatenate(buffers)[skip:].mean(axis=1)
        if not audio.any():
            log.warning(
                "The recording is pure silence. Check that the microphone is not "
                "muted and that this app is allowed to use it"
            )
        if self._rate != TARGET_RATE:
            audio = soxr.resample(audio, self._rate, TARGET_RATE)
        return audio.astype(np.float32, copy=False)
