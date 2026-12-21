"""--record-nepali: read the sentences aloud, one by one, in a window of its own.

A window, because consoles often cannot draw Devanagari. The microphone thread
only stores the level; the window reads it on its own thread.
"""

from pathlib import Path

import numpy as np

from .sentences import SETS, Sentence, read_sentences
from .storage import RATE, recordings_folder, safe_name, save_recording

SHORTEST_SECONDS = 0.5
QUIETEST = 0.01  # the loudest sample must be above this, or nothing was heard

GROUP_HINTS = {
    "nepali": "Nepali",
    "mixed": "Nepali with English words",
    "english": "English with Nepali names",
    "names": "Names, places and brands",
    "holdout": "New set: Nepali with English words",
}


class Session:
    """Which sentence is next, and what happens to each recording. No window code."""

    def __init__(self, folder: Path, speaker: str, todo: list[Sentence], recorder):
        self.folder = folder
        self.speaker = speaker
        self.todo = todo
        self.recorder = recorder
        self.position = 0
        self.recording = False
        self.saved = 0

    @property
    def current(self) -> Sentence | None:
        return self.todo[self.position] if self.position < len(self.todo) else None

    def start(self) -> None:
        if self.current is not None and not self.recording:
            self.recorder.start()
            self.recording = True

    def stop(self) -> str:
        """Saves the recording if it is usable, and says what happened."""
        self.recording = False
        audio = self.recorder.stop()
        seconds = len(audio) / RATE
        loudest = float(np.abs(audio).max()) if len(audio) else 0.0
        if seconds < SHORTEST_SECONDS:
            return f"Too short ({seconds:.1f} s). Press Record, read the whole sentence, then Stop."
        if loudest <= QUIETEST:
            return (
                f"Nothing was heard (loudest sound {loudest:.1%}). Check the microphone, "
                "and that the level bar moves when you speak."
            )
        sentence = self.current
        save_recording(
            self.folder, self.speaker, sentence.id, sentence.group, sentence.language,
            sentence.text, audio, "recorded",
        )
        self.saved += 1
        self.position += 1
        return f"Saved {sentence.id}, {seconds:.1f} s."

    def cancel(self) -> None:
        if self.recording:
            self.recorder.cancel()
            self.recording = False

    def skip(self) -> None:
        self.cancel()
        self.position = min(self.position + 1, len(self.todo))

    def back(self) -> None:
        """To the sentence before, to record it again."""
        self.cancel()
        self.position = max(self.position - 1, 0)


def _devanagari_font(root) -> str:
    import tkinter.font

    families = set(tkinter.font.families(root))
    for family in ("Nirmala UI", "Kohinoor Devanagari", "Devanagari Sangam MN", "Mangal",
                   "Noto Sans Devanagari"):
        if family in families:
            return family
    return "TkDefaultFont"


