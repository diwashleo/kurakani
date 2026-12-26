"""The data that the desktop and the Android app have in common, in the folder "shared":
the word lists, the tables of the rules, the prompt and the services. A change there
changes both apps."""

import json
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "shared"
WORD_LISTS = FOLDER / "word_lists"
RULES = json.loads((FOLDER / "rules.json").read_text("utf-8"))
CLEANUP_PROMPT = (FOLDER / "cleanup-prompt.txt").read_text("utf-8").strip()
