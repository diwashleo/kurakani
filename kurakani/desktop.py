"""Small things that need the operating system: messages, editor, single copy."""

import configparser
import contextlib
import ctypes
import logging
import os
import re
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from .config import DATA_DIR

log = logging.getLogger(__name__)

APP_TITLE = "Kurakani"
COMPUTER = "Mac" if sys.platform == "darwin" else "PC"  # in texts for the user
# Local: one copy for each signed-in user. Tests of the built app set the variable,
# so that they do not get in the way of a copy that is in use. installer/kurakani.iss
# uses the same names.
_COPY = os.environ.get("KURAKANI_TEST_COPY", "")
_MUTEX_NAME = f"Local\\KurakaniDictation{_COPY}"
_QUIT_EVENT_NAME = f"Local\\KurakaniQuit{_COPY}"

PROJECT = Path(__file__).resolve().parent.parent
LAUNCHER = PROJECT / "start_kurakani.pyw"

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Where Task Manager remembers which of those it switched off.
_APPROVED_KEY = (
    r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
)
BUNDLE_ID = "io.github.diwashleo.kurakani"  # installer/kurakani_mac.spec uses it too
_MAC_AGENT = Path.home() / f"Library/LaunchAgents/{BUNDLE_ID}.plist"
_AUTOSTART = (  # the same place for every Linux desktop
    Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    / "autostart/kurakani.desktop"
)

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
        if self._show is None:
            log.warning("%s", message)
        else:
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
    file = open(lock_file, "a+")  # not "w", which would erase the number in it
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        file.close()
        return False
    file.truncate(0)
    file.write(str(os.getpid()))  # for open_settings_of_running_copy()
    file.flush()
    _held = file
    return True


def open_settings_of_running_copy(lock_file: Path) -> bool:
    """Linux only, where not every desktop can show a tray icon to open them with.

    Returns whether the other copy was told. See on_open_settings_request().
    """
    return sys.platform == "linux" and _signal_running_copy(lock_file, signal.SIGUSR1)


def quit_running_copy(lock_file: Path) -> bool:
    """Linux only, for the app menu: a desktop without tray icons offers no other way.

    Only call it after claim_single_copy() has failed. Returns whether it was told.
    """
    return _signal_running_copy(lock_file, signal.SIGTERM)


def _signal_running_copy(lock_file: Path, number: int) -> bool:
    try:
        os.kill(int(lock_file.read_text()), number)
    except (OSError, ValueError):
        return False
    return True


def on_open_settings_request(action: Callable[[], None] | None) -> None:
    """Run the action when Kurakani is started once more. None ignores that.

    Must be called on the main thread, and before claim_single_copy(): without it, the
    request would end the process.
    """
    if sys.platform == "linux":
        signal.signal(signal.SIGUSR1, (lambda *_: action()) if action else signal.SIG_IGN)


def on_quit_request(action: Callable[[], None]) -> None:
    """Run the action when the installer asks for it. On a thread of its own.

    On Linux it is quit_running_copy() that asks, or the system before it shuts down.
    """
    if sys.platform == "linux":
        signal.signal(signal.SIGTERM, lambda *_: action())  # on the main thread
    if sys.platform != "win32":
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateEventW.restype = ctypes.c_void_p
    kernel32.CreateEventW.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p
    ]
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    event = kernel32.CreateEventW(None, False, False, _QUIT_EVENT_NAME)
    if not event:
        log.warning("The installer will not be able to close this copy")
        return

    def wait() -> None:
        forever = 0xFFFFFFFF
        if kernel32.WaitForSingleObject(event, forever) == 0:
            action()

    threading.Thread(target=wait, name="quit request", daemon=True).start()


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
    else:
        from .tray_linux import show_notification

        show_notification(text)


