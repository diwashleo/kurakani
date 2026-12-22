"""The report: scores per model and sentence group, as HTML and CSV, and a recommendation."""

import csv
import html
import platform
from dataclasses import dataclass, fields
from datetime import datetime
from pathlib import Path

from .scoring import (
    DEVANAGARI, ENGLISH, WRONG, char_errors, english_words, word_errors,
    word_errors_devanagari_ok,
)
from .storage import Recording

GROUP_NAMES = {
    "nepali": "Nepali", "mixed": "Nepali with English words", "english": "English",
    "names": "Names, places and brands",
    "fleurs": "FLEURS: read Nepali by other voices (CC-BY-4.0)",
    "holdout": "New sentences (hold-out): Nepali with English words not seen before",
}
FLEURS = "fleurs"  # extra voices, scored apart from your own sentences
HOLDOUT = "holdout"  # written after the word list was frozen
APART = (FLEURS, HOLDOUT)  # not in "all" or "all Nepali": reported on their own
FLEURS_EXAMPLES = 20
NEPALI_GROUPS = ("nepali", "mixed", "names")
ALL = "all"
SPOKEN_NEPALI = "all Nepali"  # the three groups spoken in Nepali, together
CLOSE_ENOUGH = 0.02  # this much worse word error rate still counts as "as well"


def score(recording: Recording, model: str, result: dict) -> dict:
    """One row: one recording, heard by one model."""
    heard = result["text"]
    wer = word_errors(recording.text, heard)
    lenient = word_errors_devanagari_ok(recording.text, heard)
    cer = char_errors(recording.text, heard)
    found = english_words(recording.text, heard)
    return {
        "model": model,
        "speaker": recording.speaker,
        "id": recording.id,
        "group": recording.group,
        "language": recording.language,
        "reference": recording.text,
        "heard": heard,
        "words": wer.total,
        "word_errors": wer.errors,
        "word_errors_devanagari_ok": lenient.errors,
        "chars": cer.total,
        "char_errors": cer.errors,
        ENGLISH: sum(w.result == ENGLISH for w in found),
        DEVANAGARI: sum(w.result == DEVANAGARI for w in found),
        WRONG: sum(w.result == WRONG for w in found),
        "english_words": "; ".join(f"{w.word}={w.heard or '-'}" for w in found),
        "detected": result["detected"],
        "english_probability": result.get("english", ""),
        "top_language": result.get("top_language", ""),
        "detection_right": int(result["detected"] == recording.language),
        "seconds": result["seconds"],
        "audio_seconds": recording.seconds,
    }


@dataclass
class Stats:
    recordings: int = 0
    words: int = 0
    word_errors: int = 0
    word_errors_devanagari_ok: int = 0
    chars: int = 0
    char_errors: int = 0
    english: int = 0
    devanagari: int = 0
    wrong: int = 0
    detection_right: int = 0
    seconds: float = 0.0
    audio_seconds: float = 0.0

    def add(self, row: dict) -> None:
        self.recordings += 1
        for field in fields(self)[1:]:
            setattr(self, field.name, getattr(self, field.name) + row[field.name])

    @property
    def wer(self) -> float:
        return self.word_errors / self.words if self.words else 0.0

    @property
    def wer_devanagari_ok(self) -> float:
        return self.word_errors_devanagari_ok / self.words if self.words else 0.0

    @property
    def cer(self) -> float:
        return self.char_errors / self.chars if self.chars else 0.0

    @property
    def english_words(self) -> int:
        return self.english + self.devanagari + self.wrong

    @property
    def detection(self) -> float:
        return self.detection_right / self.recordings if self.recordings else 0.0

    @property
    def per_dictation(self) -> float:
        return self.seconds / self.recordings if self.recordings else 0.0


