"""The icon in the system tray (Windows) or menu bar (macOS, untested).

On Windows the icon runs on its own threads. On macOS it lives on the main
thread, inside the event loop of the HUD. Menu actions are never carried out
here: they are handed to a function that passes them to the UI thread.
"""

import ctypes
import enum
import io
import itertools
import logging
import queue
import sys
import threading
import time
from collections.abc import Callable
from typing import NamedTuple

from PIL import Image, ImageDraw

from . import hud_geometry as geo
from .desktop import APP_TITLE

log = logging.getLogger(__name__)

Action = Callable[[], None]


class Look(enum.Enum):
    IDLE = "idle"
    RECORDING = "recording"
    PROCESSING = "processing"
    MUTED = "muted"


class Status(NamedTuple):
    look: Look
    text: str
    muted: bool


# --- Drawing --------------------------------------------------------------------

_SUPERSAMPLE = 8
_GREY = (0x8C, 0x8A, 0x86)
# Bar heights as a share of the icon. None is a dot.
_BARS = {
    Look.IDLE: ((0.38, 0.75, 0.5, 0.25), geo.BAR),
    Look.RECORDING: ((0.5, 0.88, 0.75, 0.5), geo.NEWEST_BAR),
    Look.PROCESSING: ((None, None, None, None), geo.BAR),
    Look.MUTED: ((0.38, 0.75, 0.5, 0.25), _GREY),
}