def ask(text: str, button: str) -> bool:
    """A message with a button for doing something. Blocks until it is answered.

    Returns whether that button was chosen.
    """
    if sys.platform == "win32":
        # Windows offers no buttons of our own, so the text asks a question.
        yes_no, question, set_foreground, topmost, yes = 0x4, 0x20, 0x10000, 0x40000, 6
        answer = ctypes.WinDLL("user32").MessageBoxW(
            None, ctypes.c_wchar_p(f"{text}\n\n{button} now?"),
            ctypes.c_wchar_p(APP_TITLE), yes_no | question | set_foreground | topmost,
        )
        return answer == yes
    if sys.platform == "darwin":
        script = (
            "on run argv\n"
            f'display alert "{APP_TITLE}" message (item 1 of argv) '
            'buttons {"Not now", item 2 of argv} default button 2\n'
            "return button returned of result\nend run"
        )
        done = subprocess.run(
            ["osascript", "-e", script, text, button], capture_output=True, text=True,
            check=False,
        )
        return done.stdout.strip() == button
    return False


def open_in_editor(path: Path) -> None:
    if sys.platform == "win32":
        subprocess.Popen(["notepad.exe", str(path)])
    elif sys.platform == "linux":
        subprocess.Popen(["xdg-open", str(path)])
    else:
        subprocess.Popen(["open", "-t", str(path)])


# --- The Mac app --------------------------------------------------------------------


