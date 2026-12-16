"""What the HUD looks like: dimensions, colours, timings and shapes.

The design is a small sound wave made of rounded bars, on a pill.

Platform neutral. Windows and macOS import this unchanged and only draw the
bars. All lengths are in unscaled pixels, with y pointing down.
"""

import math
from collections.abc import Callable, Sequence
from typing import NamedTuple

Colour = tuple[int, int, int]


class Layout(NamedTuple):
    """A size of the HUD. Its position on the screen is calculated from this."""

    width: int
    height: int
    corner_radius: int
    bars_middle: int  # y of the line the bars are centred on
    shows_text: bool


COMPACT = Layout(108, 34, corner_radius=17, bars_middle=17, shows_text=False)
WITH_TEXT = Layout(300, 60, corner_radius=17, bars_middle=19, shows_text=True)

SCREEN_MARGIN = 12  # gap between the HUD and the taskbar or Dock

# Colours (RGB)
BACKGROUND = (0x17, 0x18, 0x1C)
BAR = (0xF5, 0xF3, 0xEF)
NEWEST_BAR = (0xFF, 0x5A, 0x4F)  # only while listening
TEXT = (0xA5, 0xA2, 0x9C)  # dimmer than the bars: it is provisional
PANEL_OPACITY = 0.9

# Timings (seconds)
FPS = 30
BAR_SECONDS = 0.05  # how much sound one bar shows
SETTLE = 0.25  # from the voice to the ripple
FADE_OUT = 0.4
TEXT_INTERVAL = 1 / 15  # the text changes at most this often

# Bars
BAR_COUNT = 19
NEWEST_COUNT = 2
BAR_WIDTH = 2.2
BAR_SPACING = 4.7  # centre to centre
MAX_REACH = 10.5  # above and below the middle, not counting the round ends

# Preview text
TEXT_SIZE = 13
TEXT_MARGIN = 16  # left and right
TEXT_MIDDLE = 44
ELLIPSIS = "\u2026"

# Speech at this RMS or louder reaches the full height. Lower it for a quiet
# microphone. The exponent lifts normal speech relative to loud peaks; zero
# stays zero, so a silent microphone draws a flat row of dots.
FULL_SCALE_RMS = 0.06
LOUDNESS_EXPONENT = 0.7

# RMS samples kept. Enough for the full width at any usual audio buffer size.
MAX_SAMPLES = 1024
MAX_SAMPLES_PER_BAR = MAX_SAMPLES // (BAR_COUNT + 1)
DEFAULT_SAMPLES_PER_BAR = 5  # for the common 10 ms audio buffer

DOTS = [0.0] * BAR_COUNT


class Bar(NamedTuple):
    """A vertical bar. Its ends are half circles, inside top and bottom."""

    x: float  # centre
    top: float
    bottom: float
    width: float
    colour: Colour


def loudness(rms: float) -> float:
    """Scale an RMS level to 0..1."""
    return min(1.0, (max(0.0, rms) / FULL_SCALE_RMS) ** LOUDNESS_EXPONENT)


def samples_per_bar(seconds_per_sample: float) -> int:
    """How many RMS samples to combine so that a bar shows BAR_SECONDS."""
    wanted = round(BAR_SECONDS / max(seconds_per_sample, 1e-6))
    return min(MAX_SAMPLES_PER_BAR, max(1, wanted))


def voice(samples: Sequence[tuple[int, float]], per_bar: int) -> list[float]:
    """Turn the RMS buffer into the reach of every bar, newest on the right.

    Each sample is (running count, rms), oldest first. Samples are combined into
    numbered bars by that count, not by their place in the buffer, and only
    complete bars are shown. A bar therefore never changes while it moves left.
    """
    groups: dict[int, list[float]] = {}
    for index, rms in samples:
        groups.setdefault(index // per_bar, []).append(rms)

    count = samples[-1][0] + 1 if samples else 0
    end = count // per_bar  # the bar still being collected
    reaches = []
    for number in range(end - BAR_COUNT, end):
        group = groups.get(number)
        level = loudness(sum(group) / len(group)) if group else 0.0
        reaches.append(level * MAX_REACH)
    return reaches


def ripple(elapsed: float) -> list[float]:
    """The reach of every bar while processing: dots with a travelling wave."""
    return [
        1 + 3.4 * max(0.0, math.sin(5 * elapsed - 0.5 * i)) for i in range(BAR_COUNT)
    ]


def settle(start: Sequence[float], elapsed: float) -> list[float]:
    """The ripple, reached smoothly from the bars the voice left behind."""
    t = min(1.0, elapsed / SETTLE)
    t = 1 - (1 - t) ** 3
    return [a + (b - a) * t for a, b in zip(start, ripple(elapsed))]


def first_bar(layout: Layout) -> float:
    """Centre of the first bar, with all bars centred horizontally."""
    return layout.width / 2 - (BAR_COUNT - 1) * BAR_SPACING / 2


def bars(reaches: Sequence[float], listening: bool, layout: Layout) -> list[Bar]:
    """Turn the reach above and below the middle into bars to draw."""
    first_new = BAR_COUNT - NEWEST_COUNT if listening else BAR_COUNT
    left = first_bar(layout)
    end = BAR_WIDTH / 2
    return [
        Bar(
            left + i * BAR_SPACING,
            layout.bars_middle - reach - end,
            layout.bars_middle + reach + end,
            BAR_WIDTH,
            NEWEST_BAR if i >= first_new else BAR,
        )
        for i, reach in enumerate(reaches)
    ]


def fit_text(text: str, measure: Callable[[str], float], layout: Layout) -> str:
    """Shorten text to one line by removing whole words from the left.

    measure returns the width of a string in unscaled pixels.
    """
    available = layout.width - 2 * TEXT_MARGIN
    if measure(text) <= available:
        return text
    words = text.split()
    tail = words.pop()
    while words and measure(f"{ELLIPSIS} {words[-1]} {tail}") <= available:
        tail = f"{words.pop()} {tail}"
    # Only a single enormous word can still be too long.
    while measure(f"{ELLIPSIS} {tail}") > available:
        tail = tail[1:]
    return f"{ELLIPSIS} {tail}"
