"""Words that Whisper often gets wrong when Nepali speakers dictate in English.

Each list is in order of importance: when the hint has no room for all of them,
the first ones are used. The user never edits this. Personal words go in the
dictionary instead.
"""

from .shared import RULES

PLACES: list[str] = RULES["expected_words"]["places"]
BRANDS: list[str] = RULES["expected_words"]["brands"]
NAMES: list[str] = RULES["expected_words"]["names"]  # surnames, then first names
