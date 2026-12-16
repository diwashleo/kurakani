"""Draws the app icon, from the same design as the tray icon."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kurakani.tray import Look, draw_icon  # noqa: E402

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

target = Path(sys.argv[1])
target.parent.mkdir(parents=True, exist_ok=True)
# Every size is drawn by itself, because shrinking a large one would blur it.
images = [draw_icon(Look.IDLE, size) for size in SIZES]
images[-1].save(
    target, sizes=[(size, size) for size in SIZES], append_images=images[:-1]
)
