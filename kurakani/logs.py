"""Logging to the console and to a rotating file.

Dictated text may appear in the console, but never in the file. Log calls that
contain it say so:

    log.info("Text: %s", text, extra=CONSOLE_ONLY)
    log.warning("Failed: %s", detail, extra={"file_text": "Failed"})
"""

import copy
import logging
import logging.handlers
import os
import queue
import sys
import threading
from collections import deque
from pathlib import Path

CONSOLE_ONLY = {"file_text": None}

MAX_BYTES = 1_000_000
OLD_FILES = 3

# As a second safety net, recent dictations are also blanked out wherever they
# might turn up unexpectedly, such as in the message of an exception.
_recent_texts: deque[str] = deque(maxlen=20)
_SHORTEST_HIDDEN = 4  # blanking out shorter ones would garble the log


def hide_in_file(text: str) -> None:
    if len(text) >= _SHORTEST_HIDDEN:
        _recent_texts.append(text)


class _FileFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        file_text = getattr(record, "file_text", None)
        if file_text is not None:
            record = copy.copy(record)
            record.msg, record.args = file_text, None
            record.exc_info = record.exc_text = None
        line = super().format(record)
        # The longest first, because one may contain another.
        for text in sorted(_recent_texts, key=len, reverse=True):
            line = line.replace(text, "[dictated text]")
        return line


def _allowed_in_file(record: logging.LogRecord) -> bool:
    return getattr(record, "file_text", "") is not None


def ensure_streams() -> bool:
    """Make printing safe. Returns whether there is a console.

    Without a console, sys.stdout and sys.stderr are None, which breaks every
    library that prints or draws a progress bar.
    """
    has_console = sys.stdout is not None
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        # There it is never None. Dictated text must not end up in a system log.
        has_console = has_console and sys.stdout.isatty()
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
        else:
            stream.reconfigure(errors="replace")
    return has_console


def start_logging(
    path: Path, has_console: bool
) -> logging.handlers.QueueListener:
    """Write the log from a separate thread.

    Selecting text in a Windows console blocks writes to it. If the keyboard
    hook wrote there directly, that would freeze typing in every app.
    """
    handlers: list[logging.Handler] = []
    if has_console:
        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(
            logging.Formatter(
                "%(asctime)s.%(msecs)03d %(levelname)-7s %(message)s", "%H:%M:%S"
            )
        )
        handlers.append(console)
    file_error = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        file = logging.handlers.RotatingFileHandler(
            path, maxBytes=MAX_BYTES, backupCount=OLD_FILES, encoding="utf-8",
            errors="replace",
        )
        file.setFormatter(
            _FileFormatter("%(asctime)s %(levelname)-7s [%(threadName)s] %(message)s")
        )
        file.addFilter(_allowed_in_file)
        handlers.append(file)
    except OSError as exc:
        file_error = exc

    records: queue.SimpleQueue = queue.SimpleQueue()
    inlet = logging.handlers.QueueHandler(records)
    listener = logging.handlers.QueueListener(records, *handlers)
    listener.start()

    ours = logging.getLogger("kurakani")
    ours.setLevel(logging.INFO)
    ours.propagate = False
    ours.addHandler(inlet)
    # Problems that the libraries report themselves.
    logging.getLogger().addHandler(inlet)

    _log_uncaught_errors(ours)
    if file_error is not None:
        ours.warning("There will be no log file: %s", file_error)
    return listener


def _log_uncaught_errors(log: logging.Logger) -> None:
    def in_main_thread(kind, error, trace) -> None:
        if issubclass(kind, KeyboardInterrupt):
            sys.__excepthook__(kind, error, trace)
        else:
            log.critical("Unexpected error", exc_info=(kind, error, trace))

    def in_thread(args) -> None:
        if args.exc_type is not SystemExit:
            log.critical(
                "Unexpected error in thread %s", args.thread.name if args.thread else "?",
                exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
            )

    sys.excepthook = in_main_thread
    threading.excepthook = in_thread
