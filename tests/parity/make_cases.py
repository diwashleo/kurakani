"""What the desktop app does with many texts, for comparing the Android app with it.

    python tests/parity/make_cases.py

writes cases.json next to this file. tests/test_parity.py checks that the desktop app
still gives these results, and the tests of the Android app, on the build computer and on
an emulator, check that it gives the same ones. So after a change of the rules: run this,
look at what changed in cases.json, and change the Kotlin code until its tests pass.
"""

import ast
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CASES = Path(__file__).with_name("cases.json")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kurakani import (  # noqa: E402
    cleanup, dictionary, english_letters, hud_geometry, letters, nepali_cleanup,
    nepali_numbers, repeats, romanize, scribe, vocabulary,
)

TESTS = ("cleanup", "scribe", "romanize", "repeats", "dictionary", "nepali_tool")
SENTENCES = ("nepali_sentences.txt", "nepali_sentences_new.txt")
ENTRIES = [
    {"wrong": "pie torch", "right": "PyTorch"}, {"wrong": "cloud code", "right": "Claude Code"},
    {"wrong": "cha", "right": "chha"}, {"wrong": "काठमाडौ", "right": "काठमाडौं"},
    {"wrong": "राम", "right": "RAM"}, {"wrong": "e-mail", "right": "email"},
    {"wrong": "see plus plus", "right": "C++ \\1 $1"}, {"wrong": "cloud", "right": "Claude"},
    {"wrong": "don", "right": "Don"}, {"wrong": "ÉLAN", "right": "Elan"},
    {"wrong": "...", "right": "x"}, {"wrong": "", "right": "x"}, {"wrong": "it’s", "right": "It's"},
]
PIECES = """
um uh er erm hmm ER UM uh-huh so well yes no I i i'm i’ll the the a a had had that that very
apples pears, plums and or 10 5 5:30 p.m. a.m. 1,000 1st 21st twenty five hundred thousand
sorry, no wait I mean actually e.g. etc. iPhone example.com main.py U.S. done.Next hello,world
stop! why? ... … , . ! ? ; : — – - ( ) (um) "quoted" “curly” it’s it's don't can't PCR
हजुर हो छ छु हुन्छ भोलि पर्सि हिजो अस्ति sorry सरी सोरी होइन हैन ए अ अँ अँ, अँ... उम हम्म म हामी
बिस्तारै बिस्तारै meeting मिटिङ फाइल फाइलहरूलाई इमेलमा फेस बुक थ्याङ्क यु brandको WiFiमा
पैँतिस सय पाँच हजार छ सय दुई तीन साढे तीन एक लाख १० १०:३० 2,500 दसवटा पचासमा सत्र
सीतालाई गीतालाई Sarah लाई Sam लाई । ॥ ।। ?आज नमस्ते। राम राम्रो काठमाडौ काठमाडौं क्षेत्र ज्ञान अच्छा
वृद्ध विचार पर्व व्यक्ति संविधान सङ्घ अंक पाँच जाँदा नदिन नगरेको पुर्‍याउँछ गर्‍यो दुःख ऽ ॐ
মিঠু ਪੰਜਾਬ ગુજરાતી 안녕 привет 你好 مرحبا 😀 👍🏽 µ é ñ ß İ ﬁ ² ½ Ⅷ ٣
pie torch pie-torch cloud code's cloud cha e mail see plus plus élan
""".split()
SPACES = (" ",) * 14 + ("  ", "\n", "\n\n", "\t", "\u00a0", "")