def summarize(rows: list[dict]) -> dict[str, dict[str, Stats]]:
    """Stats per model, for each group, all Nepali groups together, and all your own
    sentences (FLEURS is kept apart)."""
    summary: dict[str, dict[str, Stats]] = {}
    for row in rows:
        groups = summary.setdefault(row["model"], {})
        names = [row["group"]] + ([ALL] if row["group"] not in APART else [])
        names += [SPOKEN_NEPALI] if row["group"] in NEPALI_GROUPS else []
        for name in names:
            groups.setdefault(name, Stats()).add(row)
    return summary


def _percent(share: float) -> str:
    return f"{share * 100:.1f}%"


DETECTION_GROUPS = (HOLDOUT, "nepali", "mixed", "names", "english", FLEURS)
DETECTION_NAMES = {
    HOLDOUT: "New sentences", "nepali": "Nepali", "mixed": "Mixed", "names": "Names",
    "english": "English", FLEURS: "FLEURS",
}


def detection_methods(rows: list[dict], baseline: str) -> dict[str, dict[str, tuple[int, int]]]:
    """Per method and group: (right, recordings), for ways of choosing English or Nepali
    from the baseline's language scores."""
    from .scoring import CLOSE_TO_NEPALI, ENGLISH_AT, auto_language

    base = [r for r in rows if r["model"] == baseline and r["english_probability"] != ""]
    methods = {
        "Whisper's top language as it is (Hindi counts as wrong)":
            lambda r: r["top_language"] if r["top_language"] in ("en", "ne") else "other",
        "Top language, with Hindi, Marathi and other close ones as Nepali":
            lambda r: "en" if r["top_language"] == "en" else (
                "ne" if r["top_language"] in CLOSE_TO_NEPALI else "other"),
        "English score above all close languages together": lambda r: r["detected"],
        f"English only when its score is {ENGLISH_AT} or more": lambda r: auto_language(
            float(r["english_probability"])),
    }
    out = {}
    for name, choose in methods.items():
        groups: dict[str, tuple[int, int]] = {}
        for r in base:
            right, total = groups.get(r["group"], (0, 0))
            groups[r["group"]] = (right + (choose(r) == r["language"]), total + 1)
        out[name] = groups
    return out


def detection_balance(groups: dict[str, Stats]) -> float | None:
    """How well a model tells English from Nepali: the average of how often it was
    right on English sentences and on Nepali ones. A model that answers Nepali for
    everything gets 50%, however few English sentences there are."""
    if "english" not in groups or SPOKEN_NEPALI not in groups:
        return None
    return (groups["english"].detection + groups[SPOKEN_NEPALI].detection) / 2


def recommend(
    summary: dict[str, dict[str, Stats]], baseline: str, memory: dict[str, int],
    speakers: int,
) -> list[str]:
    """Plain sentences: the best model for Nepali, whether one model is enough, and advice."""
    autos = {m: g for m, g in summary.items() if m.startswith("auto:")}
    clouds = {m: g for m, g in summary.items() if m.startswith(("Groq ", "Scribe "))}
    summary = {m: g for m, g in summary.items() if m not in autos and m not in clouds}
    lines = _recommend(summary, baseline, memory, speakers)
    for name, groups in clouds.items():
        if name.startswith("Scribe "):
            parts = []
            for group, title in ((HOLDOUT, "new sentences"), (ALL, "first 50"),
                                 ("english", "English sentences"), (FLEURS, "FLEURS")):
                if group in groups:
                    s = groups[group]
                    english = (f", {_percent(s.english / s.english_words)} of English words in "
                               "English letters") if s.english_words and group != "english" else ""
                    parts.append(f"{title}: {_percent(s.wer)} word errors{english}, language "
                                 f"right {_percent(s.detection)}, {s.per_dictation:.1f} s")
            if parts:
                lines.append(f"{name}: " + "; ".join(parts) + ".")
            continue
        if FLEURS in groups:
            s = groups[FLEURS]
            lines.append(
                f"{name}, on {s.recordings} FLEURS clips: {_percent(s.wer)} word errors, "
                f"language right {_percent(s.detection)}, {s.per_dictation:.1f} s per dictation."
            )
    for name, groups in autos.items():
        parts = []
        for group, title in ((HOLDOUT, "new sentences"), (ALL, "first 50")):
            if group in groups:
                s = groups[group]
                english = f", {_percent(s.english / s.english_words)} of English words in English letters" if s.english_words else ""
                parts.append(
                    f"{title}: {_percent(s.wer)} word errors{english}, language right "
                    f"{_percent(s.detection)}, {s.per_dictation:.1f} s per dictation"
                )
        if parts:
            lines.append(f"Kurakani with {name}: " + "; ".join(parts) + ".")
    return lines


