"""Measures how well kurakani/romanize.py writes Nepali in Roman letters.

    python -m tools.nepali.romanized

Works on romanized/expected-v2.json in the data folder: sentences as Kurakani writes
them in Devanagari, each with the spelling a person expects.
"""

import argparse
import difflib
import json
import re
import sys
import time

from kurakani.romanize import by_rules

from .storage import data_folder

_EDGE = "\"'“”‘’()[]{}.,;:!?…-–—"


def _core(word: str) -> str:
    return word.strip(_EDGE).casefold()


def score(rows: list[dict], outputs: list[str]) -> dict:
    """How many words are as expected, and what happened to the English words."""
    result = dict(words=0, right=0, english=0, english_kept=0, devanagari=0, wrong=[])
    for row, output in zip(rows, outputs):
        result["devanagari"] += len(re.findall("[\u0900-\u097f]+", output))
        english = [w for w in row["nepali"].split() if re.search("[A-Za-z]", w)]
        given = [_core(word) for word in english]
        after = output.replace("।", ".").split()
        result["english"] += len(english)
        for word in english:  # with the same capital letters
            if word.replace("।", ".") in after:
                after.remove(word.replace("।", "."))
                result["english_kept"] += 1
        expected = [_core(word) for word in row["expected"].split()]
        got = [_core(word) for word in output.split()]
        same: set[int] = set()
        matcher = difflib.SequenceMatcher(None, expected, got, autojunk=False)
        for kind, a, b, c, d in matcher.get_opcodes():
            if kind == "equal":
                same.update(range(a, b))
            else:
                result["wrong"].append((" ".join(expected[a:b]), " ".join(got[c:d])))
        for i, word in enumerate(expected):
            if word in given:
                given.remove(word)
            else:
                result["words"] += 1
                result["right"] += i in same
    return result


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m tools.nepali.romanized")
    parser.add_argument("--folder")
    folder = data_folder(parser.parse_args().folder) / "romanized"
    rows = json.loads((folder / "expected-v2.json").read_text("utf-8"))
    sys.stdout.reconfigure(encoding="utf-8")
    by_rules("छ")  # loads the word list
    started = time.perf_counter()
    outputs = [by_rules(row["nepali"]) for row in rows]
    each = (time.perf_counter() - started) / len(rows)
    result = score(rows, outputs)
    print(
        f"{result['right']} of {result['words']} words as expected "
        f"({result['right'] / result['words']:.1%}), English words kept "
        f"{result['english_kept']} of {result['english']}, Devanagari left "
        f"{result['devanagari']}, {each * 1000:.2f} ms for each dictation"
    )
    print("; ".join(f"{a} / {b}" for a, b in result["wrong"]))


if __name__ == "__main__":
    main()
