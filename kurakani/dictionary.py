"""Personal dictionary: corrects words that the transcription gets wrong.

apply_dictionary(text, entries) does the matching. Dictionary keeps the entries
in step with the config file while the app runs. The remaining functions are the
commands that edit the list.
"""

import functools
import logging
import re
import unicodedata
from pathlib import Path
from typing import NamedTuple

from .config import CONFIG_PATH, ConfigError, load_config, read_data, write_data
from .english_letters import has_devanagari
from .logs import CONSOLE_ONLY

log = logging.getLogger(__name__)


# --- Matching -------------------------------------------------------------------


class Replacement(NamedTuple):
    before: str  # as it was in the text
    after: str


# Models also write the two Unicode hyphens.
_HYPHEN = "[-‐‑]"
_WORD_GAP = re.compile(rf"\s+|(?<=\S){_HYPHEN}(?=\S)")
_APOSTROPHES = "'’"
_JOINERS = "‌‍"  # invisible, used inside words in Nepali and Persian
_CONTRACTION_ENDINGS = {"s", "t", "re", "ve", "ll", "d", "m"}


def apply_dictionary(
    text: str, entries: list[dict]
) -> tuple[str, list[Replacement]]:
    """Returns the corrected text and the replacements made, in text order.

    Invalid entries are ignored. Of two entries for the same words, the later wins.
    """
    found = []
    for index, entry in enumerate(entries):
        if problem_with(entry) is None:
            length = len(key_of(entry["wrong"]))
            for match in _pattern(entry["wrong"]).finditer(text):
                start, end = match.span(1)
                if _is_whole(text, start, end):
                    found.append((-length, start, -index, end, entry["right"]))

    # Longest first. Everything is matched against the original text, so no
    # replacement can be changed by another entry.
    chosen: list[tuple[int, int, str]] = []
    for _, start, _, end, right in sorted(found):
        if all(end <= s or start >= e for s, e, _ in chosen):
            chosen.append((start, end, right))

    pieces, replacements, position = [], [], 0
    for start, end, right in sorted(chosen):
        pieces += [text[position:start], right]
        position = end
        if text[start:end] != right:
            replacements.append(Replacement(text[start:end], right))
    return "".join(pieces) + text[position:], replacements


def problem_with(entry: object) -> str | None:
    """Why an entry cannot be used, or None if it is fine."""
    if not isinstance(entry, dict):
        return 'it must look like {"wrong": "...", "right": "..."}'
    for name in ("wrong", "right"):
        if name not in entry:
            return f'"{name}" is missing'
        if not isinstance(entry[name], str):
            return f'"{name}" must be text in quotes'
        if not entry[name].strip():
            return f'"{name}" is blank'
    if not any(_is_word_part(character) for character in entry["wrong"]):
        return '"wrong" contains no letters or numbers'
    return None


def key_of(wrong: str) -> str:
    """The same for all spellings that match the same text."""
    words = " ".join(_WORD_GAP.split(wrong.strip()))
    return words.replace("’", "'").casefold()


@functools.lru_cache(maxsize=10_000)
def _pattern(wrong: str) -> re.Pattern:
    words = [
        re.sub(f"[{_APOSTROPHES}]", f"[{_APOSTROPHES}]", re.escape(word))
        for word in _WORD_GAP.split(wrong.strip())
    ]
    phrase = rf"(?:\s+|{_HYPHEN})".join(words)
    # As a lookahead, so that overlapping places are all found.
    return re.compile(f"(?=({phrase}))", re.IGNORECASE)


def _is_word_part(character: str) -> bool:
    # \b and \w do not count the vowel signs of Nepali and other scripts.
    return unicodedata.category(character)[0] in "LNM" or character in _JOINERS


def _is_whole(text: str, start: int, end: int) -> bool:
    """Whether text[start:end] is not just a part of a longer word."""
    if start > 0 and _is_word_part(text[start - 1]):
        return False
    if end < len(text) and _is_word_part(text[end]):
        return False
    # "don't" is one word, so neither "don" nor "t" may match in it. But 's, as in
    # "cloud code's", and a French l' or d' may be attached to a match.
    if text[end : end + 1] in tuple(_APOSTROPHES):
        after = text[end + 1 : end + 3]
        if after[:1].lower() == "t" and not any(map(_is_word_part, after[1:])):
            return False
    return not (
        start > 1
        and text[start - 1] in _APOSTROPHES
        and _is_word_part(text[start - 2])
        and text[start:end].lower() in _CONTRACTION_ENDINGS
    )


# --- In the running app -----------------------------------------------------------


