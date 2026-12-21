"""The test sentences: their groups, languages and ids."""

from pathlib import Path
from typing import NamedTuple

from .scoring import normalize, script

SENTENCES_PATH = Path(__file__).resolve().parent.parent / "nepali_sentences.txt"
# The hold-out set: written after the word list was frozen, see the file.
NEW_SENTENCES_PATH = SENTENCES_PATH.with_name("nepali_sentences_new.txt")
SETS = {"first": SENTENCES_PATH, "new": NEW_SENTENCES_PATH}

# Each group and the language it is spoken in.
GROUPS = {"nepali": "ne", "mixed": "ne", "english": "en", "names": "ne", "holdout": "ne"}


class Sentence(NamedTuple):
    id: str
    group: str
    language: str  # "ne" or "en"
    text: str


def read_sentences(path: Path = SENTENCES_PATH) -> list[Sentence]:
    """The sentences in the file, with ids such as "mixed-03"."""
    group = None
    counts: dict[str, int] = {}
    sentences = []
    for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            group = line[1:-1].strip().lower()
            if group not in GROUPS:
                raise ValueError(
                    f"{path.name}, line {number}: unknown group [{group}]. "
                    f"Use one of: {', '.join(GROUPS)}"
                )
            continue
        if group is None:
            raise ValueError(f"{path.name}, line {number}: a sentence before the first group")
        counts[group] = counts.get(group, 0) + 1
        sentences.append(Sentence(f"{group}-{counts[group]:02d}", group, GROUPS[group], line))
    return sentences


def find_sentence(text: str, sentences: list[Sentence]) -> Sentence | None:
    """The sentence with this text, ignoring punctuation and case."""
    wanted = normalize(text)
    return next((s for s in sentences if normalize(s.text) == wanted), None)


def guess_group(text: str) -> str:
    """For a sentence that is not in the list: its group, by the letters it uses."""
    kinds = {script(word) for word in normalize(text).split()}
    if "devanagari" not in kinds:
        return "english"
    return "mixed" if "latin" in kinds else "nepali"
