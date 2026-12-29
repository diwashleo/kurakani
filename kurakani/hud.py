"""Platform-neutral half of the HUD: the thread-safe inlet and the animation."""

import enum
import itertools
import logging
import queue
import sys
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from . import hud_geometry as geo

log = logging.getLogger(__name__)


class NoHudError(Exception):
    """There is no HUD for this operating system."""


class HudState(enum.Enum):
    LISTENING = "listening"
    PROCESSING = "processing"
    DONE = "done"
    HIDDEN = "hidden"


class HudLink:
    """The only part of the HUD that other threads may touch."""

    def __init__(self):
        # (recording number, new state or new preview text), or a function to run
        self._events: queue.SimpleQueue[tuple[int, HudState | str] | Callable] = (
            queue.SimpleQueue()
        )
        self.recording = 0  # number of the current or last recording
        self.preview_on = False  # decides the size, from the next recording on
        self._levels: deque[tuple[int, float]] = deque(maxlen=geo.MAX_SAMPLES)
        self._times: deque[float] = deque(maxlen=100)
        self._count = itertools.count()
        self.samples_per_bar = geo.DEFAULT_SAMPLES_PER_BAR

    def post(self, state: HudState) -> None:
        if state is HudState.LISTENING:
            self.recording += 1
            self._measure_rate()
            self._levels.clear()
        self._events.put((self.recording, state))

    def post_text(self, recording: int, text: str) -> None:
        self._events.put((recording, text))

    def post_action(self, action: Callable[[], None]) -> None:
        """Have a function run on the UI thread."""
        self._events.put(action)

    def add_level(self, rms: float) -> None:
        """Called on the audio thread. Appending to a deque needs no lock."""
        self._levels.append((next(self._count), rms))
        self._times.append(time.perf_counter())

    def _measure_rate(self) -> None:
        # Audio buffers differ in length between microphones. Levels arrive all
        # the time, so the pace is known before a recording starts.
        times = list(self._times)
        gaps = [b - a for a, b in zip(times, times[1:]) if b - a < 0.5]
        if gaps:
            self.samples_per_bar = geo.samples_per_bar(sum(gaps) / len(gaps))

    # UI thread.

    def next_event(self) -> tuple[int, HudState | str] | None:
        """The next change to show. Runs the actions that come before it."""
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                return None
            if not callable(event):
                return event
            try:
                event()
            except Exception:
                log.exception("An action from the tray menu failed")

    def run_actions(self) -> None:
        """For when there is no HUD: run the actions, ignore everything else."""
        while self.next_event() is not None:
            pass

    def voice(self) -> list[float]:
        return geo.voice(list(self._levels), self.samples_per_bar)


@dataclass
class Frame:
    """Everything a platform needs to draw one picture."""

    session: int  # changes whenever a new recording starts
    layout: geo.Layout
    bars: list[geo.Bar]
    text: str  # not shortened yet; see geo.fit_text()
    opacity: float  # of the whole window


class Animation:
    """Turns states and levels into frames. Runs on the UI thread."""

    def __init__(self, link: HudLink):
        self._link = link
        self._state = HudState.HIDDEN
        self._since = 0.0
        self._session = 0
        self._frozen = geo.DOTS  # the voice, once recording has ended
        self._reaches = geo.DOTS  # as last drawn
        self._layout = geo.COMPACT
        self._newest_text = ""
        self._text = ""
        self._text_since = 0.0

    def frame(self, now: float) -> Frame | None:
        """The picture for this moment, or None while the HUD is hidden."""
        while (event := self._link.next_event()) is not None:
            recording, change = event
            if isinstance(change, HudState):
                self._enter(change, recording, now)
            elif recording == self._session and self._state is HudState.LISTENING:
                self._newest_text = change

        if now - self._text_since >= geo.TEXT_INTERVAL:
            self._show_newest_text(now)

        elapsed = now - self._since
        remaining = 1.0
        if self._state is HudState.LISTENING:
            self._reaches = self._link.voice()
        elif self._state is HudState.PROCESSING:
            self._reaches = geo.settle(self._frozen, elapsed)
        elif self._state is HudState.DONE:
            remaining = 1 - elapsed / geo.FADE_OUT
            if remaining <= 0:
                self._state = HudState.HIDDEN
        if self._state is HudState.HIDDEN:
            return None

        return Frame(
            self._session,
            self._layout,
            geo.bars(
                [reach * remaining for reach in self._reaches],
                self._state is HudState.LISTENING,
                self._layout,
            ),
            self._text,
            geo.PANEL_OPACITY * remaining,
        )

    def _enter(self, state: HudState, recording: int, now: float) -> None:
        if state is HudState.LISTENING:
            self._session = recording
            self._layout = geo.WITH_TEXT if self._link.preview_on else geo.COMPACT
        elif self._state is HudState.LISTENING:
            # Freeze the voice: the microphone goes on delivering levels.
            self._frozen = self._reaches = self._link.voice()
        if state in (HudState.LISTENING, HudState.HIDDEN):
            self._newest_text = ""
        self._show_newest_text(now)
        self._state = state
        self._since = now

    def _show_newest_text(self, now: float) -> None:
        if self._text != self._newest_text:
            self._text = self._newest_text
            self._text_since = now


def create_hud(link: HudLink):
    """Create the HUD for this OS. Must be called on the main thread.

    The result has run(should_stop), which blocks while the UI runs and raises
    if it crashes, and close().
    """
    if sys.platform == "win32":
        from .hud_windows import WindowsHud

        return WindowsHud(link)
    if sys.platform == "darwin":
        from .hud_macos import MacHud

        return MacHud(link)
    if sys.platform == "linux":
        from .hud_linux import LinuxHud

        return LinuxHud(link)
    raise NoHudError(f"There is no HUD for {sys.platform} yet")