def _recommend(
    summary: dict[str, dict[str, Stats]], baseline: str, memory: dict[str, int],
    speakers: int,
) -> list[str]:
    own = any(SPOKEN_NEPALI in g for g in summary.values())
    key = SPOKEN_NEPALI if own else FLEURS
    overall = ALL if own else FLEURS
    nepali = {m: g[key] for m, g in summary.items() if key in g}
    english = {m: g["english"] for m, g in summary.items() if "english" in g}
    if not nepali:
        return ["There are no recordings in Nepali yet, so nothing can be recommended."]
    best = min(nepali, key=lambda m: nepali[m].wer)
    lines = [
        f"Best for Nepali: {best}, with {_percent(nepali[best].wer)} word errors on the "
        + ("sentences spoken in Nepali" if own else "FLEURS clips (none of your own yet)")
        + f" ({_percent(nepali[best].wer_devanagari_ok)} when English words written in "
        "Devanagari count as right)"
        + (f", against {_percent(nepali[baseline].wer)} for {baseline}." if baseline in nepali
           and best != baseline else ".")
    ]

    # Nearly as good, with less memory or more speed, is the better choice.
    speed = {m: summary[m][overall].per_dictation for m in nepali if overall in summary[m]}
    close = [m for m in nepali if nepali[m].wer <= nepali[best].wer + CLOSE_ENOUGH]
    choice = min(close, key=lambda m: (memory.get(m, 0), speed.get(m, 0.0), nepali[m].wer))
    if choice != best:
        gains = []
        if memory.get(best, 0) > memory.get(choice, 0):
            gains.append(f"needs {memory[best] - memory.get(choice, 0):,} MB less memory")
        if speed.get(choice) and speed.get(best, 0) > speed[choice] * 1.1:
            gains.append(f"is {speed[best] / speed[choice]:.1f} times faster")
        lines.append(
            f"{choice} is nearly as good ({_percent(nepali[choice].wer)} word errors, within "
            f"{CLOSE_ENOUGH * 100:.0f} points of {best})"
            + (" and " + " and ".join(gains) if gains else "")
            + ", so the advice below uses it."
        )

    fleurs = {m: g[FLEURS] for m, g in summary.items() if FLEURS in g}
    if own and fleurs:
        top = min(fleurs, key=lambda m: fleurs[m].wer)
        lines.append(
            f"On the {fleurs[top].recordings} FLEURS clips (read Nepali, other voices) the best "
            f"is {top}, with {_percent(fleurs[top].wer)} word errors"
            + (f", against {_percent(fleurs[baseline].wer)} for {baseline}." if baseline in fleurs
               and top != baseline else ".")
        )
    mixed = summary[choice].get("mixed")
    if mixed and mixed.english_words:
        share = mixed.english / mixed.english_words
        lines.append(
            f"{choice} wrote {_percent(share)} of the English words in Nepali sentences in "
            f"English letters, {_percent(mixed.devanagari / mixed.english_words)} in "
            "Devanagari."
        )

    alike = [
        m for m in english
        if m != baseline and baseline in english
        and english[m].wer <= english[baseline].wer + CLOSE_ENOUGH
    ]
    if baseline in english and len(english) > 1:
        if alike:
            lines.append(
                "These handle English sentences about as well as the baseline "
                f"({_percent(english[baseline].wer)} word errors): "
                + ", ".join(f"{m} ({_percent(english[m].wer)})" for m in alike) + "."
            )
        else:
            lines.append(
                "No Nepali model handles English sentences as well as the baseline "
                f"({_percent(english[baseline].wer)} word errors)."
            )

    balance = {m: b for m, g in summary.items() if (b := detection_balance(g)) is not None}
    deaf = [m for m in balance if summary[m]["english"].detection == 0 and " + " not in m]
    if deaf:
        lines.append(
            f"{', '.join(deaf)} never detected English: {'it answers' if len(deaf) == 1 else 'they answer'}"
            " Nepali for everything, so their detection is no use."
        )
    # Kurakani detects the language of each dictation with the baseline's scores:
    # see the auto-detect table for how often that is right.
    choosing = f"Auto-detect chooses between them, with the language scores of {baseline}."

    if choice == baseline:
        advice = "Keep the current model: no Nepali model does better on these recordings."
    elif choice in alike:
        advice = f"Use only {choice}, for English and Nepali. " + choosing
    else:
        both = memory.get(choice, 0) + memory.get(baseline, 0)
        advice = (
            f"Use {choice} for Nepali and keep {baseline} for English. " + choosing
            + (f" Both models together need about {both:,} MB of memory." if both else "")
        )
    lines.append("Recommendation: " + advice)

    base_speed = summary.get(baseline, {}).get(overall)
    if choice != baseline and base_speed and base_speed.per_dictation:
        factor = summary[choice][overall].per_dictation / base_speed.per_dictation
        if factor > 1.3:
            lines.append(f"Note: {choice} is {factor:.1f} times slower than {baseline} on this computer.")
    count = summary[choice][overall].recordings
    if speakers < 3 or count < 100:
        lines.append(
            f"These results come from {count} recordings by {speakers} "
            f"speaker{'s' if speakers != 1 else ''}. Add more speakers before deciding."
        )
    return lines


# --- Writing ---------------------------------------------------------------------

def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8-sig") as file:  # Excel reads Devanagari
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _summary_rows(summary, memory) -> list[dict]:
    rows = []
    for model, groups in summary.items():
        for group, stats in groups.items():
            rows.append({
                "model": model,
                "group": group,
                "recordings": stats.recordings,
                "wer": round(stats.wer, 4),
                "wer_devanagari_ok": round(stats.wer_devanagari_ok, 4),
                "cer": round(stats.cer, 4),
                "english_words": stats.english_words,
                "in_english_letters": stats.english,
                "in_devanagari": stats.devanagari,
                "wrong": stats.wrong,
                "detection_right": round(stats.detection, 4),
                "seconds_per_dictation": round(stats.per_dictation, 2),
                "peak_memory_mb": memory.get(model, ""),
            })
    return rows


def write_report(
    folder: Path, rows: list[dict], models: list[str], baseline: str,
    memory: dict[str, int], details: dict[str, dict],
    changes: dict[tuple[str, str], int] | None = None,
) -> tuple[Path, Path, Path]:
    summary = summarize(rows)
    speakers = len({row["speaker"] for row in rows if row["group"] != FLEURS})
    detection = detection_methods(rows, baseline)
    advice = recommend(summary, baseline, memory, speakers)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    reports = folder / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    html_path = reports / f"nepali-report-{stamp}.html"
    rows_path = reports / f"nepali-results-{stamp}.csv"
    summary_path = reports / f"nepali-summary-{stamp}.csv"
    write_csv(rows_path, rows)
    write_csv(summary_path, _summary_rows(summary, memory))
    html_path.write_text(
        _html(rows, summary, models, advice, memory, details, speakers, changes, detection), "utf-8"
    )
    return html_path, rows_path, summary_path


_STYLE = """
body{font:15px/1.5 system-ui,sans-serif;margin:24px auto;max-width:1300px;padding:0 16px;color:#222}
table{border-collapse:collapse;margin:8px 0 24px}th,td{border:1px solid #ccc;padding:4px 8px;
vertical-align:top}th{background:#f3f3f3;text-align:left}td.n{text-align:right}
.best{background:#e6f4ea}.advice{background:#f6f8fa;border-left:4px solid #2b6;padding:8px 16px}
.small{color:#666;font-size:13px}
"""


