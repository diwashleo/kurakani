"""Linux HUD: an X11 window that never takes focus and lets clicks through.

Wayland desktops show it too, through XWayland. The Wayland way to do this, layer-shell,
is missing in GNOME, so it could not be the only one. Live preview is not drawn yet.
"""

import ctypes
import logging
import os
import time
from collections.abc import Callable
from ctypes import (
    CFUNCTYPE, POINTER, Structure, byref, c_char_p, c_int, c_long, c_ubyte, c_uint, c_ulong,
    c_void_p,
)

import numpy as np
from PIL import Image, ImageDraw

from . import hud_geometry as geo
from .hud import Animation, Frame, HudLink, NoHudError

log = logging.getLogger(__name__)

IDLE_POLL = 0.015  # seconds
SUPERSAMPLE = 4  # the picture is drawn this much larger, then scaled down
# Wayland does not tell where the panel is, so stay above a usual one.
PANEL_HEIGHT = 48

Window = Atom = c_ulong
TRUE_COLOR, INPUT_OUTPUT, Z_PIXMAP, SHAPE_INPUT, ANY_TYPE = 4, 1, 2, 2, 0
CW_BACK_PIXEL, CW_BORDER_PIXEL, CW_OVERRIDE_REDIRECT, CW_COLORMAP = 1 << 1, 1 << 3, 1 << 9, 1 << 13
XA_ATOM = 4
PROP_MODE_REPLACE = 0


class XVisualInfo(Structure):
    _fields_ = [
        ("visual", c_void_p), ("visualid", c_ulong), ("screen", c_int), ("depth", c_int),
        ("c_class", c_int), ("red_mask", c_ulong), ("green_mask", c_ulong),
        ("blue_mask", c_ulong), ("colormap_size", c_int), ("bits_per_rgb", c_int),
    ]


class XSetWindowAttributes(Structure):
    _fields_ = [
        ("background_pixmap", c_ulong), ("background_pixel", c_ulong),
        ("border_pixmap", c_ulong), ("border_pixel", c_ulong), ("bit_gravity", c_int),
        ("win_gravity", c_int), ("backing_store", c_int), ("backing_planes", c_ulong),
        ("backing_pixel", c_ulong), ("save_under", c_int), ("event_mask", c_long),
        ("do_not_propagate_mask", c_long), ("override_redirect", c_int),
        ("colormap", c_ulong), ("cursor", c_ulong),
    ]


class XErrorEvent(Structure):
    _fields_ = [
        ("type", c_int), ("display", c_void_p), ("resourceid", c_ulong), ("serial", c_ulong),
        ("error_code", c_ubyte), ("request_code", c_ubyte), ("minor_code", c_ubyte),
    ]


class XRRMonitorInfo(Structure):
    _fields_ = [
        ("name", Atom), ("primary", c_int), ("automatic", c_int), ("noutput", c_int),
        ("x", c_int), ("y", c_int), ("width", c_int), ("height", c_int),
        ("mwidth", c_int), ("mheight", c_int), ("outputs", c_void_p),
    ]


ErrorHandler = CFUNCTYPE(c_int, c_void_p, POINTER(XErrorEvent))
LossHandler = CFUNCTYPE(c_int, c_void_p)
ExitHandler = CFUNCTYPE(None, c_void_p, c_void_p)


def _load(name: str, signatures: dict[str, tuple]) -> ctypes.CDLL:
    library = ctypes.CDLL(name)
    for function, (result, *arguments) in signatures.items():
        getattr(library, function).restype = result
        getattr(library, function).argtypes = arguments
    return library


