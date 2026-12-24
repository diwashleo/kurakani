"""Compares the two ways to write Nepali in Roman letters (kurakani/romanize.py), and
makes a page on which a person marks what looks wrong.

    python -m tools.nepali.romanized            measure what is there
    python -m tools.nepali.romanized --groq     ask Groq first. Only text is sent
    python -m tools.nepali.romanized --review   make the review page

Works on romanized/expected-v1.json in the data folder: sentences as Kurakani writes
them in Devanagari, each with the spelling a person expects. The key for Groq is the one
in KURAKANI_NEPALI_GROQ_KEY or is asked for with hidden typing: never Kurakani's own.
"""

import argparse
import getpass
import html
import json
import os
import re
import sys
import time
from pathlib import Path

from kurakani import cleanup
from kurakani.english_letters import has_devanagari
from kurakani.romanize import _EDGE, Romanizer, _plain_signs, assemble, by_rules

from .english_letters import GROQ_MODEL, KEY_VARIABLE
from .storage import data_folder

# Free plan: 8,000 tokens a minute. One sentence takes about 900.
PAUSE = 7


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


def ask_groq(rows: list[dict], path: Path, key: str) -> None:
    """Keeps every raw answer, so that a stopped run goes on where it was."""
    answers = json.loads(path.read_text("utf-8")) if path.exists() else {}
    romanizer = Romanizer(GROQ_MODEL, key)
    cleanup.GROQ_SECONDS = 30  # to measure slow answers as well
    todo = [row for row in rows if answers.get(row["id"], {}).get("text") != row["nepali"]]
    print(f"{len(todo)} of {len(rows)} sentences to send, about {PAUSE * len(todo) // 60 + 1} min")
    for number, row in enumerate(todo, 1):
        for _ in range(8):
            started = time.perf_counter()
            try:
                answer = romanizer.ask(row["nepali"])
                break
            except cleanup.ProviderError as error:
                if error.result == cleanup.KEY_REJECTED:
                    sys.exit("Groq rejected the key.")
                if str(error) == cleanup.CUT_OFF:
                    answer = ""  # Kurakani does not ask again either
                    break
                wait = max(5.0, romanizer._blocked_until - time.monotonic())
                print(f"  {error}. Waiting {wait:.0f} s")
                if wait > 600:
                    sys.exit("The daily limit is reached. Run this again tomorrow.")
                time.sleep(wait)
        else:
            sys.exit("Groq did not answer. Run this again later.")
        seconds = time.perf_counter() - started
        answers[row["id"]] = {"text": row["nepali"], "answer": answer, "seconds": seconds}
        path.write_text(json.dumps(answers, ensure_ascii=False, indent=1), "utf-8")
        print(f"  {number}/{len(todo)}: {seconds:.1f} s{'' if answer else ', cut off'}", flush=True)
        time.sleep(PAUSE)
    print("Done. You can close this tab.")


def outputs_of_groq(rows: list[dict], path: Path) -> tuple[list[str], list[float], list[str]]:
    """What Kurakani would paste, the seconds, and why answers were rejected."""
    answers = json.loads(path.read_text("utf-8"))
    texts, seconds, rejected = [], [], []
    for row in rows:
        answer = answers[row["id"]]
        text, problem = assemble(row["nepali"], answer["answer"])
        if not answer["answer"]:
            problem = "cut off"
        if answer["seconds"] > 3:  # Kurakani does not wait longer
            text, problem = None, "too slow"
        if text is None:
            rejected.append(problem)
        texts.append(text if text is not None else by_rules(row["nepali"]))
        seconds.append(answer["seconds"])
    return texts, seconds, rejected


