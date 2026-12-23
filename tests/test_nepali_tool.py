"""The Nepali test tool for developers (tools/nepali): scoring, sentences, import, report."""

import importlib.util
import os
import tempfile
import unittest
import wave
from unittest import mock
from pathlib import Path

import numpy as np

from tools.nepali import fleurs, models, report, scoring, storage
from tools.nepali.importing import plan_import
from tools.nepali.scoring import (
    DEVANAGARI, ENGLISH, WRONG, char_errors, choose_language, english_words, normalize,
    word_errors,
)
from tools.nepali.sentences import (
    GROUPS, Sentence, find_sentence, guess_group, read_sentences,
)


def can_open_audio_files() -> bool:
    """The builds of the app have a single file in place of PyAV (installer/stubs)."""
    av = importlib.util.find_spec("av")
    return (
        importlib.util.find_spec("faster_whisper") is not None
        and av is not None and av.submodule_search_locations is not None
    )


def results_of(reference, heard):
    return [(w.word, w.result) for w in english_words(reference, heard)]


class Normalizing(unittest.TestCase):
    def test_punctuation_case_and_digits(self):
        self.assertEqual(normalize("भोलि बिहान १० बजे Meeting छ, ढिलो नगर्नू।"),
                         "भोलि बिहान 10 बजे meeting छ ढिलो नगर्नू")
        self.assertEqual(normalize("टिकट ३,५०० रुपैयाँ?"), "टिकट 3500 रुपैयां")
        self.assertEqual(normalize("Sita's Wi-Fi!"), "sitas wifi")

    def test_invisible_joiners_are_dropped(self):
        self.assertEqual(normalize("पर\u094d\u200dयो"), normalize("पर्यो"))

    def test_vowel_signs_stay(self):
        self.assertEqual(normalize("गर्नुपर्ला"), "गर्नुपर्ला")


class Errors(unittest.TestCase):
    def test_words(self):
        reference = "भोलि बिहान meeting छ"
        self.assertEqual(word_errors(reference, "भोलि बिहान meeting छ।"), (0, 4))
        self.assertEqual(word_errors(reference, "भोलि बिहान मिटिङ छ"), (1, 4))  # substituted
        self.assertEqual(word_errors(reference, "भोलि meeting छ"), (1, 4))  # missing
        self.assertEqual(word_errors(reference, "भोलि बिहान बिहान meeting छ"), (1, 4))  # extra
        self.assertEqual(word_errors(reference, ""), (4, 4))
        self.assertAlmostEqual(word_errors(reference, "भोलि").rate, 0.75)

    def test_characters(self):
        self.assertEqual(char_errors("abc", "abd"), (1, 3))
        self.assertEqual(char_errors("नगर्नू", "नगर्नु"), (1, 6))

    def test_alignment(self):
        self.assertEqual(
            scoring.align(list("abc"), list("axcd")),
            [("ok", 0, 0), ("sub", 1, 1), ("ok", 2, 2), ("ins", None, 3)],
        )


class EnglishWords(unittest.TestCase):
    def test_kept_in_english_letters(self):
        self.assertEqual(
            results_of("आज office मा internet slow छ।", "आज office मा Internet slow छ"),
            [("office", ENGLISH), ("internet", ENGLISH), ("slow", ENGLISH)],
        )

    def test_written_in_devanagari(self):
        self.assertEqual(
            results_of(
                "मेरो laptop फेरि hang भयो, restart गर्नुपर्ला।",
                "मेरो ल्यापटप फेरि ह्याङ भयो रिस्टार्ट गर्नुपर्ला",
            ),
            [("laptop", DEVANAGARI), ("hang", DEVANAGARI), ("restart", DEVANAGARI)],
        )
        self.assertEqual(
            results_of("आज मलाई headache भइरहेको छ", "आज मलाई हेडेक भइरहेको छ"),
            [("headache", DEVANAGARI)],
        )

    def test_missing_or_different_is_wrong(self):
        self.assertEqual(
            results_of("WiFi को password के हो?", "को पासवर्ड के हो"),
            [("wifi", WRONG), ("password", DEVANAGARI)],
        )
        self.assertEqual(results_of("यो file पठाऊ", "यो किताब पठाऊ"), [("file", WRONG)])

    def test_joined_or_split_with_a_nepali_word(self):
        self.assertEqual(
            results_of("WiFi को password के हो?", "वाइफाइको पासवर्ड के हो"),
            [("wifi", DEVANAGARI), ("password", DEVANAGARI)],
        )
        found = english_words("यो video Facebook मा post गर", "यो भिडियो फेस बुकमा पोस्ट गर")
        self.assertEqual(found[1][:3], ("facebook", DEVANAGARI, "फेसबुकमा"))
        self.assertEqual(
            results_of("eSewa बाट पठाएँ, Khalti मा हेर", "इसेवाबाट पठाएँ खल्तीमा हेर"),
            [("esewa", DEVANAGARI), ("khalti", DEVANAGARI)],
        )

    def test_names_in_english_sentences(self):
        self.assertEqual(
            results_of("I will reach Thamel soon.", "I will reach ठमेल soon"),
            [("i", ENGLISH), ("will", ENGLISH), ("reach", ENGLISH), ("thamel", DEVANAGARI),
             ("soon", ENGLISH)],
        )

    def test_scripts(self):
        self.assertEqual(scoring.script("meeting"), "latin")
        self.assertEqual(scoring.script("मिटिङ"), "devanagari")
        self.assertEqual(scoring.script("10"), "other")


class Detection(unittest.TestCase):
    def test_only_english_or_nepali(self):
        self.assertEqual(choose_language({"en": 0.9, "ne": 0.05}), "en")
        self.assertEqual(choose_language({"hi": 0.6, "en": 0.3}), "ne")  # Hindi counts
        self.assertEqual(choose_language({"en": 0.4, "hi": 0.25, "mr": 0.2, "ne": 0.1}), "ne")
        self.assertEqual(choose_language({"en": 0.4, "ja": 0.35, "ne": 0.2}), "en")


class Sentences(unittest.TestCase):
    def setUp(self):
        self.sentences = read_sentences()

    def test_the_groups(self):
        counts = {}
        for sentence in self.sentences:
            counts[sentence.group] = counts.get(sentence.group, 0) + 1
        self.assertEqual(counts, {"nepali": 10, "mixed": 25, "english": 10, "names": 5})
        self.assertEqual(len({s.id for s in self.sentences}), 50)
        self.assertEqual(self.sentences[10].id, "mixed-01")

    def test_scripts_fit_the_groups(self):
        for sentence in self.sentences:
            kinds = {scoring.script(w) for w in scoring.words(sentence.text)}
            with self.subTest(sentence.id):
                if sentence.group == "nepali":
                    self.assertNotIn("latin", kinds)
                elif sentence.group == "english":
                    self.assertNotIn("devanagari", kinds)
                elif sentence.group == "mixed":
                    self.assertTrue({"latin", "devanagari"} <= kinds)
                else:
                    self.assertIn("devanagari", kinds)
                self.assertEqual(sentence.language, "en" if sentence.group == "english" else "ne")

    def test_find_and_guess(self):
        self.assertEqual(find_sentence("wifi को PASSWORD के हो", self.sentences).id, "mixed-14")
        self.assertIsNone(find_sentence("नयाँ वाक्य", self.sentences))
        self.assertEqual(guess_group("नयाँ वाक्य"), "nepali")
        self.assertEqual(guess_group("नयाँ phone"), "mixed")
        self.assertEqual(guess_group("A new phone"), "english")

    def test_mistakes_in_the_file_are_named(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "list.txt")
            path.write_text("[nepali]\nएक\n[hindi]\nदो\n", "utf-8")
            with self.assertRaisesRegex(ValueError, "line 3: unknown group"):
                read_sentences(path)


def write_tone(path: Path, rate=16_000, channels=1, seconds=1.0):
    samples = (np.sin(np.arange(int(rate * seconds)) / 10) * 8000).astype("<i2")
    with wave.open(str(path), "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(np.repeat(samples, channels).tobytes())


class Importing(unittest.TestCase):
    def setUp(self):
        self.sentences = read_sentences()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.source = Path(temporary.name)

    def touch(self, *names):
        for name in names:
            (self.source / name).write_bytes(b"")

    def test_text_beside_each_file(self):
        self.touch("a.ogg", "b.m4a")
        (self.source / "a.txt").write_text("WiFi को password के हो?", "utf-8")
        (self.source / "b.txt").write_text("\ufeffएउटा नयाँ वाक्य", "utf-8")
        planned, problems = plan_import(self.source, self.sentences)
        self.assertEqual(problems, [])
        self.assertEqual([p.sentence.id for p in planned], ["mixed-14", "imported-b"])
        self.assertEqual(planned[1].sentence, Sentence("imported-b", "nepali", "ne", "एउटा नयाँ वाक्य"))

    def test_sentence_id_as_name(self):
        self.touch("names-02.mp3", "English-03.WAV")
        planned, problems = plan_import(self.source, self.sentences)
        self.assertEqual(problems, [])
        self.assertEqual([p.sentence.id for p in planned], ["english-03", "names-02"])

    def test_one_list_in_the_order_of_the_files(self):
        self.touch("PTT-2.opus", "PTT-10.opus", "PTT-1.opus")
        (self.source / "sentences.txt").write_text(
            "# from Sita\n[mixed]\nWiFi को password के हो?\n\nनयाँ वाक्य\nI have a new phone\n",
            "utf-8",
        )
        planned, problems = plan_import(self.source, self.sentences)
        self.assertEqual(problems, [])
        self.assertEqual(
            [(p.audio.name, p.sentence.id, p.sentence.group) for p in planned],
            [("PTT-1.opus", "mixed-14", "mixed"), ("PTT-2.opus", "imported-ptt-2", "nepali"),
             ("PTT-10.opus", "imported-ptt-10", "english")],
        )

    def test_files_without_text_are_named(self):
        self.touch("1.ogg", "2.ogg", "notes.pdf")
        (self.source / "list.txt").write_text("एक वाक्य\n", "utf-8")
        planned, problems = plan_import(self.source, self.sentences)
        self.assertEqual(planned, [])
        self.assertIn("list.txt has 1 sentences, but 2 audio files have no text of their own",
                      problems)
        self.assertIn("no text for 2.ogg", problems)

    @unittest.skipUnless(can_open_audio_files(), "needs faster-whisper and PyAV")
    def test_import_converts_to_16_khz_mono(self):
        from tools.nepali.importing import import_folder

        write_tone(self.source / "mixed-01.wav", rate=44_100, channels=2, seconds=2.0)
        with tempfile.TemporaryDirectory() as data:
            import_folder(self.source, Path(data), "sita", self.sentences)
            [recording] = storage.list_recordings(Path(data))
            self.assertEqual((recording.key, recording.group, recording.source),
                             ("sita/mixed-01", "mixed", "mixed-01.wav"))
            self.assertAlmostEqual(recording.seconds, 2.0, places=1)
            self.assertEqual(len(storage.read_wav(recording.wav)), 32_000)


class FakeMicrophone:
    def __init__(self):
        self.audio = np.zeros(0, np.float32)
        self.started = self.cancelled = 0
        self.on_level = None

    def start(self):
        self.started += 1

    def stop(self):
        return self.audio

    def cancel(self):
        self.cancelled += 1


class Recording(unittest.TestCase):
    def setUp(self):
        from tools.nepali.recording import Session

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.microphone = FakeMicrophone()
        self.session = Session(self.folder, "sita", read_sentences()[:3], self.microphone)

    def say(self, seconds, loudness=0.3):
        self.session.start()
        self.microphone.audio = np.full(int(seconds * 16_000), loudness, np.float32)
        return self.session.stop()

    def test_saved_and_next(self):
        self.assertEqual(self.say(2.0), "Saved nepali-01, 2.0 s.")
        self.assertEqual(self.session.current.id, "nepali-02")
        [saved] = storage.list_recordings(self.folder)
        self.assertEqual((saved.key, saved.source, saved.seconds), ("sita/nepali-01", "recorded", 2.0))

    def test_too_short_or_silent_says_which(self):
        self.assertIn("Too short (0.2 s)", self.say(0.2))
        self.assertIn("Nothing was heard (loudest sound 0.5%)", self.say(2.0, loudness=0.005))
        self.assertEqual(self.session.current.id, "nepali-01")
        self.assertEqual(storage.list_recordings(self.folder), [])

    def test_skip_back_and_end(self):
        self.session.start()
        self.session.skip()  # while recording: thrown away
        self.assertEqual((self.microphone.cancelled, self.session.recording), (1, False))
        self.assertEqual(self.session.current.id, "nepali-02")
        self.session.back()
        self.session.back()
        self.assertEqual(self.session.current.id, "nepali-01")
        for _ in range(4):
            self.session.skip()
        self.assertIsNone(self.session.current)
        self.session.start()
        self.assertEqual(self.microphone.started, 1)  # nothing left to record


class Storage(unittest.TestCase):
    def test_wav_round_trip(self):
        audio = np.linspace(-1, 1, 16_000, dtype=np.float32)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "a.wav")
            storage.write_wav(path, audio)
            self.assertLess(np.abs(storage.read_wav(path) - audio).max(), 1e-3)
            write_tone(path, rate=8_000)
            with self.assertRaisesRegex(ValueError, "not 16 kHz"):
                storage.read_wav(path)

    def test_never_inside_the_project(self):
        with self.assertRaisesRegex(ValueError, "inside the project"):
            storage.data_folder(str(storage.PROJECT / "recordings"))
        self.assertEqual(storage.DEFAULT_FOLDER.name, "kurakani-nepali")
        self.assertNotIn(storage.PROJECT, storage.data_folder().parents)

    def test_speaker_names(self):
        self.assertEqual(storage.safe_name(" Sita Rai "), "Sita-Rai")
        self.assertEqual(storage.safe_name("सीता"), "सीता")
        with self.assertRaises(ValueError):
            storage.safe_name("../")


class Models(unittest.TestCase):
    def test_licences(self):
        self.assertTrue(models.licence_allows("MIT"))
        self.assertTrue(models.licence_allows("apache-2.0"))
        self.assertFalse(models.licence_allows("cc-by-nc-4.0"))
        self.assertFalse(models.licence_allows(None))

    def test_only_what_conversion_needs(self):
        files = ["config.json", "model.safetensors", "ggml/x-f16.bin", "mlx-4bit/config.json",
                 "mlx-4bit/weights.safetensors", "eval/summary.json", "tokenizer.json",
                 "README.md", "preprocessor_config.json"]
        self.assertEqual(
            models.files_to_fetch(models.MODELS[2], files),
            ["config.json", "model.safetensors", "tokenizer.json", "preprocessor_config.json"],
        )
        ready = ["config.json", "model.bin", "vocabulary.json", "README.md"]
        self.assertEqual(models.files_to_fetch(models.MODELS[0], ready),
                         ["config.json", "model.bin", "vocabulary.json"])


def recording(sentence_id, group, text, speaker="sita"):
    return storage.Recording(speaker, sentence_id, group, GROUPS[group], text,
                             Path(f"{sentence_id}.wav"), 2.0, "recorded")


RECORDINGS = [
    recording("nepali-01", "nepali", "भोलि कति बजे निस्कने हो?"),
    recording("mixed-01", "mixed", "भोलि meeting छ"),
    recording("english-01", "english", "I will reach Thamel soon."),
]


def heard(text, detected, seconds=1.0):
    return {"text": text, "detected": detected, "seconds": seconds}


def rows_for(outputs):
    """outputs: model -> three (text, detected) pairs, in the order of RECORDINGS."""
    return [
        report.score(r, model, heard(*answer))
        for model, answers in outputs.items() for r, answer in zip(RECORDINGS, answers)
    ]


class Reporting(unittest.TestCase):
    def test_scores_per_group(self):
        rows = rows_for({"baseline": [
            ("भोलि, कति बजे निस्कने हो", "ne"), ("भोलि मिटिङ छ", "en"),
            ("I will reach Thamel soon", "en"),
        ]})
        summary = report.summarize(rows)["baseline"]
        self.assertEqual(summary["nepali"].wer, 0.0)
        self.assertAlmostEqual(summary["mixed"].wer, 1 / 3)
        self.assertEqual((summary["mixed"].english, summary["mixed"].devanagari), (0, 1))
        self.assertEqual(summary["mixed"].detection, 0.0)
        self.assertEqual(summary[report.SPOKEN_NEPALI].recordings, 2)
        self.assertAlmostEqual(summary[report.ALL].detection, 2 / 3)
        self.assertEqual(rows[1]["english_words"], "meeting=मिटिङ")

    def test_one_model_is_enough(self):
        rows = rows_for({
            "baseline": [("भोलि कहाँ", "ne"), ("भोलि मिटिङ छ", "ne"), ("I will reach Thamel soon", "en")],
            "ngo-v2": [("भोलि कति बजे निस्कने हो", "ne"), ("भोलि meeting छ", "ne"),
                       ("I will reach Thamel soon", "en")],
        })
        advice = report.recommend(report.summarize(rows), "baseline", {}, speakers=1)
        self.assertIn("Best for Nepali: ngo-v2", advice[0])
        self.assertIn("ngo-v2 wrote 100.0% of the English words", advice[1])
        self.assertIn("about as well as the baseline", advice[2])
        self.assertIn("Recommendation: Use only ngo-v2", advice[3])
        self.assertIn("by 1 speaker.", advice[-1])

    def test_two_models_and_slower(self):
        rows = rows_for({
            "baseline": [("भोलि कहाँ", "ne"), ("भोलि मिटिङ छ", "en"), ("I will reach Thamel soon", "en")],
            "ngo-v3": [("भोलि कति बजे निस्कने हो", "ne"), ("भोलि meeting छ", "ne"),
                       ("आई विल रिच ठमेल सुन", "en")],
        })
        for row in rows:
            row["seconds"] = 3.0 if row["model"] == "ngo-v3" else 1.0
        advice = report.recommend(
            report.summarize(rows), "baseline", {"baseline": 1000, "ngo-v3": 2000}, speakers=3
        )
        self.assertIn("No Nepali model handles English sentences as well", advice[2])
        self.assertIn(
            "Use ngo-v3 for Nepali and keep baseline for English. Auto-detect chooses between "
            "them", advice[3],
        )
        self.assertIn("about 3,000 MB", advice[3])
        self.assertIn("3.0 times slower", advice[4])

    def test_baseline_stays(self):
        rows = rows_for({
            "baseline": [("भोलि कति बजे निस्कने हो", "ne"), ("भोलि meeting छ", "ne"),
                         ("I will reach Thamel soon", "en")],
            "himalaya": [("भोलि कहाँ", "ne"), ("भोलि मिटिङ छ", "ne"), ("आई विल", "ne")],
        })
        advice = report.recommend(report.summarize(rows), "baseline", {}, speakers=1)
        self.assertIn("himalaya never detected English", advice[3])
        self.assertIn("Recommendation: Keep the current model", advice[4])

    def test_files_are_written(self):
        rows = rows_for({"baseline": [
            ("भोलि <b>कति</b>", "ne"), ("भोलि मिटिङ छ", "ne"), ("I will reach Thamel soon", "en"),
        ]})
        with tempfile.TemporaryDirectory() as folder:
            paths = report.write_report(
                Path(folder), rows, ["baseline"], "baseline", {"baseline": 900},
                {"baseline": {"repo": "x/y", "licence": "mit", "size_mb": 800}},
            )
            page = paths[0].read_text("utf-8")
            self.assertIn("&lt;b&gt;कति&lt;/b&gt;", page)  # escaped
            self.assertIn("Nepali with English words", page)
            self.assertIn("900 MB", page)
            self.assertTrue(paths[1].read_text("utf-8-sig").startswith("model,speaker,id,group"))
            self.assertIn("baseline,mixed,1,", paths[2].read_text("utf-8-sig"))


def fleurs_clip(sentence, file, text):
    return storage.Recording("FLEURS", f"fleurs-{sentence}-{file}", "fleurs", "ne", text,
                             Path(f"{file}.wav"), 5.0, "FLEURS")


class Fleurs(unittest.TestCase):
    LIST = (
        "1904\t111.wav\tयद्यपि, 25 देखि 30 वर्ष।\tयद्यपि 25 देखि 30 वर्ष\tय द\t124800\tMALE\n"
        "1904\t222.wav\tयद्यपि, 25 देखि 30 वर्ष।\tx\tx\t99000\tMALE\n"
        "1905\t333.wav\tकाठमाडौं ठूलो छ।\tx\tx\t80000\tFEMALE\n"
        "broken line\n"
    )

    def test_list_and_choice(self):
        clips = fleurs.read_list(self.LIST)
        self.assertEqual([c.file for c in clips], ["111.wav", "222.wav", "333.wav"])
        self.assertEqual(clips[0].text, "यद्यपि, 25 देखि 30 वर्ष।")
        self.assertEqual(clips[0].samples, 124800)
        # different sentences come before a second reader of the same sentence
        self.assertEqual([c.file for c in fleurs.choose(clips, 2)], ["111.wav", "333.wav"])
        self.assertEqual(len(fleurs.choose(clips, 0)), 3)
        self.assertEqual(fleurs.clip_id(clips[2]), "fleurs-1905-333")

    def test_choice_is_spread(self):
        clips = [fleurs.Clip(str(n), f"{n}.wav", "क", 1) for n in range(100)]
        chosen = [int(c.sentence) for c in fleurs.choose(clips, 4)]
        self.assertEqual(chosen, [0, 25, 50, 75])

    @unittest.skipUnless(can_open_audio_files(), "needs faster-whisper and PyAV")
    def test_clips_are_read_from_the_archive(self):
        import tarfile
        with tempfile.TemporaryDirectory() as temporary:
            temporary = Path(temporary)
            tone = temporary / "tone.wav"
            storage.write_wav(tone, np.sin(np.arange(16000) / 5).astype(np.float32) * 0.3)
            archive = temporary / "test.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                tar.add(tone, "test/333.wav")
                tar.add(tone, "test/../../evil.wav")  # must not be written anywhere
            clips = fleurs.read_list(self.LIST)
            data = temporary / "data"
            self.assertEqual(fleurs.import_clips(data, archive, [clips[2]]), 1)
            found = storage.list_recordings(data)
            self.assertEqual([(r.speaker, r.id, r.group, r.language) for r in found],
                             [("FLEURS", "fleurs-1905-333", "fleurs", "ne")])
            self.assertEqual(found[0].seconds, 1.0)
            self.assertFalse((temporary / "evil.wav").exists())

    def test_report_keeps_fleurs_apart(self):
        extra = [fleurs_clip("1", "a", "काठमाडौं ठूलो छ"), fleurs_clip("2", "b", "नदी लामो छ")]
        rows = rows_for({
            "baseline": [("भोलि कहाँ", "ne"), ("भोलि मिटिङ छ", "ne"), ("I will reach Thamel soon", "en")],
            "ngo-v2": [("भोलि कति बजे निस्कने हो", "ne"), ("भोलि meeting छ", "ne"),
                       ("I will reach Thamel soon", "en")],
        })
        rows += [report.score(extra[0], "baseline", heard("काठमाडौं ठूलो छ", "ne")),
                 report.score(extra[1], "baseline", heard("नदी छ", "hi")),
                 report.score(extra[0], "ngo-v2", heard("काठमाडौं ठूलो", "ne")),
                 report.score(extra[1], "ngo-v2", heard("नदी लामो छ", "ne"))]
        summary = report.summarize(rows)
        self.assertEqual(summary["baseline"][report.ALL].recordings, 3)
        self.assertEqual(summary["baseline"][report.SPOKEN_NEPALI].recordings, 2)
        self.assertEqual(summary["baseline"]["fleurs"].recordings, 2)
        advice = report.recommend(summary, "baseline", {}, speakers=1)
        self.assertIn("Best for Nepali: ngo-v2", advice[0])
        self.assertIn("On the 2 FLEURS clips (read Nepali, other voices) the best is baseline", advice[1])
        with tempfile.TemporaryDirectory() as folder:
            page = report.write_report(Path(folder), rows, ["baseline", "ngo-v2"], "baseline",
                                       {}, {})[0].read_text("utf-8")
        self.assertIn("FLEURS: read Nepali by other voices", page)
        self.assertIn("1 speaker ·", page)  # FLEURS is not counted as your speaker

    def test_only_fleurs(self):
        clip = fleurs_clip("1", "a", "काठमाडौं ठूलो छ")
        rows = [report.score(clip, "baseline", heard("काठमाडौं ठूलो छ", "ne")),
                report.score(clip, "ngo-v2", heard("काठमाडौं", "ne"))]
        advice = report.recommend(report.summarize(rows), "baseline", {}, speakers=0)
        self.assertIn("FLEURS clips (none of your own yet)", advice[0])
        self.assertIn("Keep the current model", " ".join(advice))


class ReportFixes(unittest.TestCase):
    """Cases from the first real run, on 2026-12-21."""

    def test_a_nepali_word_of_the_sentence_is_not_an_english_word(self):
        found = english_words("त्यो file मलाई email मा पठाइदेऊ न।", "त्यो फाइल मलाई इमेलमा पठाइदेऊ न")
        self.assertEqual([w[:3] for w in found],
                         [("file", DEVANAGARI, "फाइल"), ("email", DEVANAGARI, "इमेलमा")])
        found = english_words("WiFi को password के हो?", "वाइफाईको पासपोर्ट को के हो")
        self.assertEqual(found[1][:3], ("password", WRONG, "को"))

    def test_sounding_alike_is_stricter(self):
        self.assertTrue(scoring.sounds_alike("password", "पासवर्ड"))
        self.assertFalse(scoring.sounds_alike("password", "पासपोर्ट"))  # passport
        self.assertFalse(scoring.sounds_alike("file", "तुफहीमोलाइ"))
        self.assertFalse(scoring.sounds_alike("account", "एक"))
        self.assertFalse(scoring.sounds_alike("the", "ट्राफिक"))
        for english, written in [("please", "प्लिज"), ("design", "डिजाइन"), ("closed", "क्लोज"),
                                 ("message", "म्यासेज"), ("large", "लार्ज"), ("really", "रियल्ली"),
                                 ("client", "क्लाइन्टसंग"), ("hang", "ह्याङ"), ("bank", "ब्याङ्क")]:
            self.assertTrue(scoring.sounds_alike(english, written), english)

    def test_devanagari_english_accepted(self):
        lenient = scoring.word_errors_devanagari_ok
        self.assertEqual(lenient("त्यो file मलाई email मा पठाइदेऊ न।", "त्यो फाइल मलाई इमेलमा पठाइदेऊ न"),
                         scoring.Errors(0, 7))
        self.assertEqual(lenient("WiFi को password के हो?", "वाइफाइको पासवर्ड के हो"), scoring.Errors(0, 5))
        self.assertEqual(lenient("यो video Facebook मा post गर", "यो भिडियो फेस बुकमा पोस्ट गर"),
                         scoring.Errors(0, 6))
        self.assertEqual(lenient("भोलि meeting छ", "भोलि meeting छ"), scoring.Errors(0, 3))
        self.assertEqual(lenient("भोलि meeting छ", "भोलि मिटिङ"), scoring.Errors(1, 3))
        rows = rows_for({"baseline": [("भोलि कति बजे निस्कने हो", "ne"), ("भोलि मिटिङ छ", "ne"),
                                      ("I will reach Thamel soon", "en")]})
        mixed = report.summarize(rows)["baseline"]["mixed"]
        self.assertAlmostEqual(mixed.wer, 1 / 3)
        self.assertEqual(mixed.wer_devanagari_ok, 0.0)

    def test_lighter_model_and_detection_that_always_says_nepali(self):
        rows = rows_for({
            "baseline": [("भोलि कहाँ", "ne"), ("भोलि मिटिङ छ", "en"), ("I will reach Thamel soon", "en")],
            "ngo-v3": [("भोलि कति बजे निस्कने हो", "ne"), ("भोलि मिटिङ छ", "ne"),
                       ("आई विल रिच ठमेल सुन", "ne")],
            "ngo-v2": [("भोलि कति बजे निस्कने हो", "ne"), ("भोलि मिटिङ छ", "ne"),
                       ("आई विल रिच ठमेल सुन", "ne")],
        })
        for row in rows:
            row["seconds"] = 2.0 if row["model"] == "ngo-v3" else 1.0
        memory = {"baseline": 1600, "ngo-v2": 1600, "ngo-v3": 3900}
        summary = report.summarize(rows)
        self.assertEqual(report.detection_balance(summary["ngo-v2"]), 0.5)  # not 2 / 3
        self.assertEqual(report.detection_balance(summary["baseline"]), 0.75)
        text = " ".join(report.recommend(summary, "baseline", memory, speakers=3))
        self.assertIn("ngo-v2 is nearly as good", text)
        self.assertIn("needs 2,300 MB less memory and is 2.0 times faster", text)
        self.assertIn("ngo-v3, ngo-v2 never detected English", text)
        self.assertIn("Use ngo-v2 for Nepali and keep baseline for English. Auto-detect", text)


class FakeResponse:
    def __init__(self, status, answer="", headers=None):
        self.status_code, self.headers, self.text = status, headers or {}, answer
        self._answer = answer

    def json(self):
        return {"choices": [{"message": {"content": self._answer}, "finish_reason": "stop"}]}


class FakeSession:
    def __init__(self, responses):
        self.responses, self.sent = list(responses), []

    def post(self, url, json, timeout, headers):
        self.sent.append((url, json, headers))
        return self.responses.pop(0)


class EnglishLetters(unittest.TestCase):
    TABLE = {}

    @classmethod
    def setUpClass(cls):
        from tools.nepali import english_letters
        cls.letters = english_letters
        cls.TABLE = english_letters.read_words()

    def convert(self, text):
        return self.letters.to_english_letters(text, self.TABLE)

    def test_words_endings_and_punctuation(self):
        self.assertEqual(self.convert("त्यो फाइल मलाई इमेलमा पठाइदेऊ न।"),
                         "त्यो file मलाई email मा पठाइदेऊ न।")
        self.assertEqual(self.convert("वाइफाईको पासवर्ड के हो?"), "WiFi को password के हो?")
        self.assertEqual(self.convert("यो भिडियो फेस बुकमा पोस्ट गर"), "यो video Facebook मा post गर")
        self.assertEqual(self.convert("फोनहरूलाई रिस्टार्टगर्नु"), "phone हरूलाई restart गर्नु")
        self.assertEqual(self.convert("फाइलहरूलाई"), "files लाई")  # the list has the plural
        self.assertEqual(self.convert("ईमेल, मिटिंग"), "email, meeting")  # other spellings

    def test_nepali_is_left_alone(self):
        for text in ["म बस चढेर घर जान्छु।", "उ मेरो पास बस्छ।", "जब म आउँछु, की तिमी?",
                     "कलम र मल ल्याउ"]:
            self.assertEqual(self.convert(text), text)

    def test_the_list_file(self):
        table = self.TABLE
        self.assertGreater(len(table), 250)
        for nepali in ["बस", "पास", "की", "जब", "मल", "सुअर", "अस्पताल", "कलम"]:
            self.assertNotIn(self.letters.fold(nepali), table, nepali)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "words.txt"
            path.write_text("# a comment\n[group]\nemail = इमेल, ईमेल\n", "utf-8")
            self.assertEqual(self.letters.read_words(path), {"इमेल": "email"})
            path.write_text("email\n", "utf-8")
            with self.assertRaises(ValueError):
                self.letters.read_words(path)

    def test_groq_waits_at_the_limit_and_sends_only_text(self):
        waits = []
        session = FakeSession([FakeResponse(429, headers={"retry-after": "2"}),
                               FakeResponse(200, "त्यो file <think>x</think>")])
        groq = self.letters.GroqLetters("test-key", session=session, wait=waits.append)
        text, _ = groq.convert("त्यो फाइल")
        self.assertEqual(text, "त्यो file")
        self.assertEqual(waits, [2.0])
        url, body, headers = session.sent[0]
        self.assertTrue(url.endswith("/chat/completions"))
        self.assertEqual(body["messages"][1]["content"], "त्यो फाइल")
        self.assertNotIn("test-key", repr(body))
        self.assertEqual(headers["Authorization"], "Bearer test-key")
        groq = self.letters.GroqLetters("bad", session=FakeSession([FakeResponse(401)]))
        with self.assertRaises(RuntimeError):
            groq.convert("फाइल")

    def test_groq_needs_its_own_key(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(self.letters.GroqLetters.from_environment())
        with mock.patch.dict("os.environ", {"KURAKANI_NEPALI_GROQ_KEY": " k "}):
            self.assertEqual(self.letters.GroqLetters.from_environment()._key, "k")

    def test_compare_scores_the_conversions(self):
        from tools.nepali import compare
        own = recording("mixed-03", "mixed", "त्यो file मलाई email मा पठाइदेऊ न।")
        extra = fleurs_clip("1", "a", "यो फोन राम्रो छ")
        heard = {name: {own.key: heard_result("त्यो फाइल मलाई इमेलमा पठाइदेऊ न"),
                        extra.key: heard_result("यो फोन राम्रो छ")}
                 for name in ("baseline", "ngo-v2")}

        class FakeGroq:
            model = "fake"

            def convert(self, text):
                return text.replace("फाइल", "file"), 0.5

        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "results").mkdir()
            with mock.patch("tools.nepali.english_letters.GroqLetters.from_environment",
                            return_value=FakeGroq()):
                rows, variants, changes = compare._converted(
                    Path(folder), [own, extra], heard, ("list", "groq"), fresh=False)
            self.assertEqual(sorted(variants), ["ngo-v2 + Groq", "ngo-v2 + list"])
            by_model = {row["model"]: row for row in rows}
            self.assertEqual(len(rows), 2)  # your own recording only, not FLEURS
            self.assertEqual(by_model["ngo-v2 + list"]["word_errors"], 0)
            self.assertEqual(by_model["ngo-v2 + list"]["english"], 2)
            self.assertEqual(by_model["ngo-v2 + Groq"]["english"], 1)
            self.assertEqual(by_model["ngo-v2 + Groq"]["seconds"], 1.5)
            self.assertEqual(changes, {("फोन", "phone"): 1})
            # Without a key, the saved answers are used and nothing is sent.
            with mock.patch("tools.nepali.english_letters.GroqLetters.from_environment",
                            return_value=None):
                rows, variants, _ = compare._converted(
                    Path(folder), [own, extra], heard, ("groq",), fresh=False)
            self.assertEqual(list(variants), ["ngo-v2 + Groq"])
            self.assertEqual(rows[0]["english"], 1)
            heard["ngo-v2"][own.key] = heard_result("नयाँ फाइल")  # a text Groq has not seen
            with mock.patch("tools.nepali.english_letters.GroqLetters.from_environment",
                            return_value=None):
                rows, variants, _ = compare._converted(
                    Path(folder), [own, extra], heard, ("groq",), fresh=False)
            self.assertEqual((rows, variants), ([], {}))


def heard_result(text):
    return {"text": text, "detected": "ne", "seconds": 1.0}


class HonestTest(unittest.TestCase):
    """The hold-out test: a frozen word list, new sentences, auto-detect."""

    def test_the_word_list_is_frozen(self):
        from tools.nepali import english_letters
        path = english_letters.WORDS_PATH
        self.assertEqual(path.name, "english-words-v1.txt")
        table = english_letters.read_words()
        self.assertGreater(len({v for v in table.values()}), 1000)
        for nepali in ["केवल", "गुड", "जुन", "पेट", "सुन", "कम", "चिज", "बस", "पास", "फुल", "मोड"]:
            self.assertNotIn(english_letters.fold(nepali), table, nepali)
        with tempfile.TemporaryDirectory() as folder:
            changed = Path(folder) / path.name
            changed.write_bytes(path.read_bytes() + b"oops = \xe0\xa4\x89\n")
            with self.assertRaises(ValueError):
                english_letters.read_words(changed)

    def test_the_new_sentences(self):
        from tools.nepali.sentences import NEW_SENTENCES_PATH, SETS
        new = read_sentences(NEW_SENTENCES_PATH)
        self.assertEqual(len(new), 25)
        self.assertEqual({s.group for s in new}, {"holdout"})
        self.assertEqual(new[0].id, "holdout-01")
        self.assertEqual(SETS["new"], NEW_SENTENCES_PATH)
        first = {w for s in read_sentences() for w in scoring.words(s.text) if scoring.script(w) == "latin"}
        for sentence in new:
            kinds = {scoring.script(w) for w in scoring.words(sentence.text)}
            self.assertTrue({"latin", "devanagari"} <= kinds, sentence.id)
            latin = {w for w in scoring.words(sentence.text) if scoring.script(w) == "latin"}
            self.assertFalse(latin & first, sentence.id)

    def test_auto_language(self):
        self.assertEqual(scoring.auto_language(0.99), "en")
        self.assertEqual(scoring.auto_language(0.88), "en")
        self.assertEqual(scoring.auto_language(0.77), "ne")  # a mixed sentence, often
        self.assertEqual(scoring.auto_language(0.0), "ne")

    def test_detection_methods(self):
        rows = [
            {"model": "baseline", "group": "mixed", "language": "ne", "english_probability": 0.7,
             "top_language": "en", "detected": "en"},
            {"model": "baseline", "group": "nepali", "language": "ne", "english_probability": 0.01,
             "top_language": "hi", "detected": "ne"},
            {"model": "baseline", "group": "english", "language": "en", "english_probability": 0.99,
             "top_language": "en", "detected": "en"},
            {"model": "ngo-v2", "group": "english", "language": "en", "english_probability": 0.0,
             "top_language": "ne", "detected": "ne"},
        ]
        methods = report.detection_methods(rows, "baseline")
        raw, close, current, threshold = methods.values()
        self.assertEqual(raw["nepali"], (0, 1))  # Hindi is not Nepali, as it is
        self.assertEqual(close["nepali"], (1, 1))
        self.assertEqual(current["mixed"], (0, 1))
        self.assertEqual(threshold["mixed"], (1, 1))
        self.assertEqual(threshold["english"], (1, 1))  # the ngo-v2 row is not counted

    def test_auto_detected_rows(self):
        from tools.nepali import compare
        mixed = recording("mixed-03", "mixed", "त्यो file मलाई email मा पठाइदेऊ न।")
        english = recording("english-01", "english", "I will reach Thamel soon.")
        nepali = recording("nepali-01", "nepali", "भोलि कति बजे निस्कने हो?")
        heard = {
            "baseline": {
                mixed.key: {"text": "x", "english": 0.5, "seconds": 1.0, "detected": "ne"},
                english.key: {"text": "I will reach Thamel soon.", "english": 0.99, "seconds": 1.0,
                              "detected": "en", "detect_seconds": 2.0},
                nepali.key: {"text": "भोलि कति बजे निस्कने हो", "english": 0.95, "seconds": 1.0,
                             "detected": "en"},
            },
            "ngo-v2": {
                mixed.key: {"text": "त्यो फाइल मलाई इमेलमा पठाइदेऊ न", "english": 0.0, "seconds": 3.0, "detected": "ne"},
                english.key: {"text": "आई विल", "english": 0.0, "seconds": 3.0, "detected": "ne"},
                nepali.key: {"text": "भोलि कति बजे निस्कने हो", "english": 0.0, "seconds": 3.0, "detected": "ne"},
            },
        }
        rows, autos = compare._auto_detected([mixed, english, nepali], heard)
        self.assertEqual(autos, {"auto: ngo-v2 + list": "ngo-v2"})
        by_id = {row["id"]: row for row in rows}
        self.assertEqual(by_id["mixed-03"]["word_errors"], 0)  # Nepali model + list
        self.assertEqual(by_id["mixed-03"]["seconds"], compare.DETECT_SECONDS + 3.0)
        self.assertEqual(by_id["english-01"]["word_errors"], 0)  # the baseline, in English
        self.assertEqual(by_id["english-01"]["seconds"], 3.0)
        self.assertEqual(by_id["nepali-01"]["word_errors"], by_id["nepali-01"]["words"])  # wrong model
        self.assertEqual(by_id["nepali-01"]["detection_right"], 0)


class GroqSpeechTest(unittest.TestCase):
    """--groq-speech: FLEURS clips only, the tool's own key only, answers kept."""

    class Response:
        def __init__(self, status, answer=None, headers=None):
            self.status_code, self.headers = status, headers or {}
            self._answer, self.text = answer or {}, ""

        def json(self):
            return self._answer

    class Dropping:
        """Closes the connection once, as Groq does after a long wait."""
        def __init__(self, then):
            self.then, self.dropped = then, False

        def post(self, *args, **kwargs):
            if not self.dropped:
                import requests
                self.dropped = True
                raise requests.ConnectionError("Remote end closed connection")
            return self.then

    class Session:
        def __init__(self, answers):
            self.answers, self.sent = list(answers), []

        def post(self, url, data, timeout, files, headers):
            self.sent.append((url, data, files))
            return self.answers.pop(0)

    def clips(self, folder):
        made = []
        for n, text in enumerate(["काठमाडौं ठूलो छ।", "भोलि पानी पर्छ।"]):
            wav = Path(folder) / f"{n}.wav"
            storage.write_wav(wav, np.zeros(8000, np.float32))
            made.append(storage.Recording("FLEURS", f"fleurs-{n}-{n}", "fleurs", "ne", text,
                                          wav, 0.5, "FLEURS"))
        return made

    def test_only_fleurs_is_sent(self):
        from tools.nepali.groq_speech import GroqSpeech, fleurs_only
        own = recording("mixed-01", "mixed", "भोलि meeting छ", speaker="Diwash")
        session = self.Session([])
        with self.assertRaises(ValueError):
            GroqSpeech("k", session=session).hear(own, "whisper-large-v3", "ne")
        self.assertEqual(session.sent, [])
        with tempfile.TemporaryDirectory() as folder:
            clips = self.clips(folder)
            self.assertEqual(fleurs_only([own, *clips]), clips)

    def test_dropped_connection_and_long_limit(self):
        from tools.nepali.groq_speech import GroqSpeech
        with tempfile.TemporaryDirectory() as folder:
            clip = self.clips(folder)[0]
            waits = []
            ok = self.Response(200, {"text": "x", "language": "nepali"})
            client = GroqSpeech("k", session=self.Dropping(ok), wait=waits.append)
            self.assertEqual(client.hear(clip, "whisper-large-v3", None)["text"], "x")
            self.assertEqual(waits, [10])
            limit = self.Response(429, {"error": {"message": "audio seconds per hour"}},
                                  {"retry-after": "900"})
            client = GroqSpeech("k", session=self.Session([limit, ok]), wait=waits.append)
            with mock.patch("builtins.print") as said:
                client.hear(clip, "whisper-large-v3", "ne")
            self.assertEqual(waits[-1], 900.0)  # the whole wait, not cut short
            self.assertIn("audio seconds per hour", str(said.call_args_list))

    def test_turbo_is_left_alone(self):
        from tools.nepali import groq_speech
        self.assertEqual(groq_speech.DEFAULT_RUNS, ("Groq large-v3 auto",))
        with tempfile.TemporaryDirectory() as folder:
            clips = self.clips(folder)
            session = self.Session([self.Response(200, {"text": "x", "language": "nepali"})] * 2)
            with mock.patch.object(groq_speech, "list_recordings", return_value=clips):
                groq_speech.groq_speech(Path(folder), client=groq_speech.GroqSpeech("k", session=session))
            self.assertEqual({data["model"] for _, data, _ in session.sent}, {"whisper-large-v3"})

    def test_no_key_sends_nothing(self):
        from tools.nepali import groq_speech
        with mock.patch.dict(os.environ, {"KURAKANI_NEPALI_GROQ_KEY": ""}), \
                mock.patch("requests.Session") as session:
            self.assertEqual(groq_speech.groq_speech(Path("nowhere")), 1)
        session.assert_not_called()

    def test_runs_are_saved_and_reported(self):
        from tools.nepali import compare, groq_speech
        with tempfile.TemporaryDirectory() as folder:
            clips = self.clips(folder)
            answers = []
            for run, (model, language) in groq_speech.RUNS.items():
                for clip in clips:
                    said = "english" if (language is None and clip is clips[1]) else "nepali"
                    answers.append(self.Response(200, {"text": clip.text, "language": said}))
            answers.insert(1, self.Response(429, headers={"retry-after": "1"}))
            session = self.Session(answers)
            waits = []
            client = groq_speech.GroqSpeech("k", session=session, wait=waits.append)
            with mock.patch.object(groq_speech, "list_recordings", return_value=clips):
                self.assertEqual(groq_speech.groq_speech(
                    Path(folder), client=client, runs=tuple(groq_speech.RUNS)), 0)
            self.assertEqual(waits, [1.0])
            self.assertEqual(len(session.sent), 9)
            url, data, files = session.sent[-1]
            self.assertTrue(url.endswith("/audio/transcriptions"))
            self.assertEqual(data["language"], "ne")
            self.assertNotIn("language", session.sent[0][1])
            self.assertTrue(files["file"][1].startswith(b"RIFF"))

            # A second run sends nothing: every answer is saved.
            again = self.Session([])
            with mock.patch.object(groq_speech, "list_recordings", return_value=clips):
                groq_speech.groq_speech(Path(folder), client=groq_speech.GroqSpeech("k", session=again),
                                        runs=tuple(groq_speech.RUNS))
            self.assertEqual(again.sent, [])

            order, memory, details = [], {}, {}
            rows = compare._groq_rows(Path(folder), clips, order, memory, details)
            self.assertEqual(order, list(groq_speech.RUNS))
            by = {(r["model"], r["id"]): r for r in rows}
            self.assertEqual(by[("Groq large-v3 auto", "fleurs-1-1")]["detection_right"], 0)
            # The Nepali run takes the auto run's detection, as Kurakani would.
            self.assertEqual(by[("Groq large-v3 Nepali", "fleurs-1-1")]["detection_right"], 0)
            self.assertEqual(by[("Groq large-v3 Nepali", "fleurs-0-0")]["detection_right"], 1)
            self.assertEqual(by[("Groq turbo Nepali", "fleurs-0-0")]["word_errors"], 0)
            advice = report.recommend(report.summarize(rows), "baseline", memory, speakers=0)
            self.assertTrue(any(line.startswith("Groq turbo Nepali, on 2 FLEURS clips") for line in advice))