def helper_command(module: str) -> list[str]:
    """Runs main() of one of our modules in a process of its own. Not on Windows."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--run", module]  # see installer/kurakani_exe.py
    project = str(Path(__file__).resolve().parent.parent)
    code = (
        f"import sys; sys.path.insert(0, {project!r}); "
        f"from {__package__} import {module}; sys.exit({module}.main())"
    )
    return [sys.executable, "-c", code]


def mac_bundle() -> Path | None:
    """Kurakani.app, if that is what is running."""
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve().parents[2]


def is_misplaced() -> bool:
    """Whether the Mac app was opened from the disk image or the downloads.

    macOS then runs a hidden copy at a changing place, so that permissions and
    start on login would be lost again.
    """
    bundle = mac_bundle()
    if bundle is None or _COPY:
        return False
    places = (Path("/Applications"), Path.home() / "Applications")
    return not any(place in bundle.parents for place in places)


def start_again_after_exit() -> None:
    bundle = mac_bundle()
    if bundle is not None:
        command = ["/usr/bin/open", "-n", str(bundle), "--args", *sys.argv[1:]]
    else:
        command = [*helper_command("main"), *sys.argv[1:]]
    wait = 'while kill -0 "$0" 2>/dev/null; do sleep 0.2; done; exec "$@"'
    subprocess.Popen(
        ["/bin/sh", "-c", wait, str(os.getpid()), *command], start_new_session=True
    )


def show_in_finder(path: Path) -> None:
    subprocess.Popen(["open", "-R", str(path)])


# --- Start on login, for the current user only ------------------------------------


def _login_command() -> list[str]:
    if getattr(sys, "frozen", False):  # Kurakani.exe or Kurakani.app
        return [sys.executable]
    if sys.platform == "win32":
        python = PROJECT / ".venv" / "Scripts" / "pythonw.exe"
    else:
        python = PROJECT / ".venv" / "bin" / "python"
    command = [str(python), str(LAUNCHER)]
    if sys.platform == "linux":
        # So that the launcher does not start a second process and end itself. Before
        # version 250, systemd then ends the second one too.
        command.append("--started-in-venv")
    return command


def _read_login_value(key_name: str):
    import winreg

    with contextlib.suppress(OSError):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            return winreg.QueryValueEx(key, APP_TITLE)[0]
    return None


def starts_on_login() -> bool:
    if DATA_DIR is not None:
        return False
    if sys.platform == "linux":
        return _reads_as_on(_AUTOSTART)
    if sys.platform != "win32":
        return _read_mac_agent() == _login_command()
    if _read_login_value(_RUN_KEY) != subprocess.list2cmdline(_login_command()):
        return False
    approved = _read_login_value(_APPROVED_KEY)
    switched_off = isinstance(approved, bytes) and approved and approved[0] % 2 == 1
    return not switched_off


def set_start_on_login(on: bool) -> None:
    """Raises OSError if it fails."""
    if DATA_DIR is not None:
        raise OSError("It is not available with --data-dir.")
    if sys.platform == "linux":
        _set_autostart(on)
        return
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


def update_login_start() -> None:
    """If login starts Kurakani from source, start the installed app instead."""
    if DATA_DIR is not None:
        return
    if sys.platform == "darwin":
        _update_mac_agent()
        return
    if sys.platform == "linux":
        _update_autostart()
        return
    if not _is_installed():
        return
    command = _read_login_value(_RUN_KEY)
    if not isinstance(command, str) or LAUNCHER.name not in command:
        return
    import winreg

    try:
        # Only this value, so it stays off if it was switched off in Task Manager.
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _RUN_KEY, access=winreg.KEY_SET_VALUE
        ) as key:
            command = subprocess.list2cmdline(_login_command())
            winreg.SetValueEx(key, APP_TITLE, 0, winreg.REG_SZ, command)
        log.info("Start on login now uses the installed app")
    except OSError as exc:
        log.warning("Could not update start on login: %s", exc)


def _is_installed() -> bool:
    """Whether this is the app that the Windows installer has put in place."""
    return getattr(sys, "frozen", False) and any(
        Path(sys.executable).parent.glob("unins*.exe")
    )


def _set_autostart(on: bool) -> None:
    if not on:
        _AUTOSTART.unlink(missing_ok=True)
        return
    if re.search(r"[%\\]", _login_command()[0]):
        # GLib and systemd then look for the program in the wrong place.
        raise OSError("It does not work while the name of a folder contains % or \\.")
    _AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    _AUTOSTART.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_TITLE}\n"
        "Comment=Hold a key and speak to type\n"
        f"Exec={_desktop_exec(_login_command())}\n"
        "Terminal=false\n",
        encoding="utf-8",
    )


def _update_autostart() -> None:
    if not getattr(sys, "frozen", False) or _reads_as_on(_AUTOSTART):
        return
    if not _reads_as_on(_AUTOSTART, any_command=True):
        return
    try:
        _set_autostart(True)
        log.info("Start on login now uses the installed app")
    except OSError as exc:
        log.warning("Could not update start on login: %s", exc)


def _desktop_exec(command: list[str]) -> str:
    """A command as the Exec line of a .desktop file, which has rules of its own."""

    def quote(argument: str) -> str:
        return '"' + re.sub(r'(["`$\\])', r"\\\1", argument).replace("%", "%%") + '"'

    # The file format then takes away one more level of backslashes.
    return " ".join(map(quote, command)).replace("\\", "\\\\")


def _reads_as_on(file: Path, any_command: bool = False) -> bool:
    """Tools for startup apps may switch an entry off instead of deleting it."""
    parser = configparser.RawConfigParser(strict=False)
    try:
        parser.read_string(file.read_text(encoding="utf-8"))
        entry = parser["Desktop Entry"]
    except (OSError, ValueError, KeyError, configparser.Error):
        return False
    return (
        (any_command or entry.get("Exec") == _desktop_exec(_login_command()))
        and entry.get("Hidden", "false").lower() != "true"
        and entry.get("X-GNOME-Autostart-enabled", "true").lower() != "false"
    )


def _set_mac_agent(on: bool) -> None:
    if not on:
        _MAC_AGENT.unlink(missing_ok=True)
        return
    import plistlib

    _MAC_AGENT.parent.mkdir(parents=True, exist_ok=True)
    agent = {
        "Label": BUNDLE_ID,
        "AssociatedBundleIdentifiers": BUNDLE_ID,
        "ProgramArguments": _login_command(),
        "ProcessType": "Interactive",  # or macOS would slow it down
        "LimitLoadToSessionType": "Aqua",
        "RunAtLoad": True,
    }
    _MAC_AGENT.write_bytes(plistlib.dumps(agent))


def _read_mac_agent() -> list[str] | None:
    import plistlib

    try:
        return plistlib.loads(_MAC_AGENT.read_bytes()).get("ProgramArguments")
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None


def _update_mac_agent() -> None:
    """If login starts an app that was moved, or the source, start this app."""
    if mac_bundle() is None or is_misplaced():
        return
    if _read_mac_agent() in (None, _login_command()):
        return
    try:
        _set_mac_agent(True)
        log.info("Start on login now uses this app")
    except OSError as exc:
        log.warning("Could not update start on login: %s", exc)