def show(name: str, result: dict) -> None:
    print(
        f"{name}: {result['right']} of {result['words']} words as expected "
        f"({result['right'] / result['words']:.1%}), English words kept "
        f"{result['english_kept']} of {result['english']}, "
        f"Devanagari left {result['devanagari']}"
    )


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Romanized Nepali review</title>
<style>
body{font:17px/1.6 "Segoe UI",sans-serif;background:#f6f6f8;color:#1c1c22;margin:0 auto;max-width:1150px;padding:28px 24px 150px}
h1{font-size:26px;margin:0 0 6px}p{margin:4px 0;color:#444}
.row{background:#fff;border:1px solid #dcdce2;border-radius:10px;padding:14px 18px;margin:14px 0}
.ne{font:20px/1.6 "Nirmala UI",sans-serif;margin-bottom:8px}.n{color:#777;font-size:14px;margin-right:8px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:20px}.two b{display:block;font-size:13px;color:#666}
.w{cursor:pointer;padding:1px 3px;border-radius:4px}.w:hover{background:#e4e9f7}
.w.bad{background:#c62828;color:#fff}
input{font:inherit;font-size:15px;width:100%;box-sizing:border-box;margin-top:10px;padding:5px 9px;border:1px solid #bbb;border-radius:6px}
footer{position:fixed;left:0;right:0;bottom:0;background:#fff;border-top:1px solid #ccc;padding:14px 24px;text-align:center}
button{font:600 17px "Segoe UI",sans-serif;padding:9px 22px;border:0;border-radius:8px;background:#2450b5;color:#fff;cursor:pointer}
#said{margin-left:14px}textarea{width:100%;height:60px;margin-top:8px;display:none}
</style>
<h1>Does this look like the Nepali you type?</h1>
<p>1. <b>Click each word that looks wrong or unnatural.</b> It turns red. Click again to undo.</p>
<p>2. If you like, write how <i>you</i> would type it in the box. You can leave it empty.</p>
<p>3. At the end, click <b>Copy my marks</b>, paste them into the chat, and write <b>reviewed</b>.</p>
<p>Your marks stay here if you close the page. Capital letters do not matter.</p>
ROWS
<footer><button id="copy">Copy my marks</button><span id="said"></span><textarea id="text" readonly></textarea></footer>
<script>
const STORE="kurakani-review-ID";let saved={};try{saved=JSON.parse(localStorage.getItem(STORE))||{}}catch{}
const words=[...document.querySelectorAll(".w")],notes=[...document.querySelectorAll("input")];
const said=document.getElementById("said");
function count(){said.textContent=document.querySelectorAll(".bad").length+" words marked"}
function keep(){const s={};words.forEach(w=>{if(w.classList.contains("bad"))s[w.id]=1});notes.forEach(n=>{if(n.value)s[n.id]=n.value});
try{localStorage.setItem(STORE,JSON.stringify(s))}catch{};count()}
words.forEach(w=>{if(saved[w.id])w.classList.add("bad");w.onclick=()=>{w.classList.toggle("bad");keep()}});
notes.forEach(n=>{n.value=saved[n.id]||"";n.oninput=keep});count();
document.getElementById("copy").onclick=()=>{let out="Marks:";
document.querySelectorAll(".row").forEach(r=>{const p=[];r.querySelectorAll(".two div").forEach(d=>{
const b=[...d.querySelectorAll(".bad")].map(w=>w.dataset.i+":"+w.textContent);if(b.length)p.push(d.dataset.way+" "+b.join(", "))});
const v=r.querySelector("input").value.trim();if(v)p.push("better: "+v);if(p.length)out+="\\n"+r.dataset.n+". "+p.join(" | ")});
if(out==="Marks:")out+=" none, all fine";const t=document.getElementById("text");t.style.display="block";t.value=out;t.select();
document.execCommand("copy");said.textContent="Copied. Paste it into the chat and write: reviewed"};
</script></html>"""


def review_page(rows: list[dict], ways: dict[str, list[str]], version: str) -> str:
    parts = []
    for n, row in enumerate(rows, 1):
        columns = ""
        for way, outputs in ways.items():
            spans = " ".join(
                f'<span class="w" id="{way[0]}{n}-{i}" data-i="{i}">{html.escape(word)}</span>'
                for i, word in enumerate(outputs[n - 1].split(), 1)
            )
            columns += f'<div data-way="{way}"><b>{way}</b>{spans}</div>'
        parts.append(
            f'<div class="row" data-n="{n}"><div class="ne"><span class="n">{n}</span>'
            f'{html.escape(row["nepali"])}</div><div class="two">{columns}</div>'
            f'<input id="note{n}" placeholder="How would you type it? (optional)"></div>'
        )
    return PAGE.replace("ROWS", "\n".join(parts)).replace("ID", version, 1)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m tools.nepali.romanized")
    parser.add_argument("--groq", action="store_true")
    parser.add_argument("--review", action="store_true")
    parser.add_argument("--folder")
    options = parser.parse_args()
    folder = data_folder(options.folder) / "romanized"
    rows = json.loads((folder / "expected-v1.json").read_text("utf-8"))
    groq_path = folder / "groq-v1.json"
    if options.groq:
        print("Nepali text of the test sentences is sent to Groq. No audio.")
        key = os.environ.get(KEY_VARIABLE, "").strip() or getpass.getpass(
            "Paste your Groq key and press Enter (it stays hidden): "
        ).strip()
        if not cleanup.looks_like_key(key):
            sys.exit("That does not look like a key. Nothing was sent.")
        ask_groq(rows, groq_path, key)
        return

    sys.stdout.reconfigure(encoding="utf-8")
    by_rules("छ")  # loads the word list
    started = time.perf_counter()
    ways = {"Built-in": [by_rules(row["nepali"]) for row in rows]}
    each = (time.perf_counter() - started) / len(rows)
    print(f"Built-in: {each * 1000:.2f} ms for each dictation")
    if groq_path.exists():
        answered = json.loads(groq_path.read_text("utf-8"))
        kept = [i for i, row in enumerate(rows) if row["id"] in answered]
        if len(kept) < len(rows):
            show(f"Built-in, all {len(rows)} sentences", score(rows, ways["Built-in"]))
            print(f"Groq answered {len(kept)} sentences. Both are compared on those:")
            rows = [rows[i] for i in kept]
            ways["Built-in"] = [ways["Built-in"][i] for i in kept]
        ways["Groq"], seconds, rejected = outputs_of_groq(rows, groq_path)
        seconds.sort()
        print(
            f"Groq: {seconds[len(seconds) // 2]:.2f} s in the middle, {seconds[-1]:.2f} s at "
            f"most. {len(rejected)} answers rejected: {sorted(set(rejected))}"
        )
    for name, outputs in ways.items():
        result = score(rows, outputs)
        show(name, result)
        print("  " + "; ".join(f"{a}: {b} / {c}" for a, b, c in result["wrong"]))
    if options.review:
        if "Groq" not in ways:
            sys.exit("Run it with --groq first.")
        # Where Groq's answer was rejected, both columns would be the same.
        used = [
            i for i, row in enumerate(rows)
            if answered[row["id"]]["answer"]
            and assemble(row["nepali"], answered[row["id"]]["answer"])[0] is not None
        ]
        read = [i for i in used if rows[i]["id"].startswith("FLEURS")][:12]
        own = [i for i in used if not rows[i]["id"].startswith("FLEURS")][:40 - len(read)]
        chosen = own + read
        page = folder / "review.html"
        page.write_text(review_page(
            [rows[i] for i in chosen],
            {name: [outputs[i] for i in chosen] for name, outputs in ways.items()}, "v1",
        ), "utf-8")
        (folder / "review-rows.json").write_text(json.dumps(
            [rows[i] | {name: outputs[i] for name, outputs in ways.items()} for i in chosen],
            ensure_ascii=False, indent=1,
        ), "utf-8")
        print(page)


if __name__ == "__main__":
    main()
