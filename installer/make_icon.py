"""Draws the app icon, from the same design as the tray icon: .ico, .icns or .png."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kurakani.tray import Look, draw_icon  # noqa: E402

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

target = Path(sys.argv[1])
target.parent.mkdir(parents=True, exist_ok=True)
if target.suffix == ".icns":
    from PIL import Image

    images = []
    for size in (16, 32, 64, 128, 256, 512, 1024):
        # Mac icons have a transparent border.
        tile = draw_icon(Look.IDLE, round(size * 0.8 / 2) * 2)
        image = Image.new("RGBA", (size, size))
        image.paste(tile, ((size - tile.width) // 2,) * 2)
        images.append(image)
    images[-1].save(target, append_images=images[:-1])
    sys.exit()

if target.suffix == ".png":
    draw_icon(Look.IDLE, 256).save(target)
    sys.exit()

# Every size is drawn by itself, because shrinking a large one would blur it.
images = [draw_icon(Look.IDLE, size) for size in SIZES]
images[-1].save(
    target, sizes=[(size, size) for size in SIZES], append_images=images[:-1]
)
