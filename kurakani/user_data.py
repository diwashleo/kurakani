"""Deletes everything Kurakani has stored for this user. The uninstaller asks first."""

import contextlib
import logging
import shutil

from . import cleanup, scribe
from .config import CONFIG_PATH, LOG_PATH, MODEL_DIR, STATE_PATH
from .stats import STATS_PATH

log = logging.getLogger(__name__)


def delete_user_data() -> int:
    """Returns an exit code. Only touches files that Kurakani creates."""
    failed = False
    try:
        cleanup.delete_groq_key()
    except Exception as exc:
        log.error("Could not delete the Groq key: %s", exc)
        failed = True

    try:
        scribe.delete_key()
    except Exception as exc:
        log.error("Could not delete the ElevenLabs key: %s", exc)
        failed = True

    files = [
        CONFIG_PATH, CONFIG_PATH.with_suffix(".tmp"),
        STATS_PATH, STATS_PATH.with_suffix(".tmp"),
        STATE_PATH, STATE_PATH.with_suffix(".tmp"),
        LOG_PATH.with_name("running.lock"),
        *LOG_PATH.parent.glob(f"{LOG_PATH.name}*"),
    ]
    for file in files:
        try:
            file.unlink(missing_ok=True)
        except OSError as exc:
            log.error("Could not delete %s: %s", file, exc)
            failed = True
    if MODEL_DIR.exists():
        try:
            shutil.rmtree(MODEL_DIR)
        except OSError as exc:
            log.error("Could not delete %s: %s", MODEL_DIR, exc)
            failed = True

    # Only if they are empty now, so that nothing else can get lost.
    for folder in (MODEL_DIR.parent, LOG_PATH.parent, CONFIG_PATH.parent):
        with contextlib.suppress(OSError):
            folder.rmdir()
    return 1 if failed else 0