def corpus() -> list[str]:
    """Every text in the tests of the text code, and the sentences of the Nepali tool."""
    found: dict[str, None] = {}
    for name in TESTS:
        tree = ast.parse((ROOT / f"tests/test_{name}.py").read_text("utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if len(node.value) < 400:
                    found[node.value] = None
    for name in SENTENCES:
        for line in (ROOT / "tools" / name).read_text("utf-8").splitlines():
            if line.strip() and not line.startswith(("#", "[")):
                found[line.strip()] = None
    # Runaway repeats, which the tests make with "*".
    for part in ("PCR", "ु", "no, ", "Thank you for watching. ", "a b ", "0", "हजुर ", "म-"):
        for times in (7, 8, 15, 16, 17, 40):
            found["Well " + part * times + "end"] = None
            found["हजुर" + part * times] = None
            found[part * times + part[:-1]] = None
    return list(found)


def mixtures(count: int, seed: int) -> list[str]:
    """The same ones each time."""
    dice = random.Random(seed)
    texts = []
    for _ in range(count):
        size = dice.randint(1, 14)
        texts.append("".join(dice.choice(PIECES) + dice.choice(SPACES) for _ in range(size)))
    return texts


def pipeline(heard: str, clean: bool, romanized: bool) -> str:
    """From what ElevenLabs answers to what is typed, as in main.py, without internet."""
    text = repeats.cut_runaway(
        scribe.in_english_letters(letters.to_nepali_letters(repeats.cut_runaway(heard)))
    )
    if clean and text:
        text = (nepali_cleanup.clean_nepali(text) if english_letters.has_devanagari(text)
                else cleanup.clean_by_rules(text))
    if romanized and english_letters.has_devanagari(text):
        only = [e for e in ENTRIES if english_letters.has_devanagari(e["wrong"])]
        text = romanize.by_rules(dictionary.apply_dictionary(text, only)[0])
    return dictionary.apply_dictionary(text, ENTRIES)[0]


def make() -> dict:
    texts = corpus()
    mixed = mixtures(450, 1)
    both = texts + mixed
    listed = list(romanize.Words().exact)
    spellings = list(english_letters.read_all_words())
    dice = random.Random(2)
    endings = list(romanize._ENDINGS)
    table = english_letters.read_all_words()
    hint = vocabulary.build_hint([], vocabulary.estimate_tokens)

    def each(function, inputs) -> list:
        """[text, result], or only [text] if the text stays as it is."""
        results = [(text, function(text)) for text in dict.fromkeys(inputs)]
        return [[text] if text == result else [text, result] for text, result in results]

    answers = list(zip(both, both[1:] + both[:1])) + [
        (text, cleanup.clean_by_rules(text)) for text in both
    ]
    guard = []
    test_tree = ast.parse((ROOT / "tests/test_cleanup.py").read_text("utf-8"))
    for node in ast.walk(test_tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") in ("accept", "reject"):
            values = [a.value for a in node.args if isinstance(a, ast.Constant)]
            if len(values) >= 2:
                answers.append(tuple(values[:2]))
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and isinstance(value, ast.Constant):
                    if isinstance(key.value, str) and isinstance(value.value, str):
                        answers.append((key.value, value.value))
    for raw, result in answers:
        guard.append([raw, result, cleanup.why_rejected(raw, result)])

    levels = [(i, 0.0004 * (i * 37 % 211)) for i in range(140)]
    return {
        "entries": ENTRIES,
        "prompt": cleanup.SYSTEM_PROMPT,
        "form": [list(field) for field in scribe._FORM],
        "form_nepali": [list(field) for field in scribe._FORM_NEPALI],
        "clean_by_rules": each(cleanup.clean_by_rules, both),
        "why_rejected": guard,
        "clean_nepali": each(nepali_cleanup.clean_nepali, both),
        "to_digits": each(nepali_numbers.to_digits, both),
        "by_rules": each(romanize.by_rules, both),
        "spell_word": each(romanize.spell_word, (
            listed
            + [dice.choice(listed) + dice.choice(endings) for _ in range(700)]
            + ["न" + dice.choice(listed) for _ in range(150)]
            + [w for t in texts for w in re.findall("[\u0900-\u0963\u0970-\u097f\u200d]+", t)]
        )),
        "in_english_letters": each(scribe.in_english_letters, both + [
            dice.choice(spellings) + dice.choice(["", *english_letters.ENDINGS, "गर्नु"])
            for _ in range(900)
        ]),
        "first_list_only": each(english_letters.to_english_letters, texts),
        "words": len(table),
        "to_nepali_letters": each(letters.to_nepali_letters, both),
        "foreign_letters": each(letters.foreign_letters, both),
        "is_one_word_of_a_neighbour": each(letters.is_one_word_of_a_neighbour, both),
        "cut_runaway": each(repeats.cut_runaway, both),
        "apply_dictionary": each(
            lambda text: dictionary.apply_dictionary(text, ENTRIES)[0], both
        ),
        "key_of": each(dictionary.key_of, texts),
        "problem_with": [
            [wrong, right, dictionary.problem_with({"wrong": wrong, "right": right})]
            for wrong, right in (
                ("a", "b"), ("", "b"), (" ", "b"), ("a", ""), ("...", "x"), ("ि", "x"), ("५", "x"),
            )
        ],
        "hint": hint,
        "hint_with_words": vocabulary.build_hint(
            ["Ramro Tech", "kathmandu", "  a  b "], vocabulary.estimate_tokens
        ),
        "is_echo": [
            [text, no_speech, vocabulary.is_echo(text, hint, no_speech)]
            for text in ("Kathmandu, Pokhara, Lalitpur.", "Kathmandu", "Kathmandu Pokhara", "",
                         "I live in Kathmandu.", "Nepal Telecom, IME Pay and", "ime pay, Khalti, NCELL",
                         *texts[:60])
            for no_speech in (0.0, 0.9)
        ],
        "pipeline": [
            [text, *(pipeline(text, clean, roman) for clean in (True, False)
                     for roman in (True, False))]
            for text in both
        ],
        "bars": {
            "levels": [list(level) for level in levels],
            "voice": hud_geometry.voice(levels, 5),
            "ripple": hud_geometry.ripple(1.3),
            "settle": hud_geometry.settle(hud_geometry.voice(levels, 5), 0.1),
            "listening": [
                [b.x, b.top, b.bottom, b.width, list(b.colour)]
                for b in hud_geometry.bars(
                    hud_geometry.voice(levels, 5), True, hud_geometry.COMPACT)
            ],
        },
    }


def as_text(cases: dict) -> str:
    """One case for each line, so that a change is easy to see."""
    def line(value) -> str:
        return json.dumps(value, ensure_ascii=False)

    parts = []
    for name, value in cases.items():
        if isinstance(value, list):
            rows = ",\n".join("  " + line(row) for row in value)
            parts.append(f"{line(name)}: [\n{rows}\n]")
        else:
            parts.append(f"{line(name)}: {line(value)}")
    return "{\n" + ",\n".join(parts) + "\n}\n"


if __name__ == "__main__":
    CASES.write_bytes(as_text(make()).encode("utf-8"))
    print(f"{CASES}: {CASES.stat().st_size // 1024} KB")
