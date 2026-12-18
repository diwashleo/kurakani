"""Tests for the speech engines, the hint, the model upgrade and the speed check.

They need no microphone, no speech model and no internet. Groq is never reached:
its answers are made up here.
"""

import io
import json
import sys
import threading
import time
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import requests

from kurakani import cleanup, groq_speech, main, settings, transcribe, vocabulary
from kurakani.config import Config, ConfigError, load_config
from kurakani.nepali_words import BRANDS, NAMES, PLACES

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_app  # noqa: E402
from test_app import SPOKEN, heard, wait_for  # noqa: E402

FAKE_KEY = "test-key-0123456789"
CHECK_SPEED = main.App._check_speed  # the shared setup replaces it


class Words(unittest.TestCase):
    def test_the_list_has_what_is_needed(self):
        for word in (
            "Kathmandu", "Pokhara", "Lalitpur", "Bhaktapur", "Biratnagar", "Chitwan",
            "Thamel",
        ):
            self.assertIn(word, PLACES)
        for word in (
            "Kurakani", "eSewa", "Khalti", "Daraz", "Pathao", "Foodmandu", "Ncell",
            "Nepal Telecom",
        ):
            self.assertIn(word, BRANDS)
        self.assertGreaterEqual(len(NAMES), 90)
        everything = [*PLACES, *BRANDS, *NAMES]
        self.assertEqual(len(everything), len({w.casefold() for w in everything}))

    def test_hint_stays_under_the_limit(self):
        hint = vocabulary.build_hint([], vocabulary.estimate_tokens)
        self.assertLess(vocabulary.estimate_tokens(hint), vocabulary.MAX_TOKENS)
        self.assertTrue(hint.startswith("Kathmandu, Pokhara, Lalitpur"))

    def test_order_when_there_is_no_room(self):
        def count(text):  # each word one token, to make it easy
            return len(text.split(", "))

        everything = vocabulary.build_hint(["Ramro Tech"], count, limit=10_000).split(", ")
        self.assertEqual(everything[:2], ["Ramro Tech", "Kathmandu"])
        last_place = everything.index(PLACES[-1])
        self.assertEqual(everything[last_place + 1], BRANDS[0])
        self.assertEqual(everything[-1], NAMES[-1])
        self.assertEqual(
            vocabulary.build_hint(["Ramro Tech", "kathmandu"], count, limit=4),
            "Ramro Tech, kathmandu, Pokhara",
        )

    def test_echo_of_the_hint(self):
        hint = vocabulary.build_hint([], vocabulary.estimate_tokens)
        for text, no_speech, echo in (
            ("Kathmandu, Pokhara, Lalitpur.", 0.0, True),
            ("Kathmandu Pokhara Lalitpur Bhaktapur", 0.1, True),
            ("Kathmandu.", 0.1, False),  # said on its own
            ("Kathmandu.", 0.9, True),  # but Whisper doubts that anyone spoke
            ("Nepal Telecom", 0.1, False),
            ("I live in Kathmandu, near Thamel and Patan.", 0.9, False),
            ("", 0.0, False),
        ):
            with self.subTest(text):
                self.assertEqual(vocabulary.is_echo(text, hint, no_speech), echo)


class FakeModel:
    def __init__(self, text=" Hello from Pokhara.", no_speech=0.05):
        self.calls = []
        self.segments = [SimpleNamespace(text=text, no_speech_prob=no_speech)] if text else []

    def transcribe(self, audio, **options):
        self.calls.append(options)
        return iter(self.segments), None


class LocalDecoding(unittest.TestCase):
    def test_options(self):
        model = FakeModel()
        loaded = transcribe.Loaded(model, "cpu", "en", "large-v3-turbo")
        result = transcribe.hear(np.zeros(16_000, np.float32), "Kathmandu, Khalti", loaded)
        self.assertEqual(result, transcribe.Heard("Hello from Pokhara.", 0.05))
        options = model.calls[0]
        self.assertEqual(options["beam_size"], 5)
        self.assertTrue(options["vad_filter"])
        self.assertFalse(options["condition_on_previous_text"])
        self.assertEqual(options["hotwords"], "Kathmandu, Khalti")
        self.assertEqual(options["language"], "en")

    def test_nothing_heard(self):
        loaded = transcribe.Loaded(FakeModel(text=""), "cpu", "en", "small")
        self.assertEqual(transcribe.hear(np.zeros(100, np.float32), "", loaded).text, "")

    def test_silence_has_no_speech(self):
        self.assertEqual(transcribe.speech_seconds(np.zeros(32_000, np.float32)), 0.0)

    def test_old_models_are_gone_from_the_choices(self):
        self.assertEqual(list(settings.MODELS), ["large-v3-turbo", "small"])
        self.assertEqual(Config().model, "large-v3-turbo")


class Wav(unittest.TestCase):
    def test_wav_in_memory(self):
        audio = np.linspace(-1.5, 1.5, 16_000, dtype=np.float32)
        with wave.open(io.BytesIO(groq_speech.to_wav(audio))) as file:
            self.assertEqual(
                (file.getnchannels(), file.getsampwidth(), file.getframerate()),
                (1, 2, 16_000),
            )
            samples = np.frombuffer(file.readframes(16_000), "<i2")
        self.assertEqual((samples.min(), samples.max()), (-32767, 32767))


class Answer:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self.headers = headers or {}
        self._body = body if body is not None else {}
        self.text = json.dumps(self._body)
        self.reason = "test"

    def json(self):
        return self._body


class Engines(test_app.AppHarness):
    """Dictations with Groq, without it, and when it fails."""

    def setUp(self):
        super().setUp()
        self.key = FAKE_KEY
        self.patch(cleanup, "load_groq_key", lambda: self.key)
        self.local = self.patch(transcribe, "hear", mock.Mock(side_effect=heard(SPOKEN)))
        self.answer = Answer(200, {
            "text": " Hello from Groq.", "segments": [{"no_speech_prob": 0.02}],
        })
        self.sent = []
        self.cleanup_answer = None
        # Every request in these tests is answered by the test itself.
        self.patch(cleanup, "GROQ_URL", "https://api.groq.com/openai/v1")
        self.use_app(Config())

    def use_app(self, config):
        self.app = self.new_app(config)
        self.app._speech._session.request = self.request
        for groq in self.app._cleaner._providers:
            groq._session.request = self.clean_up

    def clean_up(self, method, url, **options):
        """Groq's cleanup, giving back the text unchanged."""
        if callable(self.cleanup_answer):
            return self.cleanup_answer(url)
        if isinstance(self.cleanup_answer, Answer):
            return self.cleanup_answer
        text = cleanup.clean_by_rules(options["json"]["messages"][-1]["content"])
        return Answer(200, {"choices": [
            {"message": {"content": text}, "finish_reason": "stop"},
        ]})

    def request(self, method, url, **options):
        self.sent.append((method, url, options))
        if isinstance(self.answer, Exception):
            raise self.answer
        if callable(self.answer):
            return self.answer()
        return self.answer

    def test_groq_with_the_hint(self):
        self.start()
        self.dictate()
        self.assertEqual(self.injector.pasted, ["Hello from Groq."])
        self.local.assert_not_called()
        method, url, options = self.sent[0]
        self.assertEqual(
            (method, url), ("POST", "https://api.groq.com/openai/v1/audio/transcriptions")
        )
        form = options["data"]
        self.assertEqual(form["model"], "whisper-large-v3-turbo")
        self.assertEqual(form["language"], "en")
        self.assertEqual(form["response_format"], "verbose_json")
        self.assertTrue(form["prompt"].startswith("Kathmandu, Pokhara"))
        name, data, kind = options["files"]["file"]
        self.assertEqual((name, kind), ("dictation.wav", "audio/wav"))
        self.assertEqual(data[:4], b"RIFF")
        self.load.assert_called_once()  # here too, in case Groq fails
        saved = self.read()
        self.assertIn(settings.GROQ_AUDIO_NOTE, saved)
        self.assertIn("Speech: Groq whisper-large-v3-turbo", saved)
        self.assertNotIn(FAKE_KEY, saved)

    def test_retired_speech_model_is_replaced(self):
        main.CONFIG_PATH.write_text('{"groq_speech_model": "whisper-old"}', "utf-8")
        self.use_app(Config(groq_speech_model="whisper-old"))

        def answer():
            _, url, options = self.sent[-1]
            if url.endswith("/models"):
                return Answer(200, {"data": [{"id": "whisper-large-v3"}]})
            if options["data"]["model"] == "whisper-old":
                return Answer(404, {"error": {"message": "gone"}})
            return Answer(200, {"text": " Hello from Groq.", "segments": []})

        self.answer = answer
        self.start()
        self.dictate()
        self.assertEqual(self.injector.pasted, ["Hello from Groq."])  # this one too
        self.local.assert_not_called()
        saved = json.loads(main.CONFIG_PATH.read_text("utf-8"))
        self.assertEqual(saved["groq_speech_model"], "whisper-large-v3")
        log = self.read()
        self.assertIn("Using whisper-large-v3 from now on", log)
        self.assertIn("Speech: Groq whisper-large-v3,", log)
        self.dictate()
        self.assertEqual(len(self.sent), 4)  # straight to the new model
        self.assertEqual(self.shown, [])

    def test_no_speech_model_left_uses_this_computer(self):
        self.use_app(Config(groq_speech_model="whisper-old"))

        def answer(url=None):
            url = url or self.sent[-1][1]
            if url.endswith("/models"):
                return Answer(200, {"data": [{"id": "something-else"}]})
            return Answer(404, {"error": {"message": "gone"}})

        self.answer = self.cleanup_answer = answer  # cleanup's model is gone too
        self.start()
        self.dictate()
        self.dictate()
        self.assertEqual(self.injector.pasted, ["The secret launch code is banana."] * 2)
        self.assertEqual(self.shown, ["A Groq model was retired. Update Kurakani to fix this."])

    def test_model_name_can_be_changed(self):
        self.use_app(Config(groq_speech_model="whisper-large-v3"))
        self.start()
        self.dictate()
        self.assertEqual(self.sent[0][2]["data"]["model"], "whisper-large-v3")

    def test_user_words_come_first_in_the_hint(self):
        main.CONFIG_PATH.write_text(
            json.dumps({"dictionary": [{"wrong": "ramro tek", "right": "Ramro Tech"}]}),
            "utf-8",
        )
        self.use_app(Config())
        self.start()
        self.dictate()
        self.assertTrue(self.sent[0][2]["data"]["prompt"].startswith("Ramro Tech, Kathmandu"))

    def assert_local_instead(self, reason: str):
        self.assertEqual(self.injector.pasted[-1], "The secret launch code is banana.")
        self.assertIn(f"(instead of Groq: {reason}", self.read())

    def test_failure_falls_back(self):
        self.answer = requests.ConnectionError("no internet")
        self.start()
        self.dictate()
        self.assert_local_instead("Groq failed: ConnectionError")

    def test_server_error_falls_back(self):
        self.answer = Answer(500, {"error": {"message": "down"}})
        self.start()
        self.dictate()
        self.assert_local_instead("Groq failed: HTTP 500")

    def test_timeout_falls_back(self):
        self.patch(groq_speech, "SECONDS", 0.2)

        def slow():
            time.sleep(1)
            return Answer(200, {"text": "too late"})

        self.answer = slow
        self.start()
        started = time.perf_counter()
        self.dictate()
        self.assertLess(time.perf_counter() - started, 1)
        self.assert_local_instead("Groq failed: no answer within 0.2 seconds")

    def test_limit_falls_back_and_waits(self):
        self.answer = Answer(429, headers={"Retry-After": "30"})
        self.start()
        self.dictate()
        self.dictate()
        self.assertEqual(len(self.sent), 1)  # not asked again meanwhile
        self.assertEqual(len(self.injector.pasted), 2)
        self.assert_local_instead("Groq's free limit was reached")

    def test_rejected_key_is_reported(self):
        self.answer = self.cleanup_answer = Answer(401)  # for speech and cleanup
        self.start()
        self.dictate()
        self.dictate()
        self.assertEqual(self.shown, ["Groq: API key rejected"])
        self.assertEqual(len(self.injector.pasted), 2)

    def test_without_a_key_nothing_is_sent(self):
        self.key = None
        self.start()
        self.dictate()
        self.assertEqual(self.sent, [])
        self.assertEqual(self.injector.pasted, ["The secret launch code is banana."])
        saved = self.read()
        self.assertNotIn("instead of Groq", saved)
        self.assertNotIn(settings.GROQ_AUDIO_NOTE, saved)

    def test_on_this_pc_only_sends_nothing(self):
        self.use_app(Config(speech_engine="local"))
        self.start()
        self.dictate()
        self.assertEqual(self.sent, [])
        self.assertNotIn(settings.GROQ_AUDIO_NOTE, self.read())

    def test_groq_only_loads_the_model_here_when_groq_fails(self):
        self.use_app(Config(speech_engine="groq"))
        self.load.return_value = transcribe.Loaded(None, "cpu", "en", "large-v3-turbo")
        self.start()
        self.dictate()
        self.load.assert_not_called()
        self.answer = requests.ConnectionError("no internet")
        self.dictate()
        self.load.assert_called_once()
        self.assertEqual(len(self.injector.pasted), 2)
        self.dictate()
        self.load.assert_called_once()  # it stays loaded

    def test_silence_sends_and_pastes_nothing(self):
        self.patch(transcribe, "speech_seconds", lambda audio: 0.0)
        self.start()
        self.dictate()
        self.assertEqual((self.sent, self.injector.pasted), ([], []))
        self.local.assert_not_called()

    def test_hint_echo_pastes_nothing(self):
        self.answer = Answer(200, {"text": "Kathmandu, Pokhara, Lalitpur, Bhaktapur."})
        self.start()
        self.dictate()
        self.assertEqual(self.injector.pasted, [])
        self.assertIn("only words of the hint", self.read())

    def test_hint_echo_from_the_local_model_pastes_nothing(self):
        self.key = None
        self.local.side_effect = heard("Kathmandu.", no_speech=0.8)
        self.start()
        self.dictate()
        self.assertEqual(self.injector.pasted, [])

    def test_one_place_name_is_pasted(self):
        self.answer = Answer(200, {
            "text": "Thamel.", "segments": [{"no_speech_prob": 0.01}],
        })
        self.start()
        self.dictate()
        self.assertEqual(self.injector.pasted, ["Thamel."])

    def test_engine_can_be_changed_while_running(self):
        self.start()
        self.app.change_settings({"speech_engine": "local"})
        wait_for(lambda: self.app._config.speech_engine == "local")
        self.app._speech._session.request = self.request
        self.dictate()
        self.assertEqual(self.sent, [])


