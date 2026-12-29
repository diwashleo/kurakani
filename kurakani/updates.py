"""Looks for a newer version of Kurakani on GitHub, at startup and once a day.

Nothing is downloaded or installed. A newer version is only shown in the menu of
the icon, with one notification for each version. The request carries no
information about the user, and a failed check is only logged.
"""

import logging
import re
import sys
import threading
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from . import __version__
from .config import read_state, update_state

log = logging.getLogger(__name__)

LATEST_URL = "https://api.github.com/repos/diwashleo/kurakani/releases/latest"
RELEASES_PAGE = "https://github.com/diwashleo/kurakani/releases/"
SECONDS = 10  # for the whole request
DAY = 24 * 60 * 60
FIRST_WAIT = 10  # after startup, so the icon is there for the notification
# The kind of file a release needs to be of use on this system.
INSTALLER = {"darwin": ".dmg", "linux": ".deb"}.get(sys.platform, ".exe")

_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-beta\.(\d+))?")


class Release(NamedTuple):
    version: str  # without the "v"
    page: str


def version_key(text: str) -> tuple[int, ...] | None:
    """For comparing versions. A beta comes before the version itself."""
    match = _VERSION.fullmatch(text.strip())
    if match is None:
        return None
    major, minor, patch, beta = match.groups()
    final = (1, 0) if beta is None else (0, int(beta))
    return (int(major), int(minor), int(patch), *final)


def newer_release(data, current: str | None = None) -> Release | None:
    """The release GitHub describes, if it is newer and has an installer for here.

    Pre-releases are skipped, though GitHub never gives them as the latest.
    """
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = data.get("tag_name")
    found = version_key(tag) if isinstance(tag, str) else None
    mine = version_key(current or __version__)
    if found is None or mine is None or found <= mine:
        return None
    assets = data.get("assets")
    names = [a.get("name") for a in assets if isinstance(a, dict)] if isinstance(
        assets, list
    ) else []
    if not any(isinstance(n, str) and n.lower().endswith(INSTALLER) for n in names):
        return None  # for example a Windows release, seen from a Mac
    version = tag.strip().removeprefix("v")
    page = data.get("html_url")
    # Only ever open a page of Kurakani's own releases.
    if not isinstance(page, str) or not page.startswith(RELEASES_PAGE):
        page = RELEASES_PAGE + "latest"
    return Release(version, page)


def _no_credentials(request):
    # Given as the authentication, so that requests does not look in ~/.netrc.
    return request


def fetch() -> object:
    """What GitHub says about the latest release. Raises on any failure."""
    import requests

    response = requests.get(
        LATEST_URL,
        # Only what GitHub needs: no version, system or user details.
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Kurakani"},
        auth=_no_credentials,
        timeout=SECONDS,
        allow_redirects=False,
    )
    response.raise_for_status()
    return response.json()


def open_page(release: Release) -> None:
    webbrowser.open(release.page)


def message(release: Release) -> str:
    where = "menu bar icon" if sys.platform == "darwin" else "tray icon"
    return (
        f"Kurakani {release.version} is out. Click the {where} and choose "
        f'"Update available" to get it.'
    )


class Checker:
    """Checks on its own thread. on_found gets every newer release it finds, and
    whether this is the first time it is found, which deserves a notification."""

    def __init__(
        self,
        is_on: Callable[[], bool],
        on_found: Callable[[Release, bool], None],
        state_path: Path | None = None,
        get: Callable[[], object] = fetch,
        first_wait: float = FIRST_WAIT,
    ):
        self._is_on = is_on
        self._on_found = on_found
        self._state_path = state_path
        self._get = get
        self._first_wait = first_wait
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="updates", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def setting_changed(self) -> None:
        """Checks at once if the setting was turned on."""
        self._wake.set()

    def _run(self) -> None:
        if self._stop.wait(self._first_wait):
            return
        while not self._stop.is_set():
            if self._is_on():
                self.check()
            self._wake.wait(DAY)
            self._wake.clear()

    def check(self) -> Release | None:
        try:
            release = newer_release(self._get())
        except Exception as exc:
            # No internet, GitHub down or slow: try again tomorrow, quietly.
            log.info("Could not check for a new version: %s", exc)
            return None
        if release is None:
            log.info("Kurakani %s is the latest version", __version__)
            return None
        log.info("Kurakani %s is available at %s", release.version, release.page)
        first = read_state(self._state_path).get("update_told") != release.version
        if first:
            try:
                update_state(
                    lambda data: data.update(update_told=release.version),
                    self._state_path,
                )
            except OSError as exc:
                log.warning("Could not remember the new version: %s", exc)
        try:
            self._on_found(release, first)
        except Exception:
            log.exception("Could not show the new version")
        return release
