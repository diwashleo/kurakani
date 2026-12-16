"""Counts the pasted words. Only the numbers are kept, never the text."""

import datetime
import json
import logging
import threading
from pathlib import Path

from .config import CONFIG_PATH, write_data

log = logging.getLogger(__name__)

STATS_PATH = CONFIG_PATH.with_name("stats.json")


def _today() -> str:
    return datetime.date.today().isoformat()


class WordCount:
    def __init__(self, path: Path = STATS_PATH):
        self._path = path
        self._lock = threading.Lock()
        self._day, self._today, self._total = _today(), 0, 0
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            day, today, total = str(data["day"]), int(data["today"]), int(data["total"])
            self._day, self._today, self._total = day, today, total
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.warning("Cannot read the word count, starting from zero: %s", exc)

    def add(self, text: str) -> None:
        words = len(text.split())
        with self._lock:
            if self._day != _today():
                self._day, self._today = _today(), 0
            self._today += words
            self._total += words
            data = {"day": self._day, "today": self._today, "total": self._total}
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            write_data(self._path, data)
        except OSError as exc:
            log.warning("Cannot save the word count: %s", exc)

    def counts(self) -> tuple[int, int]:
        """Words today, and in total."""
        with self._lock:
            return (self._today if self._day == _today() else 0), self._total