class OldModel(test_app.AppHarness):
    """A config that names tiny, base or medium is moved to large-v3-turbo."""

    OLD = "base"

    def setUp(self):
        super().setUp()
        main.CONFIG_PATH.write_text(json.dumps({"model": self.OLD}), "utf-8")
        self.delete = self.patch(transcribe, "delete", mock.Mock(return_value=True))
        self.loaded_names = []
        self.go = threading.Event()
        self.addCleanup(self.go.set)

        def load(name, *_):
            self.loaded_names.append(name)
            if name != self.OLD:
                self.go.wait(5)
            return transcribe.Loaded(None, "cpu", "en", name)

        self.load.side_effect = load
        self.app = self.new_app(Config(model=self.OLD))

    def saved_model(self):
        return json.loads(main.CONFIG_PATH.read_text("utf-8"))["model"]

    def test_old_model_works_until_the_new_one_is_ready(self):
        self.patch(transcribe, "is_downloaded", lambda name: True)
        self.start()
        wait_for(lambda: self.app.loading)
        self.dictate()
        self.assertEqual(len(self.injector.pasted), 1)
        self.assertEqual(self.loaded.name, self.OLD)
        self.assertEqual(self.saved_model(), self.OLD)
        self.go.set()
        wait_for(lambda: self.app.notice)
        self.assertEqual(self.loaded.name, "large-v3-turbo")
        self.assertEqual(self.app.notice.text, main.SWITCHED)
        self.assertEqual(self.shown, [main.SWITCHED])
        self.assertEqual(self.saved_model(), "large-v3-turbo")
        self.delete.assert_called_once_with(self.OLD)
        self.assertEqual(self.app.model, "large-v3-turbo")

    def test_another_model_chosen_meanwhile(self):
        self.patch(transcribe, "is_downloaded", lambda name: True)
        self.start()
        wait_for(lambda: self.app.loading)
        self.load.side_effect = lambda name, *_: transcribe.Loaded(None, "cpu", "en", name)
        self.app.change_settings({"model": "small"})
        wait_for(lambda: self.loaded.name == "small")
        wait_for(lambda: self.delete.called)
        self.delete.assert_called_once_with(self.OLD)
        self.go.set()
        time.sleep(0.3)
        self.assertEqual(self.loaded.name, "small")  # the upgrade was abandoned

    def test_old_model_that_is_not_there_is_not_downloaded(self):
        self.patch(transcribe, "is_downloaded", lambda name: False)
        self.go.set()
        self.start()
        self.assertEqual(self.loaded_names, ["large-v3-turbo"])
        self.assertEqual(self.saved_model(), "large-v3-turbo")
        self.assertEqual(self.shown, [main.SWITCHED])

    def test_failed_download_keeps_the_old_model(self):
        self.patch(transcribe, "is_downloaded", lambda name: True)
        self.load.side_effect = lambda name, *_: (
            transcribe.Loaded(None, "cpu", "en", name) if name == self.OLD
            else (_ for _ in ()).throw(OSError("offline"))
        )
        self.start()
        wait_for(lambda: not self.app.loading)
        self.assertEqual(self.loaded.name, self.OLD)
        self.assertEqual(self.saved_model(), self.OLD)
        self.delete.assert_not_called()
        self.assertEqual(self.shown, [])