class Window:
    def __init__(self, session: Session):
        import tkinter as tk

        self.session = session
        self.level = 0.0  # written by the microphone thread, read here
        session.recorder.on_level = self._on_level

        self.root = root = tk.Tk()
        root.title("Kurakani: record Nepali sentences")
        root.geometry("960x460")
        root.minsize(640, 380)
        font = _devanagari_font(root)
        root.configure(padx=28, pady=20)

        self.progress = tk.Label(root, font=(font, 12), fg="#555", anchor="w")
        self.progress.pack(fill="x")
        self.sentence = tk.Label(
            root, font=(font, 30), wraplength=880, justify="left", anchor="w", height=3
        )
        self.sentence.pack(fill="x", pady=(16, 8))
        self.meter = tk.Canvas(root, height=14, highlightthickness=0, bg="#e8e8e8")
        self.meter.pack(fill="x", pady=(8, 4))
        self.status = tk.Label(root, font=(font, 12), anchor="w", justify="left", wraplength=880)
        self.status.pack(fill="x", pady=(4, 16))

        buttons = tk.Frame(root)
        buttons.pack(fill="x")
        self.back_button = tk.Button(buttons, text="◀ Back", width=10, command=self.back,
                                     font=(font, 12), takefocus=0)
        self.back_button.pack(side="left")
        self.record_button = tk.Button(buttons, text="Record", width=14, command=self.toggle,
                                       font=(font, 14, "bold"), takefocus=0)
        self.record_button.pack(side="left", padx=12)
        self.skip_button = tk.Button(buttons, text="Skip ▶", width=10, command=self.skip,
                                     font=(font, 12), takefocus=0)
        self.skip_button.pack(side="left")
        tk.Label(
            buttons, text="Space: record and stop   ←: back   →: skip", fg="#777",
            font=(font, 11),
        ).pack(side="right")

        # The buttons never take the focus, so that Space is not also a button press.
        root.bind("<space>", lambda _: self.toggle())
        root.bind("<Left>", lambda _: self.back())
        root.bind("<Right>", lambda _: self.skip())
        root.bind("<Escape>", lambda _: self.close())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.show("Press Record, read the sentence the way you would normally say it, then Stop.")
        self._draw_level()

    def _on_level(self, level: float) -> None:
        self.level = level  # microphone thread: no window calls here

    def _draw_level(self) -> None:
        width = self.meter.winfo_width()
        share = min(1.0, (self.level * 12) ** 0.5)  # speech is about 0.02 to 0.1
        self.meter.delete("all")
        colour = "#d33" if self.session.recording else "#8a8"
        self.meter.create_rectangle(0, 0, width * share, 14, fill=colour, width=0)
        self.root.after(50, self._draw_level)

    def show(self, status: str = "") -> None:
        session = self.session
        sentence = session.current
        if sentence is None:
            self.progress.config(text=f"{session.speaker}: {session.saved} saved")
            self.sentence.config(text="All done. Thank you!")
            self.record_button.config(state="disabled", text="Record")
        else:
            self.progress.config(
                text=f"{session.position + 1} of {len(session.todo)}  ·  {sentence.id}  ·  "
                f"{GROUP_HINTS[sentence.group]}  ·  {session.speaker}"
            )
            self.sentence.config(text=sentence.text)
            self.record_button.config(
                state="normal", text="Stop" if session.recording else "Record"
            )
        if status:
            self.status.config(text=status)

    def toggle(self) -> None:
        if self.session.current is None:
            return
        if self.session.recording:
            try:
                message = self.session.stop()
            except Exception as exc:  # such as a microphone that was unplugged
                message = f"Could not record: {exc}"
            self.show(message)
        else:
            self.session.start()
            self.show("Recording... press Stop (or Space) when you have finished.")

    def skip(self) -> None:
        self.session.skip()
        self.show("Skipped.")

    def back(self) -> None:
        self.session.back()
        self.show("Record this one again, or press Skip to keep the one you have.")

    def close(self) -> None:
        self.session.cancel()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def record(
    folder: Path, speaker: str | None, again: bool, set_name: str = "first",
    redo: list[str] | None = None,
) -> int:
    from kurakani.audio import AudioError, Recorder
    from kurakani.config import load_config

    sentences = read_sentences(SETS[set_name])
    if redo:
        unknown = [i for i in redo if i not in {s.id for s in sentences}]
        if unknown:
            print(f"Not in this set: {', '.join(unknown)}")
            return 1
    while True:
        try:
            speaker = safe_name(speaker or input("Your name (saved with the recordings): "))
            break
        except ValueError as exc:
            print(exc)
            speaker = None
    place = recordings_folder(folder, speaker)
    if redo:
        todo = [s for s in sentences if s.id in redo]
    else:
        todo = [s for s in sentences if again or not (place / f"{s.id}.wav").exists()]
    if not todo:
        print(f"{speaker} has recorded all {len(sentences)} sentences. Use --again to redo them.")
        return 0

    config = load_config()  # only read: the microphone chosen in Kurakani
    recorder = Recorder(config.preroll_ms, microphone=config.microphone)
    try:
        recorder.open()
    except AudioError as exc:
        print(exc)
        return 1
    print(f"{len(todo)} sentences to record. A window opens; the recordings go to {place}")
    session = Session(folder, speaker, todo, recorder)
    try:
        Window(session).run()
    finally:
        recorder.close()
    print(f"{session.saved} recordings saved for {speaker}.")
    return 0