def draw_icon(look: Look, size: int) -> Image.Image:
    """Bars on a dark tile, like the HUD, so it shows on any taskbar colour.

    Bars start and end on whole pixels. Otherwise they would blur at 16 pixels.
    """
    heights, colour = _BARS[look]
    margin = max(1, round(size / 16))
    width = max(2, int(size * 0.14 + 0.5))
    gap = max(1, (size - 2 * margin - len(heights) * width) // (len(heights) - 1))
    left = (size - len(heights) * width - (len(heights) - 1) * gap) // 2

    s = _SUPERSAMPLE
    image = Image.new("RGBA", (size * s, size * s), (*geo.BACKGROUND, 0))
    draw = ImageDraw.Draw(image)
    # Pillow includes the last pixel, hence the -1.
    draw.rounded_rectangle(
        (0, 0, size * s - 1, size * s - 1), radius=size * s * 0.22,
        fill=(*geo.BACKGROUND, 255),
    )
    for i, share in enumerate(heights):
        height = width if share is None else max(width, round(size * share))
        x, y = left + i * (width + gap), (size - height) // 2
        draw.rounded_rectangle(
            (x * s, y * s, (x + width) * s - 1, (y + height) * s - 1),
            radius=width * s / 2, fill=(*colour, 255),
        )
    if look is Look.MUTED:
        near, far = size * s * 0.16, size * s * 0.84
        for line_width, line_colour in ((0.28, geo.BACKGROUND), (0.13, geo.NEWEST_BAR)):
            draw.line(
                (near, far, far, near), fill=(*line_colour, 255),
                width=round(size * s * line_width),
            )
    return image.resize((size, size), Image.Resampling.BOX)


# --- The icon -------------------------------------------------------------------

_MAX_MESSAGE = 250  # Windows allows 255 characters
_MAX_TITLE = 120  # and 127 for the text shown on hover
_STOP = object()


class Tray:
    def __init__(
        self,
        get_status: Callable[[], Status],
        post: Callable[[Action], None],  # runs an action on the UI thread
        toggle_mute: Action,
        open_settings: Action,
        quit_app: Action,
        on_crash: Action,
    ):
        self._get_status = get_status
        self._on_crash = on_crash
        self._shown: Status | None = None
        self._stopping = False
        # None asks for a refresh, a string is a message to show.
        self._updates: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None

        import pystray

        self._menu = pystray.Menu(
            pystray.MenuItem(lambda _: self._get_status().text, None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Mute", lambda: post(toggle_mute),
                checked=lambda _: self._get_status().muted,
            ),
            pystray.MenuItem(
                "Open settings", lambda: post(open_settings), default=True
            ),
            pystray.MenuItem("Quit", lambda: post(quit_app)),
        )
        if sys.platform == "win32":
            make_icon = _windows_icon_class(lambda: post(open_settings))
            options = {}
        else:
            from AppKit import NSApplication

            make_icon = pystray.Icon
            options = {"darwin_nsapplication": NSApplication.sharedApplication()}
        status = get_status()
        self._icon = make_icon(
            "kurakani", self._picture(status), self._title(status), self._menu, **options
        )

    def start(self) -> None:
        """On macOS, call this on the main thread, before its event loop runs."""
        if sys.platform == "win32":
            self._thread = threading.Thread(
                target=self._run_on_windows, name="tray", daemon=True
            )
            self._thread.start()
        else:
            self._icon.run_detached(setup=lambda _: self._work())

    def stop(self) -> None:
        self._stopping = True
        self._updates.put(_STOP)
        self._icon.stop()
        if self._thread is not None:
            # Wait, or a dead icon stays in the tray until the mouse touches it.
            self._thread.join(timeout=3)

    # Any thread. These return at once.

    def refresh(self) -> None:
        self._updates.put(None)

    def notify(self, message: str) -> None:
        self._updates.put(message)

    # The threads of the icon.

    def _run_on_windows(self) -> None:
        try:
            self._icon.run(setup=lambda _: self._work())
        except Exception:
            log.exception("The tray icon failed")
        if not self._stopping:
            log.error("The tray icon stopped unexpectedly")
            self._on_crash()

    def _work(self) -> None:
        """Carry out updates, away from any thread that must not wait."""
        for attempt in itertools.count():
            try:
                self._icon.visible = True
                break
            except OSError as exc:
                # Right after signing in, the taskbar may not exist yet.
                if attempt == 0:
                    log.warning("%s. Still trying", exc)
                time.sleep(1)
            if self._stopping:
                return
        while (update := self._updates.get()) is not _STOP:
            if sys.platform == "win32":
                self._apply(update)
            else:
                from PyObjCTools import AppHelper

                AppHelper.callAfter(self._apply, update)

    def _apply(self, update: str | None) -> None:
        try:
            if update is not None:
                self._icon.notify(update[:_MAX_MESSAGE], APP_TITLE)
                return
            status = self._get_status()
            before, self._shown = self._shown, status
            if before is None or before.look is not status.look:
                self._icon.icon = self._picture(status)
            if before is None or before.text != status.text:
                self._icon.title = self._title(status)
            if sys.platform != "win32" and before != status:
                self._icon.update_menu()  # Windows does this when it opens
        except Exception:
            log.exception("The tray icon could not be updated")

    @staticmethod
    def _picture(status: Status) -> Image.Image:
        return draw_icon(status.look, _icon_size())

    @staticmethod
    def _title(status: Status) -> str:
        return f"{APP_TITLE}: {status.text}"[:_MAX_TITLE]


def _icon_size() -> int:
    if sys.platform == "win32":
        small_icon_width = 49
        return ctypes.WinDLL("user32").GetSystemMetrics(small_icon_width) or 16
    return 44  # for a menu bar of 22 points on a Retina screen


def _windows_icon_class(on_double_click: Action) -> type:
    """pystray's icon with some changes that it has no options for.

    Relies on internals of pystray 0.19.5, so its version is pinned.
    """
    import pystray
    from pystray._util import win32

    WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP = 0x0202, 0x0203, 0x0205

    class WindowsIcon(pystray.Icon):
        def _on_notify(self, wparam, lparam):
            if lparam == WM_LBUTTONDBLCLK:
                on_double_click()
            elif lparam == WM_RBUTTONUP:
                # Rebuilt only now. Doing it on every status change could take
                # the menu away while it is open.
                self.update_menu()
                super()._on_notify(wparam, lparam)
            elif lparam != WM_LBUTTONUP:  # a single click does nothing
                super()._on_notify(wparam, lparam)

        def _show(self):
            super()._show()
            # pystray ignores failures. Changing an icon fails if there is none.
            if not win32.Shell_NotifyIcon(
                win32.NIM_MODIFY,
                win32.NOTIFYICONDATAW(
                    cbSize=ctypes.sizeof(win32.NOTIFYICONDATAW),
                    hWnd=self._hwnd, hID=id(self), uFlags=win32.NIF_TIP,
                    szTip=self.title,
                ),
            ):
                raise OSError("Windows did not accept the tray icon")

        def _assert_icon_handle(self):
            # pystray always loads 32 pixels, which Windows then shrinks badly.
            if not self._icon_handle:
                self._icon_handle = _icon_handle(self.icon)

    return WindowsIcon


def _icon_handle(image: Image.Image) -> int:
    png = io.BytesIO()
    image.save(png, "PNG")
    data = png.getvalue()
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    create = user32.CreateIconFromResourceEx
    create.restype = ctypes.c_void_p
    create.argtypes = [
        ctypes.c_char_p, ctypes.c_uint, ctypes.c_int, ctypes.c_uint,
        ctypes.c_int, ctypes.c_int, ctypes.c_uint,
    ]
    icon_format = 0x00030000
    handle = create(data, len(data), True, icon_format, image.width, image.height, 0)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle
