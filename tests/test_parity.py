"""The desktop app still does with texts what tests/parity/cases.json says. The Android app
is tested with the same file, so both write the same."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "parity"))

import make_cases  # noqa: E402


def rounded(value):
    """The last digits of a sine differ between systems."""
    if isinstance(value, float):
        return round(value, 9)
    if isinstance(value, list):
        return [rounded(one) for one in value]
    if isinstance(value, dict):
        return {name: rounded(one) for name, one in value.items()}
    return value


class Parity(unittest.TestCase):
    maxDiff = 2000

    def test_cases_are_up_to_date(self):
        saved = json.loads(make_cases.CASES.read_text("utf-8"))
        now = json.loads(make_cases.as_text(make_cases.make()))
        self.assertEqual(saved.keys(), now.keys())
        for name in now:
            with self.subTest(name):
                self.assertEqual(
                    rounded(saved[name]), rounded(now[name]),
                    "The rules changed. Run tests/parity/make_cases.py and change the "
                    "Android app too.",
                )


if __name__ == "__main__":
    unittest.main()
