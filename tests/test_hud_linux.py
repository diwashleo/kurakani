"""Tests for the HUD of Linux. Some show it for a moment, on the real screen."""

import ctypes
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

if sys.platform != "linux":
    raise unittest.SkipTest("Linux only")

from kurakani import hud_geometry as geo
from kurakani import hud_linux
from kurakani.hud import Frame, HudLink, HudState, NoHudError
from kurakani.hud_linux import Area, draw, place

SCREEN = Area((0, 0, 1920, 1080))


def frame(reach: float = 5.0, opacity: float = 1.0) -> Frame:
    bars = geo.bars([reach] * geo.BAR_COUNT, True, geo.COMPACT)
    return Frame(1, geo.COMPACT, bars, "", opacity)


class Place(unittest.TestCase):
    def test_bottom_centre(self):
        for scale, screen, work, expected in (
            # Wayland does not tell where the panel is.
            (1.0, SCREEN, None, (906, 986, 108, 34)),
            (1.0, SCREEN, Area((0, 0, 1920, 1040)), (906, 994, 108, 34)),
            (2.0, SCREEN, SCREEN, (852, 988, 216, 68)),
            # The panel of a taller screen says nothing about this one.
            (1.0, SCREEN, Area((0, 0, 4480, 1400)), (906, 1034, 108, 34)),
            (1.0, Area((1920, 200, 3200, 1000)), None, (2506, 906, 108, 34)),
        ):
            with self.subTest(scale=scale, screen=screen, work=work):
                self.assertEqual(place(geo.COMPACT, scale, screen, work), expected)


class Picture(unittest.TestCase):
    def test_colours_and_corners(self):
        for scale in (1.0, 1.25, 2.0):
            with self.subTest(scale):
                pixels = draw(frame(), scale)
                height, width = pixels.shape[:2]
                self.assertEqual((width, height), (round(108 * scale), round(34 * scale)))
                self.assertEqual(pixels[0, 0].tolist(), [0, 0, 0, 0])
                self.assertEqual(
                    pixels[height // 2, round(6 * scale)].tolist(), [*geo.BACKGROUND[::-1], 255]
                )
                blue, green, red = (pixels[..., i].astype(int) for i in range(3))
                reddish = red - blue > 60  # the newest bars, so on the right
                self.assertTrue(reddish.any())
                self.assertFalse(reddish[:, : width // 2].any())

    def test_fading(self):
        full, half = draw(frame(), 1.0), draw(frame(opacity=0.5), 1.0)
        # Colours fade along with the alpha, or X would show them too bright.
        self.assertLessEqual(abs(full.astype(int) - 2 * half.astype(int)).max(), 1)
        self.assertTrue((half[..., :3].max(axis=2) <= half[..., 3]).all())


class NoDisplay(unittest.TestCase):
    def test_is_explained(self):
        for value in ("", ":987"):
            with self.subTest(value), mock.patch.dict(os.environ, DISPLAY=value):
                self.assertRaises(NoHudError, hud_linux.LinuxHud, HudLink())
        with mock.patch.object(hud_linux, "_load_libraries", side_effect=OSError("no libXfixes")):
            with mock.patch.dict(os.environ, DISPLAY=":0"):
                self.assertRaises(NoHudError, hud_linux.LinuxHud, HudLink())


@unittest.skipUnless(os.environ.get("DISPLAY"), "needs a display")
class OnTheScreen(unittest.TestCase):
    def setUp(self):
        self.link = HudLink()
        self.hud = hud_linux.LinuxHud(self.link)
        self.addCleanup(self.hud.close)

    def test_shows_the_picture_and_hides(self):
        self.link.post(HudState.LISTENING)
        self.hud._update()
        self.assertTrue(self.hud._visible)
        width, height = self.hud._geometry(self.hud._window)[2:]
        self.assertEqual(self.hud._pixels.shape, (height, width, 4))
        # X reads the memory as rows of pixels.
        self.assertTrue(self.hud._pixels.flags["C_CONTIGUOUS"])
        self.link.post(HudState.HIDDEN)
        self.hud._update()
        self.assertFalse(self.hud._visible)

    def test_clicks_go_through(self):
        xext = ctypes.CDLL("libXext.so.6")
        get = xext.XShapeGetRectangles
        get.restype = ctypes.c_void_p
        get.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
        ]
        count, order = ctypes.c_int(-1), ctypes.c_int()
        get(
            self.hud._display, self.hud._window, hud_linux.SHAPE_INPUT,
            ctypes.byref(count), ctypes.byref(order),
        )
        self.assertEqual(count.value, 0)

    def test_an_x_error_is_only_logged(self):
        with self.assertLogs(hud_linux.log, "WARNING"):
            self.assertIsNone(self.hud._geometry(1))
        self.link.post(HudState.HIDDEN)
        self.hud._update()

    def test_a_lost_display_does_not_end_the_app(self):
        """XWayland can stop at any time, and Xlib then normally calls exit()."""
        code = """
import ctypes, time
from kurakani.hud import HudLink, HudState
from kurakani.hud_linux import LinuxHud
link = HudLink()
hud = LinuxHud(link)
other = hud._x.XOpenDisplay(None)
hud._x.XKillClient.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
hud._x.XKillClient(other, hud._window)
hud._x.XSync(other, 0)
link.post(HudState.LISTENING)
end = time.monotonic() + 5
try:
    hud.run(lambda: time.monotonic() > end)
except ConnectionError as exc:
    print("raised:", exc)
hud.close()
print("alive")
"""
        done = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, timeout=20,
            cwd=Path(__file__).resolve().parent.parent, check=False,
        )
        self.assertEqual(done.stdout.splitlines()[-2:], ["raised: The X11 display is gone", "alive"],
                         done.stderr)

    def test_run_ends(self):
        end = time.monotonic() + 0.3
        self.hud.run(lambda: time.monotonic() > end)


if __name__ == "__main__":
    unittest.main()
