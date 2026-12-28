"""The hotkey on Linux, read from the keyboards themselves with evdev.

Not from the desktop: Wayland shows an app only the keys that are meant for it, and
not every desktop offers global shortcuts. The keyboards are only read, never grabbed,
so no key can be swallowed. That needs permission: see permissions.py.
"""

import logging
import os
import select
import subprocess
import threading
import time
from pathlib import Path

from evdev import InputDevice, ecodes

from . import permissions
from .hotkey_rules import HotkeyRules
from .keyboards_linux import NAMES, code_of, keyboards

log = logging.getLogger(__name__)

FIND_SECONDS = 2.0  # how often to look for keyboards that were plugged in
_UP, _DOWN = 0, 1  # 2 is a held key that repeats


def session_in_use() -> bool:
    """Whether the screen shows the session of this user, and is not locked.

    The keyboards also report what is typed on the lock screen and by other users.
    Not every desktop says that it is locked. If nobody knows, the answer is yes.
    """
    # Programs that the desktop starts at login do not get the number. Then "auto" is it.
    session = os.environ.get("XDG_SESSION_ID", "auto")
    try:
        answer = subprocess.run(
            ["loginctl", "show-session", session, "-p", "Id", "-p", "Active", "-p", "LockedHint"],
            capture_output=True, text=True, timeout=0.5,
        ).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return True
    if "Active=no" in answer or "LockedHint=yes" in answer:
        return False
    return not any(
        _locked_by_cosmic(line.removeprefix("Id=")) for line in answer if line.startswith("Id=")
    )


def _locked_by_cosmic(session: str) -> bool:
    """COSMIC does not set LockedHint. Its lock screen keeps this file while it is shown,
    so that it can come back after a crash: see src/locker.rs of cosmic-greeter."""
    folder = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(folder, f"cosmic-greeter-{session}.lock").exists()


class HotkeyListener(HotkeyRules):
    """The callbacks run on a thread of its own. A key is its key code."""

    def __init__(self, *arguments):
        super().__init__(*arguments)
        self._thread: threading.Thread | None = None
        self._stop_writer: int | None = None
        self._devices: dict[Path, InputDevice] = {}  # only for the thread

    def _set_hotkey(self, name: str) -> None:
        self._code = code_of(name)

    def _matches(self, key: int) -> bool:
        return key == self._code

    def _name(self, key: int) -> str | None:
        return NAMES.get(key)

    def start(self) -> None:
        """Does nothing while the permission is missing: see is_alive()."""
        self.stop()
        if not permissions.allowed("input_monitoring"):
            return
        stop_reader, self._stop_writer = os.pipe()
        self._thread = threading.Thread(
            target=self._run, args=(stop_reader,), name="hotkey", daemon=True
        )
        self._thread.start()

    def restart(self) -> None:
        """Start again after the listener thread died."""
        self.stop()
        self._up.set()
        self.start()

    def stop(self) -> None:
        thread, self._thread = self._thread, None
        writer, self._stop_writer = self._stop_writer, None
        if writer is not None:
            os.close(writer)  # which the thread notices
        if thread is not None:
            thread.join(timeout=3)

    def is_alive(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    # The thread.

    def _run(self, stop_reader: int) -> None:
        try:
            self._listen(stop_reader)
        except Exception:
            log.exception("The hotkey listener failed")
        finally:
            for device in self._devices.values():
                device.close()
            self._devices = {}
            os.close(stop_reader)

    def _listen(self, stop_reader: int) -> None:
        find_at = 0.0
        while True:
            now = time.monotonic()
            if now >= find_at:
                self._open_new_keyboards()
                find_at = now + FIND_SECONDS
            ready, _, _ = select.select(
                [stop_reader, *self._devices.values()], [], [], find_at - now
            )
            if stop_reader in ready:
                return
            for path, device in list(self._devices.items()):
                if device in ready:
                    self._read(path, device)

    def _open_new_keyboards(self) -> None:
        for path in keyboards():
            if path in self._devices:
                continue
            try:
                self._devices[path] = device = InputDevice(path, readonly=True)
            except OSError:
                continue  # not allowed, or not yet: it was plugged in just now
            log.info("Listening for the hotkey on %s", device.name)

    def _read(self, path: Path, device: InputDevice) -> None:
        try:
            for event in device.read():
                self._handle(event.type, event.code, event.value)
        except BlockingIOError:
            pass
        except OSError:
            log.info("A keyboard was unplugged: %s", device.name)
            del self._devices[path]
            device.close()
            self._notice_lost_release()

    def _handle(self, kind: int, code: int, value: int) -> None:
        if kind == ecodes.EV_KEY and code not in ecodes.BTN:  # no mouse buttons
            if value == _DOWN:
                if not self._matches(code) or session_in_use():
                    self._handle_press(code, False)
            elif value == _UP:
                self._handle_release(code, False)
        elif kind == ecodes.EV_SYN and code == ecodes.SYN_DROPPED:
            self._notice_lost_release()  # there were more events than Linux keeps

    def _notice_lost_release(self) -> None:
        """Without this, a dictation would go on for ever."""
        if not self._up.is_set() and not self._is_held():
            self._handle_release(self._code, False)

    def _is_held(self) -> bool:
        for device in self._devices.values():
            try:
                if self._code in device.active_keys():
                    return True
            except OSError:
                pass  # unplugged too, which _read() will notice
        return False