def _load_libraries() -> tuple[ctypes.CDLL, ctypes.CDLL, ctypes.CDLL]:
    display, window, gc = c_void_p, Window, c_void_p
    x11 = _load("libX11.so.6", {
        "XOpenDisplay": (display, c_char_p),
        "XCloseDisplay": (c_int, display),
        "XSetErrorHandler": (c_void_p, ErrorHandler),
        "XSetIOErrorHandler": (c_void_p, LossHandler),
        "XSetIOErrorExitHandler": (None, display, ExitHandler, c_void_p),
        "XDefaultScreen": (c_int, display),
        "XDefaultRootWindow": (window, display),
        "XMatchVisualInfo": (c_int, display, c_int, c_int, c_int, POINTER(XVisualInfo)),
        "XCreateColormap": (c_ulong, display, window, c_void_p, c_int),
        "XCreateWindow": (
            window, display, window, c_int, c_int, c_uint, c_uint, c_uint, c_int, c_uint,
            c_void_p, c_ulong, POINTER(XSetWindowAttributes),
        ),
        "XCreateGC": (gc, display, window, c_ulong, c_void_p),
        "XInternAtom": (Atom, display, c_char_p, c_int),
        "XChangeProperty": (
            c_int, display, window, Atom, Atom, c_int, c_int, c_void_p, c_int,
        ),
        "XGetWindowProperty": (
            c_int, display, window, Atom, c_long, c_long, c_int, Atom, POINTER(Atom),
            POINTER(c_int), POINTER(c_ulong), POINTER(c_ulong), POINTER(c_void_p),
        ),
        "XStoreName": (c_int, display, window, c_char_p),
        "XGetDefault": (c_char_p, display, c_char_p, c_char_p),
        "XGetGeometry": (
            c_int, display, window, POINTER(Window), POINTER(c_int), POINTER(c_int),
            POINTER(c_uint), POINTER(c_uint), POINTER(c_uint), POINTER(c_uint),
        ),
        "XTranslateCoordinates": (
            c_int, display, window, window, c_int, c_int, POINTER(c_int), POINTER(c_int),
            POINTER(Window),
        ),
        "XMoveResizeWindow": (c_int, display, window, c_int, c_int, c_uint, c_uint),
        "XMapRaised": (c_int, display, window),
        "XUnmapWindow": (c_int, display, window),
        "XCreateImage": (
            c_void_p, display, c_void_p, c_uint, c_int, c_int, c_void_p, c_uint, c_uint,
            c_int, c_int,
        ),
        "XPutImage": (
            c_int, display, window, gc, c_void_p, c_int, c_int, c_int, c_int, c_uint, c_uint,
        ),
        "XFree": (c_int, c_void_p),
        "XSync": (c_int, display, c_int),
    })
    fixes = _load("libXfixes.so.3", {
        "XFixesCreateRegion": (c_ulong, display, c_void_p, c_int),
        "XFixesSetWindowShapeRegion": (
            None, display, window, c_int, c_int, c_int, c_ulong,
        ),
        "XFixesDestroyRegion": (None, display, c_ulong),
    })
    randr = _load("libXrandr.so.2", {
        "XRRGetMonitors": (POINTER(XRRMonitorInfo), display, window, c_int, POINTER(c_int)),
        "XRRFreeMonitors": (None, POINTER(XRRMonitorInfo)),
    })
    return x11, fixes, randr


class Area(tuple):
    """Left, top, right and bottom of a part of the desktop."""

    def holds(self, x: float, y: float) -> bool:
        return self[0] <= x < self[2] and self[1] <= y < self[3]


def place(
    layout: geo.Layout, scale: float, screen: Area, work: Area | None
) -> tuple[int, int, int, int]:
    """Bottom centre of a screen, above the panel: x, y, width and height.

    work is what the panels of all screens leave free, if the desktop tells.
    """
    width, height = round(layout.width * scale), round(layout.height * scale)
    bottom = screen[3] - round(PANEL_HEIGHT * scale)
    if work is not None:
        # A panel of another screen could be anywhere, so only believe what fits.
        bottom = work[3] if screen[1] + height < work[3] <= screen[3] else screen[3]
    x = (screen[0] + screen[2] - width) // 2
    return x, bottom - height - round(geo.SCREEN_MARGIN * scale), width, height


def draw(frame: Frame, scale: float) -> np.ndarray:
    """The picture as X wants it: blue, green, red and alpha, already multiplied."""
    size = round(frame.layout.width * scale), round(frame.layout.height * scale)
    factor = scale * SUPERSAMPLE
    large = Image.new("RGBA", (size[0] * SUPERSAMPLE, size[1] * SUPERSAMPLE))
    pen = ImageDraw.Draw(large)
    # Pillow includes the last pixel, hence every -1.
    pen.rounded_rectangle(
        (0, 0, large.width - 1, large.height - 1),
        radius=frame.layout.corner_radius * factor, fill=(*geo.BACKGROUND, 255),
    )
    for bar in frame.bars:
        # Round sizes, not edges, so that all bars come out equally wide.
        width = round(bar.width * factor)
        height = max(width, round((bar.bottom - bar.top) * factor))
        x = round(bar.x * factor - width / 2)
        y = round((bar.top + bar.bottom) / 2 * factor - height / 2)
        pen.rounded_rectangle(
            (x, y, x + width - 1, y + height - 1), radius=width / 2, fill=(*bar.colour, 255)
        )
    small = large.resize(size, Image.Resampling.BOX)
    pixels = np.asarray(small, dtype=np.float32)[..., [2, 1, 0, 3]]
    alpha = pixels[..., 3:] / 255 * frame.opacity
    return np.concatenate((pixels[..., :3] * alpha, 255 * alpha), axis=2).round().astype(np.uint8)


class LinuxHud:
    def __init__(self, link: HudLink):
        self._animation = Animation(link)
        self._visible = False
        self._session = 0
        self._image = None
        self._pixels = np.zeros((0, 0, 4), np.uint8)
        self._lost = False
        self._display = None
        if not os.environ.get("DISPLAY"):
            raise NoHudError("The HUD needs X11 or XWayland")
        try:
            self._x, self._fixes, self._randr = _load_libraries()
        except (OSError, AttributeError) as exc:
            raise NoHudError(f"The HUD cannot be shown ({exc})") from exc
        self._display = self._x.XOpenDisplay(None)
        if not self._display:
            raise NoHudError("The HUD found no X11 display")
        # Xlib would end the whole app on any error. When the display is gone, even both of
        # the last two would. Keep these references: Xlib does not.
        self._on_error = ErrorHandler(self._log_error)
        self._on_loss = LossHandler(self._note_loss)
        self._on_exit = ExitHandler(lambda _display, _data: None)
        self._x.XSetErrorHandler(self._on_error)
        self._x.XSetIOErrorHandler(self._on_loss)
        self._x.XSetIOErrorExitHandler(self._display, self._on_exit, None)
        try:
            self._create_window()
        except Exception:
            self.close()
            raise

    def _log_error(self, _display, event) -> int:
        error = event.contents
        log.warning("X11 error %d in request %d", error.error_code, error.request_code)
        return 0

    def _note_loss(self, _display) -> int:
        self._lost = True
        return 0

    def _create_window(self) -> None:
        x, display = self._x, self._display
        self._root = x.XDefaultRootWindow(display)
        found = XVisualInfo()
        if not x.XMatchVisualInfo(
            display, x.XDefaultScreen(display), 32, TRUE_COLOR, byref(found)
        ):
            raise NoHudError("The HUD needs a display with transparency")
        self._visual = found.visual
        attributes = XSetWindowAttributes(
            # The desktop then neither moves it nor gives it the focus.
            override_redirect=1,
            colormap=x.XCreateColormap(display, self._root, found.visual, 0),
        )
        self._window = x.XCreateWindow(
            display, self._root, 0, 0, 1, 1, 0, 32, INPUT_OUTPUT, found.visual,
            CW_BACK_PIXEL | CW_BORDER_PIXEL | CW_OVERRIDE_REDIRECT | CW_COLORMAP,
            byref(attributes),
        )
        x.XStoreName(display, self._window, b"Kurakani HUD")
        kind = Atom(self._atom("_NET_WM_WINDOW_TYPE_NOTIFICATION"))
        x.XChangeProperty(
            display, self._window, self._atom("_NET_WM_WINDOW_TYPE"), XA_ATOM, 32,
            PROP_MODE_REPLACE, byref(kind), 1,
        )
        nothing = self._fixes.XFixesCreateRegion(display, None, 0)
        self._fixes.XFixesSetWindowShapeRegion(
            display, self._window, SHAPE_INPUT, 0, 0, nothing
        )
        self._fixes.XFixesDestroyRegion(display, nothing)
        self._gc = x.XCreateGC(display, self._window, 0, None)
        dpi = x.XGetDefault(display, b"Xft", b"dpi")
        try:
            self._scale = min(max(float(dpi or 96) / 96, 1.0), 4.0)
        except ValueError:
            self._scale = 1.0
        x.XSync(display, 0)

    def _atom(self, name: str) -> int:
        return self._x.XInternAtom(self._display, name.encode(), 0)

    # Main loop.

    def run(self, should_stop: Callable[[], bool]) -> None:
        next_tick = time.perf_counter()
        while not should_stop():
            self._update()
            if self._lost:
                raise ConnectionError("The X11 display is gone")
            now = time.perf_counter()
            if self._visible:
                next_tick = max(next_tick + 1 / geo.FPS, now)
                time.sleep(next_tick - now)
            else:
                next_tick = now
                time.sleep(IDLE_POLL)

    def close(self) -> None:
        display, self._display = self._display, None
        if display is not None:
            self._free_image()
            self._x.XCloseDisplay(display)

    def _update(self) -> None:
        frame = self._animation.frame(time.perf_counter())
        if frame is None:
            if self._visible:
                self._x.XUnmapWindow(self._display, self._window)
                self._x.XSync(self._display, 0)
                self._visible = False
            return
        if frame.session != self._session:
            self._session = frame.session
            x, y, width, height = place(
                frame.layout, self._scale, self._active_screen(), self._work_area()
            )
            self._x.XMoveResizeWindow(self._display, self._window, x, y, width, height)
            self._x.XMapRaised(self._display, self._window)
            self._visible = True
        self._show(draw(frame, self._scale))

    def _show(self, pixels: np.ndarray) -> None:
        height, width = pixels.shape[:2]
        if pixels.shape != self._pixels.shape:
            self._free_image()
            self._pixels = np.zeros(pixels.shape, np.uint8)  # row by row, as X reads it
            self._image = self._x.XCreateImage(
                self._display, self._visual, 32, Z_PIXMAP, 0, self._pixels.ctypes.data,
                width, height, 32, 4 * width,
            )
        self._pixels[:] = pixels
        self._x.XPutImage(
            self._display, self._window, self._gc, self._image, 0, 0, 0, 0, width, height
        )
        self._x.XSync(self._display, 0)

    def _free_image(self) -> None:
        if self._image is not None:
            self._x.XFree(self._image)  # not the pixels, which belong to numpy
            self._image = None

    # Where to show it.

    def _active_screen(self) -> Area:
        """The screen with the active window. Wayland hides that one, unless it is an
        X11 window, so there it often is the main screen."""
        count = c_int()
        monitors = self._randr.XRRGetMonitors(self._display, self._root, 1, byref(count))
        screens = []
        for i in range(count.value if monitors else 0):
            m = monitors[i]
            screens.append((not m.primary, Area((m.x, m.y, m.x + m.width, m.y + m.height))))
        if monitors:
            self._randr.XRRFreeMonitors(monitors)
        if not screens:
            _, _, width, height = self._geometry(self._root) or (0, 0, 1920, 1080)
            return Area((0, 0, width, height))
        screens.sort(key=lambda screen: screen[0])
        active = self._numbers(self._root, "_NET_ACTIVE_WINDOW")
        if len(screens) > 1 and active and active[0]:
            box = self._geometry(active[0])
            if box is not None:
                for _, screen in screens:
                    if screen.holds(box[0] + box[2] / 2, box[1] + box[3] / 2):
                        return screen
        return screens[0][1]

    def _work_area(self) -> Area | None:
        numbers = self._numbers(self._root, "_NET_WORKAREA")
        if len(numbers) < 4:
            return None
        x, y, width, height = numbers[:4]
        return Area((x, y, x + width, y + height))

    def _geometry(self, window: int) -> tuple[int, int, int, int] | None:
        root, child = Window(), Window()
        x, y = c_int(), c_int()
        width, height, border, depth = c_uint(), c_uint(), c_uint(), c_uint()
        if not self._x.XGetGeometry(
            self._display, window, byref(root), byref(x), byref(y), byref(width),
            byref(height), byref(border), byref(depth),
        ):
            return None  # just closed
        self._x.XTranslateCoordinates(
            self._display, window, self._root, 0, 0, byref(x), byref(y), byref(child)
        )
        return x.value, y.value, width.value, height.value

    def _numbers(self, window: int, name: str) -> list[int]:
        """A property that is a list of numbers. Empty if it is not there."""
        kind, form = Atom(), c_int()
        count, more = c_ulong(), c_ulong()
        data = c_void_p()
        failed = self._x.XGetWindowProperty(
            self._display, window, self._atom(name), 0, 64, 0, ANY_TYPE, byref(kind),
            byref(form), byref(count), byref(more), byref(data),
        )
        if failed or not data:
            return []
        try:
            if form.value != 32:
                return []
            return list(ctypes.cast(data, POINTER(c_ulong))[:count.value])
        finally:
            self._x.XFree(data)