class OldMediumModel(OldModel):
    OLD = "medium"


class SpeedCheck(test_app.AppHarness):
    def setUp(self):
        super().setUp()
        self.patch(cleanup, "load_groq_key", lambda: None)
        self.state = main._state_path()
        self.slow = []
        self.app.on_slow = lambda: self.slow.append(True)

    def check(self, name="large-v3-turbo", seconds=7.0):
        self.speed.return_value = seconds
        CHECK_SPEED(self.app, transcribe.Loaded(None, "cpu", "en", name))
        wait_for(lambda: self.state.exists() and name in self.saved()["speed_seconds"])

    def saved(self):
        return json.loads(self.state.read_text("utf-8"))

    def test_slow_computer_is_told_once(self):
        self.check()
        self.assertEqual(self.slow, [True])
        self.assertIn(main.SLOW, self.read())
        self.check("small")
        self.assertEqual(self.slow, [True])
        self.assertTrue(self.saved()["told_slow"])
        before = self.speed.call_count
        CHECK_SPEED(self.app, transcribe.Loaded(None, "cpu", "en", "small"))
        time.sleep(0.2)
        self.assertEqual(self.speed.call_count, before)  # measured only once

    def test_fast_computer_is_not_told(self):
        self.check(seconds=2.0)
        self.assertEqual(self.slow, [])
        self.assertNotIn("told_slow", self.saved())

    def test_not_told_when_groq_does_the_work(self):
        self.patch(cleanup, "load_groq_key", lambda: FAKE_KEY)
        self.app = self.new_app(Config())
        self.app.on_slow = lambda: self.slow.append(True)
        self.check()
        self.assertEqual(self.slow, [])


class Settings(unittest.TestCase):
    def test_engine_is_checked(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            path.write_text('{"speech_engine": "cloud"}', "utf-8")
            with self.assertRaisesRegex(ConfigError, "speech_engine"):
                load_config(path)
            path.write_text('{"speech_engine": "groq"}', "utf-8")
            self.assertEqual(load_config(path).speech_engine, "groq")

    def test_engine_names(self):
        self.assertEqual(settings.ENGINES["auto"], "Automatic (recommended)")
        self.assertEqual(settings.ENGINES["groq"], "Groq only")
        self.assertTrue(settings.ENGINES["local"].endswith(" only"))
        self.assertEqual(settings.GROQ_AUDIO_NOTE, "Your audio is sent to Groq for better accuracy.")

    def test_groq_model_names_are_only_in_the_config(self):
        from kurakani import settings_window

        source = open(settings_window.__file__, encoding="utf-8").read()
        self.assertNotIn('_entry(parent, 4, "groq_speech_model")', source)
        self.assertNotIn('"groq_model")', source.replace('self._form["groq_model"]', ""))
        self.assertIn("medium", transcribe._OLD_REPOS)


if __name__ == "__main__":
    unittest.main()