def _html(rows, summary, models, advice, memory, details, speakers, changes=None,
          detection=None) -> str:
    e = html.escape
    out = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        "<title>Kurakani Nepali test</title>", f"<style>{_STYLE}</style></head><body>",
        "<h1>Kurakani Nepali test</h1>",
        f"<p class='small'>{datetime.now():%Y-%m-%d %H:%M} · "
        f"{len({(row['speaker'], row['id']) for row in rows})}"
        f" recordings · {speakers} speaker{'s' if speakers != 1 else ''} · "
        f"{e(platform.processor() or platform.machine())} · CPU, int8</p>",
        "<div class='advice'>", *(f"<p>{e(line)}</p>" for line in advice), "</div>",
        "<h2>Models</h2><table><tr><th>Model</th><th>Source</th><th>Licence</th>"
        "<th>About</th><th>Load time</th><th>Memory (peak)</th><th>On disk</th></tr>",
    ]
    for model in models:
        info = details.get(model, {})
        out.append(
            f"<tr><td>{e(model)}</td><td>{e(info.get('repo', ''))}</td>"
            f"<td>{e(info.get('licence', ''))}</td><td>{e(info.get('about', ''))}</td>"
            f"<td class='n'>{info.get('load_seconds', '')} s</td>"
            f"<td class='n'>{memory.get(model, 0):,} MB</td>"
            f"<td class='n'>{info.get('size_mb', 0):,} MB</td></tr>"
        )
    out.append("</table>")

    groups = [HOLDOUT, ALL, SPOKEN_NEPALI, *(g for g in GROUP_NAMES if g != HOLDOUT)]
    for group in groups:
        present = [m for m in models if group in summary.get(m, {})]
        if not present:
            continue
        best = min(present, key=lambda m: summary[m][group].wer)
        title = GROUP_NAMES.get(group, {"all": "Your first 50 sentences"}.get(
            group, "The first 50: sentences spoken in Nepali"))
        out += [
            f"<h2>{e(title)}</h2><table><tr><th>Model</th><th>Recordings</th>"
            "<th>Word errors</th><th>Word errors, Devanagari English accepted</th>"
            "<th>Character errors</th><th>English words: English letters</th>"
            "<th>Devanagari</th><th>Wrong or missing</th><th>Language detection right</th>"
            "<th>Seconds per dictation</th></tr>"
        ]
        for model in present:
            s = summary[model][group]
            share = (lambda n: f"{n} ({_percent(n / s.english_words)})") if s.english_words else str
            out.append(
                f"<tr{' class=best' if model == best else ''}><td>{e(model)}</td>"
                f"<td class='n'>{s.recordings}</td><td class='n'>{_percent(s.wer)}</td>"
                # In English sentences, English in Devanagari is not right.
                f"<td class='n'>{'-' if group == 'english' else _percent(s.wer_devanagari_ok)}</td>"
                f"<td class='n'>{_percent(s.cer)}</td><td class='n'>{share(s.english)}</td>"
                f"<td class='n'>{share(s.devanagari)}</td><td class='n'>{share(s.wrong)}</td>"
                f"<td class='n'>{_percent(s.detection)}</td>"
                f"<td class='n'>{s.per_dictation:.2f}</td></tr>"
            )
        out.append("</table>")

    out += [
        "<h2>Example outputs</h2><p class='small'>Word error rate of each output in brackets."
        " The language a model detected is shown when it was wrong."
        f" Only the first {FLEURS_EXAMPLES} FLEURS clips are shown; the results CSV has all.</p>",
        "<table><tr><th>Recording</th><th>Said</th>",
        *(f"<th>{e(m)}</th>" for m in models), "</tr>",
    ]
    by_recording: dict[tuple, dict] = {}
    for row in rows:
        by_recording.setdefault((row["id"], row["speaker"]), {})[row["model"]] = row
    shown_fleurs = 0
    for (sentence_id, speaker), heard in sorted(by_recording.items()):
        first = next(iter(heard.values()))
        if first["group"] == FLEURS:
            shown_fleurs += 1
            if shown_fleurs > FLEURS_EXAMPLES:
                continue
        cells = []
        for model in models:
            row = heard.get(model)
            if row is None:
                cells.append("<td></td>")
                continue
            rate = row["word_errors"] / row["words"] if row["words"] else 0
            wrong = "" if row["detection_right"] else f" <i>(detected {e(row['detected'])})</i>"
            cells.append(f"<td lang='ne'>{e(row['heard'])} <span class='small'>[{rate:.0%}]</span>{wrong}</td>")
        out.append(
            f"<tr><td>{e(sentence_id)}<br><span class='small'>{e(speaker)}</span></td>"
            f"<td lang='ne'>{e(first['reference'])}</td>{''.join(cells)}</tr>"
        )
    out.append("</table>")
    if detection:
        names = [g for g in DETECTION_GROUPS if any(g in m for m in detection.values())]
        out += [
            "<h2>Auto-detect: English or Nepali, per dictation</h2><p class='small'>How often"
            " each way of choosing the language was right, from the language scores of"
            " the baseline. Kurakani uses the last one. Its threshold was chosen on the"
            " first 50 sentences and FLEURS, never on the new sentences.</p>",
            "<table><tr><th>Method</th>"
            + "".join(f"<th>{e(DETECTION_NAMES[g])}</th>" for g in names) + "</tr>",
        ]
        for method, groups in detection.items():
            out.append(f"<tr><td>{e(method)}</td>" + "".join(
                f"<td class='n'>{groups[g][0]} of {groups[g][1]} ({_percent(groups[g][0] / groups[g][1])})</td>"
                if g in groups else "<td></td>" for g in names) + "</tr>")
        out.append("</table>")
    if changes is not None:
        out += [
            "<h2>What the word list changes in plain Nepali</h2><p class='small'>The word list"
            " run over the texts of the FLEURS clips, which are plain Nepali. Each change"
            " should be an English word; any Nepali word here should be taken off the list.</p>",
            "<p lang='ne'>" + (", ".join(
                f"{e(word)} → {e(changed)}" + (f" ({count}×)" if count > 1 else "")
                for (word, changed), count in sorted(changes.items(), key=lambda c: -c[1])
            ) or "Nothing was changed.") + "</p>",
        ]
    out += [
        "<h2>How it is scored</h2><ul class='small'>",
        "<li>Punctuation and case are ignored. Devanagari digits count as 0-9, chandrabindu as"
        " anusvara, and 3,500 as 3500. A number written in words instead of digits counts as"
        " wrong.</li>",
        "<li>English words are the words in English letters in what was said. One counts as"
        " Devanagari if it was written in Devanagari and sounds the same, and as wrong if it"
        " is missing or different. Sounding the same is judged roughly, by the consonants,"
        " so a few wrong words still pass.</li>",
        "<li>Word errors, Devanagari English accepted: the same, but an English word written"
        " in Devanagari that sounds the same counts as right, such as फाइल for file.</li>",
        "<li>Models named “+ list” or “+ Groq” are the same model, with English words put back"
        " in English letters afterwards, by the word list or by Groq. They are scored on your"
        " own recordings only, as FLEURS writes English words in Devanagari.</li>",
        "<li>Language detection only chooses between English and Nepali. Hindi, Marathi and"
        " other close languages count as Nepali. The advice judges detection by the average"
        " of English and Nepali sentences, so a model that always says Nepali gets 50%.</li>",
        "<li>Each recording is transcribed in the language it was spoken in, with the same"
        " settings as Kurakani, without the hint of names. Seconds are measured on this"
        " computer, one model at a time.</li>",
        "</ul></body></html>",
    ]
    return "\n".join(out)
