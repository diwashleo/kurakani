"""Whether somebody else could be looking at the screen: it is locked, or of another user."""

import os
import subprocess
from pathlib import Path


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