class ScribeTest(unittest.TestCase):
    """--scribe: the keychain key only, 16 kHz PCM, both settings, answers kept."""

    class Response:
        def __init__(self, status, answer=None, headers=None):
            self.status_code, self.headers = status, headers or {}
            self._answer, self.text = answer or {}, ""

        def json(self):
            return self._answer

    class Session:
        def __init__(self, answer):
            self.answer, self.sent = answer, []

        def post(self, url, data, timeout, files, headers):
            self.sent.append((url, data, files, headers))
            return self.answer(data) if callable(self.answer) else self.answer

    def recordings(self, folder):
        made = []
        for sentence_id, group, text in [("mixed-01", "mixed", "भोलि meeting छ"),
                                         ("english-01", "english", "I will reach Thamel soon.")]:
            wav = Path(folder) / f"{sentence_id}.wav"
            storage.write_wav(wav, np.full(8000, 0.25, np.float32))
            made.append(storage.Recording("sita", sentence_id, group, GROUPS[group], text,
                                          wav, 0.5, "recorded"))
        return made

    def test_key_only_from_the_keychain(self):
        from tools.nepali import scribe
        with mock.patch("keyring.get_password", return_value=None) as get, \
                mock.patch.dict(os.environ, {"ELEVENLABS_API_KEY": "from-env"}), \
                mock.patch("requests.Session") as session:
            self.assertEqual(scribe.scribe(Path("nowhere")), 1)
        get.assert_called_once_with("elevenlabs", "api-key")
        session.assert_not_called()

    def test_save_key_hides_typing(self):
        from tools.nepali import scribe
        with mock.patch("getpass.getpass", return_value=" sk_secret ") as asked, \
                mock.patch("keyring.set_password") as saved, \
                mock.patch("builtins.print") as said:
            self.assertEqual(scribe.save_key(), 0)
        asked.assert_called_once()
        saved.assert_called_once_with("elevenlabs", "api-key", "sk_secret")
        self.assertNotIn("secret", str(said.call_args_list))
        with mock.patch("getpass.getpass", return_value="key-id-1234"), \
                mock.patch("keyring.set_password") as saved, mock.patch("builtins.print"):
            self.assertEqual(scribe.save_key(), 1)  # a key's ID is not the key
        saved.assert_not_called()

    def test_request_and_both_settings(self):
        from tools.nepali import compare, scribe

        def answer(data):
            fields = dict(data)
            if "language_code" in fields:
                return self.Response(200, {"text": "भोलि मिटिङ छ", "language_code": "nep",
                                           "language_probability": 0.9})
            return self.Response(200, {"text": "I will reach Thamel soon.",
                                       "language_code": "eng", "language_probability": 0.97})

        with tempfile.TemporaryDirectory() as folder:
            recordings = self.recordings(folder)
            session = self.Session(answer)
            client = scribe.Scribe("k", session=session, wait=lambda s: None)
            with mock.patch.object(scribe, "list_recordings", return_value=recordings):
                self.assertEqual(scribe.scribe(Path(folder), client=client), 0)
            self.assertEqual(len(session.sent), 4)
            url, data, files, headers = session.sent[0]
            self.assertEqual(url, "https://api.elevenlabs.io/v1/speech-to-text")
            self.assertEqual(headers, {"xi-api-key": "k"})
            self.assertIn(("model_id", "scribe_v3"), data)
            self.assertIn(("file_format", "pcm_s16le_16"), data)
            self.assertNotIn("language_code", dict(data))
            body = files["file"][1]
            self.assertEqual(len(body), 16000)  # 8000 samples, 16 bits each
            self.assertLessEqual(abs(int(np.frombuffer(body, "<i2")[0]) - 8192), 2)
            second = session.sent[2][1]
            self.assertIn(("language_code", "ne"), second)
            self.assertIn(("secondary_language_codes", "en"), second)

            # A second run sends nothing: every answer is kept.
            again = self.Session(answer)
            with mock.patch.object(scribe, "list_recordings", return_value=recordings):
                scribe.scribe(Path(folder), client=scribe.Scribe("k", session=again))
            self.assertEqual(again.sent, [])

            order, memory, details = [], {}, {}
            rows = compare._scribe_rows(Path(folder), recordings, order, memory, details)
            self.assertEqual(order, ["Scribe auto", "Scribe auto + list",
                                     "Scribe ne+en", "Scribe ne+en + list"])
            by = {(r["model"], r["id"]): r for r in rows}
            self.assertEqual(by[("Scribe auto", "english-01")]["detection_right"], 1)
            self.assertEqual(by[("Scribe auto", "english-01")]["word_errors"], 0)
            self.assertEqual(by[("Scribe ne+en", "mixed-01")]["detection_right"], 1)
            self.assertEqual(by[("Scribe ne+en + list", "mixed-01")]["heard"], "भोलि meeting छ")
            advice = report.recommend(report.summarize(rows), "baseline", memory, speakers=1)
            self.assertTrue(any(line.startswith("Scribe ne+en + list: first 50") for line in advice))

    def test_a_replaced_recording_is_sent_again(self):
        from tools.nepali import scribe
        with tempfile.TemporaryDirectory() as folder:
            recordings = self.recordings(folder)[:1]
            ok = self.Response(200, {"text": "x", "language_code": "nep"})
            with mock.patch.object(scribe, "list_recordings", return_value=recordings):
                scribe.scribe(Path(folder), client=scribe.Scribe("k", session=self.Session(ok)),
                              runs=("Scribe auto",))
                storage.write_wav(recordings[0].wav, np.zeros(9000, np.float32))
                session = self.Session(ok)
                scribe.scribe(Path(folder), client=scribe.Scribe("k", session=session),
                              runs=("Scribe auto",))
            self.assertEqual(len(session.sent), 1)


if __name__ == "__main__":
    unittest.main()
