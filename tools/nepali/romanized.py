"""Measures how well kurakani/romanize.py writes Nepali in Roman letters.

    python -m tools.nepali.romanized

Works on romanized/expected-v1.json in the data folder: sentences as Kurakani writes
them in Devanagari, each with the spelling a person expects.
"""

import argparse
import json
import re
import sys
import time

from kurakani.english_letters import has_devanagari
from kurakani.romanize import _plain_signs, by_rules

from .storage import data_folder

_EDGE = "\"'“”‘’()[]{}.,;:!?…-–—"


def _core(word: str) -> str:
    return word.strip(_EDGE).casefold()


def score(rows: list[dict], outputs: list[str]) -> dict:
    """How many words are as expected, and what happened to the English words."""
    result = dict(words=0, right=0, english=0, english_kept=0, devanagari=0, wrong=[])
    for row, output in zip(rows, outputs):
        got = output.split()
        result["devanagari"] += len(re.findall("[\u0900-\u097f]+", output))
        for i, (old, expected) in enumerate(
            zip(row["nepali"].split(), row["expected"].split())
        ):
            new = got[i] if i < len(got) else ""
            if has_devanagari(old):
                result["words"] += 1
                if _core(new) == _core(expected):
                    result["right"] += 1
                else:
                    result["wrong"].append((_core(old), _core(expected), _core(new)))
            elif re.search("[A-Za-z]", old):
                result["english"] += 1
                result["english_kept"] += new == _plain_signs(old)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m tools.nepali.romanized")
    parser.add_argument("--folder")
    folder = data_folder(parser.parse_args().folder) / "romanized"
    rows = json.loads((folder / "expected-v1.json").read_text("utf-8"))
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
    print("; ".join(f"{a}: {b} / {c}" for a, b, c in result["wrong"]))


if __name__ == "__main__":
    main()