class Dictionary:
    """The dictionary in the config file, reloaded whenever that file changes."""

    def __init__(self, path: Path = CONFIG_PATH):
        self._path = path
        self._entries: list[dict] = []
        self._version: object = "not read yet"
        self._reload_if_changed()

    def correct(self, text: str, only_devanagari: bool = False) -> str:
        """Never raises: at worst, the text comes back unchanged.

        With only_devanagari, just the entries for words in Devanagari are used: before
        the text is written in Roman letters, where they would no longer be found.
        """
        self._reload_if_changed()
        try:
            entries = self._entries
            if only_devanagari:
                entries = [e for e in entries if has_devanagari(e["wrong"])]
            text, replacements = apply_dictionary(text, entries)
            for before, after in replacements:
                log.info(
                    'Dictionary: "%s" -> "%s"', before, after, extra=CONSOLE_ONLY
                )
        except Exception:
            log.exception("The dictionary failed, pasting without it")
        return text

    def right_words(self) -> list[str]:
        """What the entries correct to, for the hint of the speech model."""
        self._reload_if_changed()
        return [entry["right"] for entry in self._entries]

    def _reload_if_changed(self) -> None:
        try:
            try:
                info = self._path.stat()
                version = (info.st_mtime_ns, info.st_size)
            except OSError:
                version = None
            if version == self._version:
                return
            first_time = self._version == "not read yet"
            self._version = version
            entries = _entries_in(read_data(self._path), self._path)
        except Exception as exc:
            if isinstance(exc.__cause__, OSError) and self._version is not None:
                self._version = "could not be opened"  # so try again next time
            log.warning("%s. Still using the last good dictionary", exc)
            return

        self._entries = []
        for number, entry in enumerate(entries, 1):
            problem = problem_with(entry)
            if problem is None:
                self._entries.append(entry)
            else:
                log.warning("Dictionary entry %d skipped: %s", number, problem)
        if not first_time:
            log.info("Dictionary reloaded, entries: %d", len(self._entries))


def _entries_in(data: dict, path: Path) -> list:
    entries = data.get("dictionary", [])
    if not isinstance(entries, list):
        raise ConfigError(f'"dictionary" in {path} must be a list: [ ... ]')
    return entries


# --- Commands. Each returns an exit code --------------------------------------------


def add_word(wrong: str, right: str, path: Path = CONFIG_PATH) -> int:
    new = {"wrong": wrong, "right": right}
    problem = problem_with(new)
    if problem is not None:
        print(f"Not added: {problem}.")
        return 1

    def change(entries: list) -> str:
        same = _same_words(entries, wrong)
        for entry in same:
            entry["right"] = right
        if not same:
            entries.append(new)
        return f'{"Updated" if same else "Added"}: "{wrong}" -> "{right}"'

    return _edit(path, change)


def remove_word(wrong: str, path: Path = CONFIG_PATH) -> int:
    def change(entries: list) -> str | None:
        same = _same_words(entries, wrong)
        if not same:
            return None
        entries[:] = [entry for entry in entries if entry not in same]
        return f'Removed: "{wrong}"'

    return _edit(path, change, nothing_to_do=f'"{wrong}" is not in the dictionary.')


def list_words(path: Path = CONFIG_PATH) -> int:
    try:
        load_config(path)  # creates the file or adds the list if needed
        entries = _entries_in(read_data(path), path)
    except (ConfigError, OSError) as exc:
        print(exc)
        return 1
    if not entries:
        print("The dictionary is empty.")
    for number, entry in enumerate(entries, 1):
        problem = problem_with(entry)
        if problem is None:
            print(f'"{entry["wrong"]}" -> "{entry["right"]}"')
        else:
            print(f"(entry {number} is not used: {problem})")
    return 0


def _same_words(entries: list, wrong: str) -> list[dict]:
    return [
        entry for entry in entries
        if isinstance(entry, dict)
        and isinstance(entry.get("wrong"), str)
        and key_of(entry["wrong"]) == key_of(wrong)
    ]


def _edit(path: Path, change, nothing_to_do: str = "") -> int:
    """Let change() edit the list, then save it and print what it returns."""
    try:
        load_config(path)  # creates the file or adds the list if needed
        data = read_data(path)
        entries = _entries_in(data, path)
        message = change(entries)
        if message is None:
            print(nothing_to_do)
            return 1
        write_data(path, data | {"dictionary": entries})
    except ConfigError as exc:
        print(f"{exc}\nNothing was changed.")
        return 1
    except (OSError, ValueError) as exc:
        print(f"Could not save {path}: {exc}")
        return 1
    print(message)
    return 0
