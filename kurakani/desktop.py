"""Small things that need the operating system: messages, editor, single copy."""

import contextlib
import ctypes
import logging
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

APP_TITLE = "Kurakani"
_MUTEX_NAME = "Local\\KurakaniDictation"  # Local: one copy for each signed-in user

PROJECT = Path(__file__).resolve().parent.parent
LAUNCHER = PROJECT / "start_kurakani.pyw"

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Where Task Manager remembers which of those it switched off.
_APPROVED_KEY = (
    r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
)
_MAC_AGENT = Path.home() / "Library/LaunchAgents/kurakani.plist"

_held = None  # keeps the claim for as long as the process lives


class Notifier:
    """Tells the user about problems they need to fix, once for each problem.

    The same problem is only shown again after it was solved in between.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._known: set[str] = set()
        self._show: Callable[[str], None] | None = None

    def show_with(self, show: Callable[[str], None]) -> None:
        """Without this, problems are only logged."""
        self._show = show

    def report(self, problem: str, message: str) -> None:
        with self._lock:
            if problem in self._known:
                return
            self._known.add(problem)
        if self._show is not None:
            self._show(message)

    def solved(self, problem: str) -> None:
        with self._lock:
            self._known.discard(problem)


def claim_single_copy(lock_file: Path) -> bool:
    """Returns False if Kurakani is already running."""
    global _held
    if sys.platform == "win32":
        error_access_denied, error_already_exists = 5, 183
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        ctypes.set_last_error(0)
        handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
        error = ctypes.get_last_error()
        if error == error_already_exists:
            kernel32.CloseHandle(handle)
            return False
        if not handle and error == error_access_denied:
            return False  # the other copy runs as administrator
        _held = handle
        return True

    import fcntl

    lock_file.parent.mkdir(parents=True, exist_ok=True)
    file = open(lock_file, "w")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        file.close()
        return False
    _held = file
    return True


def show_message(text: str) -> None:
    """A message window. Blocks until it is closed."""
    if sys.platform == "win32":
        information, set_foreground, topmost = 0x40, 0x10000, 0x40000
        ctypes.WinDLL("user32").MessageBoxW(
            None, ctypes.c_wchar_p(text), ctypes.c_wchar_p(APP_TITLE),
            information | set_foreground | topmost,
        )
    elif sys.platform == "darwin":
        # As an argument, so that nothing in the text is read as a script.
        script = f'on run argv\ndisplay alert "{APP_TITLE}" message (item 1 of argv)\nend run'
        subprocess.run(["osascript", "-e", script, text], check=False)


def open_in_editor(path: Path) -> None:
    if sys.platform == "win32":
        subprocess.Popen(["notepad.exe", str(path)])
    else:
        subprocess.Popen(["open", "-t", str(path)])


# --- Start on login, for the current user only ------------------------------------


def _login_command() -> list[str]:
    if sys.platform == "win32":
        python = PROJECT / ".venv" / "Scripts" / "pythonw.exe"
    else:
        python = PROJECT / ".venv" / "bin" / "python"
    return [str(python), str(LAUNCHER)]


def starts_on_login() -> bool:
    if sys.platform != "win32":
        return _MAC_AGENT.exists()
    import winreg

    def read(key_name: str):
        with contextlib.suppress(OSError):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
                return winreg.QueryValueEx(key, APP_TITLE)[0]
        return None

    if read(_RUN_KEY) != subprocess.list2cmdline(_login_command()):
        return False
    approved = read(_APPROVED_KEY)
    switched_off = isinstance(approved, bytes) and approved and approved[0] % 2 == 1
    return not switched_off


def set_start_on_login(on: bool) -> None:
    """Raises OSError if it fails."""
    if sys.platform != "win32":
        _set_mac_agent(on)
        return
    import winreg

    user, access = winreg.HKEY_CURRENT_USER, winreg.KEY_SET_VALUE
    with winreg.CreateKeyEx(user, _RUN_KEY, access=access) as key:
        if on:
            command = subprocess.list2cmdline(_login_command())
            winreg.SetValueEx(key, APP_TITLE, 0, winreg.REG_SZ, command)
        else:
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteValue(key, APP_TITLE)
    with contextlib.suppress(FileNotFoundError):
        with winreg.OpenKey(user, _APPROVED_KEY, access=access) as key:
            winreg.DeleteValue(key, APP_TITLE)


def _set_mac_agent(on: bool) -> None:
    if not on:
        _MAC_AGENT.unlink(missing_ok=True)
        return
    import plistlib

    _MAC_AGENT.parent.mkdir(parents=True, exist_ok=True)
    agent = {
        "Label": "kurakani", "ProgramArguments": _login_command(), "RunAtLoad": True
    }
    _MAC_AGENT.write_bytes(plistlib.dumps(agent))
