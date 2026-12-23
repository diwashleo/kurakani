"""Tests for Nepali with ElevenLabs Scribe: the request, the fallback, the key.

They need no microphone, internet or API key. A fake ElevenLabs runs on this computer.
Run from the project folder: python -m unittest discover tests
"""

import email
import email.policy
import http.server
import json
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_app  # noqa: E402
import test_settings  # noqa: E402
from test_app import wait_for  # noqa: E402

from kurakani import cleanup, english_letters, main, scribe, settings  # noqa: E402
from kurakani.config import Config  # noqa: E402

KEY = "sk_test0123456789"
HEARD = "त्यो फाइल इमेलमा पठाउ।"
WRITTEN = "त्यो file email मा पठाउ।"
AUDIO = np.full(16_000, 0.5, np.float32)


class FakeElevenLabs:
    def __init__(self, test: unittest.TestCase):
        self.status, self.answer, self.headers = 200, {"text": HEARD}, {}
        self.drop = 0  # how many connections to close without an answer
        self.requests: list[tuple[dict, list[tuple[str, bytes]]]] = []
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                message = email.message_from_bytes(
                    b"Content-Type: " + self.headers["Content-Type"].encode()
                    + b"\r\n\r\n" + body, policy=email.policy.HTTP,
                )
                fields = [
                    (part.get_param("name", header="content-disposition"),
                     part.get_payload(decode=True))
                    for part in message.iter_parts()
                ]
                fake.requests.append((dict(self.headers), fields))
                if fake.drop:
                    fake.drop -= 1
                    self.close_connection = True
                    return
                content = json.dumps(fake.answer).encode()
                self.send_response(fake.status)
                for name, value in fake.headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        test.addCleanup(server.server_close)
        test.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/v1/speech-to-text"

    def refuse(self, status: int, name: str) -> None:
        self.status = status
        self.answer = {"detail": {"status": name, "message": f"long text about {name}"}}


class Request(unittest.TestCase):
    def setUp(self):
        self.fake = FakeElevenLabs(self)
        test_settings.patched(self, scribe, "URL", self.fake.url)
        self.key = KEY
        test_settings.patched(self, scribe, "load_key", lambda: self.key)
        self.scribe = scribe.Scribe()

    def failure(self) -> cleanup.ProviderError:
        with self.assertRaises(cleanup.ProviderError) as caught:
            self.scribe.hear(AUDIO)
        return caught.exception

    def test_what_is_sent_and_what_comes_back(self):
        self.assertEqual(self.scribe.hear(AUDIO).text, WRITTEN)
        headers, fields = self.fake.requests[0]
        self.assertEqual(headers["xi-api-key"], KEY)
        audio = fields.pop()
        self.assertEqual(audio[0], "file")
        self.assertEqual(len(audio[1]), 32_000)
        self.assertEqual(np.frombuffer(audio[1], "<i2")[0], 16_383)
        self.assertEqual(fields, [
            ("model_id", b"scribe_v3"), ("file_format", b"pcm_s16le_16"),
            ("language_code", b"ne"), ("secondary_language_codes", b"en"),
            ("tag_audio_events", b"false"), ("numbers_format", b"digits"),
        ])

    def test_english_and_silence(self):
        self.fake.answer = {"text": " Send the file. "}
        self.assertEqual(self.scribe.hear(AUDIO), scribe.Heard("Send the file.", 0.0))
        self.fake.answer = {"text": ""}
        self.assertEqual(self.scribe.hear(AUDIO), scribe.Heard("", 1.0))

    def test_nothing_is_sent_without_a_usable_key(self):
        self.key = None
        self.assertIsInstance(self.failure(), cleanup.Skipped)
        self.assertFalse(self.scribe.has_key())
        self.key = "0123456789abcdef"  # the ID of a key
        self.assertFalse(scribe.Scribe().has_key())
        self.assertEqual(scribe.test_key(self.key), cleanup.KEY_REJECTED)
        self.assertEqual(self.fake.requests, [])

    def test_refusals(self):
        for status, name, expected, words in (
            (401, "quota_exceeded", cleanup.LIMIT_REACHED, "free limit"),
            (402, "payment_required", cleanup.LIMIT_REACHED, "free limit"),
            (401, "missing_permissions", cleanup.KEY_REJECTED, "Speech to Text"),
            (401, "", cleanup.KEY_REJECTED, "rejected"),
            (400, "invalid_api_key", cleanup.KEY_REJECTED, "rejected"),
            (400, "api_key_id_used_as_api_key", cleanup.KEY_REJECTED, "rejected"),
            (429, "system_busy", cleanup.LIMIT_REACHED, "too many"),
        ):
            with self.subTest(status=status, name=name):
                self.scribe = scribe.Scribe()
                self.fake.requests.clear()
                self.fake.refuse(status, name)
                error = self.failure()
                self.assertEqual(error.result, expected)
                self.assertIn(words, str(error))
                # The next dictation does not even try.
                self.assertIsInstance(self.failure(), cleanup.Skipped)
                self.assertEqual(len(self.fake.requests), 1)

    def test_other_errors_do_not_block(self):
        self.fake.refuse(500, "internal_error")
        self.assertEqual(str(self.failure()), "HTTP 500 (internal_error)")
        self.fake.status, self.fake.answer = 200, ["odd"]
        self.assertIn("unexpected answer", str(self.failure()))
        self.fake.answer = {"text": HEARD}
        self.assertEqual(self.scribe.hear(AUDIO).text, WRITTEN)

    def test_a_dropped_connection_is_tried_once_more(self):
        self.fake.drop = 1
        self.assertEqual(self.scribe.hear(AUDIO).text, WRITTEN)
        self.fake.drop = 2
        error = self.failure()
        self.assertEqual(error.result, cleanup.CANNOT_CONNECT)
        self.assertNotIn(KEY, str(error))
        self.assertIn("cannot connect", scribe.failure_message(error))

    def test_the_test_button(self):
        self.fake.answer = {"text": ""}
        self.assertTrue(scribe.test_key(None).endswith(cleanup.WORKING))
        self.assertEqual(set(self.fake.requests[0][1][-1][1]), {0})  # only silence
        self.fake.refuse(401, "quota_exceeded")
        self.assertEqual(scribe.test_key(KEY), cleanup.LIMIT_REACHED)
        self.key = None
        self.assertEqual(scribe.test_key(None), "No key saved")


class WordList(unittest.TestCase):
    def test_a_broken_list_leaves_the_text_alone(self):
        self.assertEqual(scribe.in_english_letters(HEARD), WRITTEN)
        with mock.patch.object(scribe, "to_english_letters", side_effect=ValueError(HEARD)):
            with self.assertLogs("kurakani.scribe", "ERROR") as logged:
                self.assertEqual(scribe.in_english_letters(HEARD), HEARD)
        self.assertNotIn(HEARD, "".join(logged.output))

    def test_the_second_list(self):
        write = scribe.in_english_letters
        self.assertEqual(
            write("आज काठमाडौँको टेंपरेचर कति छ?"), "आज काठमाडौँको temperature कति छ?"
        )
        self.assertEqual(write("टेम्परेचरमा"), "temperature मा")
        for nepali in (
            "बल", "हल", "गोल", "कुल", "पुल", "बाल", "बार", "बेल", "बेस", "केस", "कीट",
            "पुस", "होम", "डिल", "चिल", "मल", "सर", "रम", "समर", "असम", "वाक", "बढी",
            "अर्थ", "भोलि", "काम", "घर", "पानी", "दिन", "मन", "राम", "नाम", "कपाल",
            "कुकुर", "हीरा", "लाभ", "लाज", "बगर", "सफर", "बटन", "जीरा", "सेतो",
        ):
            self.assertEqual(write(nepali), nepali)

    def test_endings_get_a_space(self):
        write = scribe.in_english_letters
        for joined, expected in {
            "यो brandको चिउरा": "यो brand को चिउरा",
            "Airportबाट friendsसँग आउ": "Airport बाट friends सँग आउ",
            "त्यो brandहरूलाई।": "त्यो brand हरूलाई।",
            "त्यो file।": "त्यो file।",
            "eसेवा खोल": "eसेवा खोल",
        }.items():
            self.assertEqual(write(joined), expected)

    def test_line_endings_of_windows_do_not_matter(self):
        content = english_letters.WORDS_PATH.read_bytes().replace(b"\r\n", b"\n")
        path = mock.Mock(read_bytes=lambda: content.replace(b"\n", b"\r\n"))
        path.name = english_letters.WORDS_PATH.name
        self.assertEqual(english_letters.read_words(path), english_letters.read_words())

    def test_both_apps_include_it(self):
        for name in ("kurakani.spec", "kurakani_mac.spec"):
            spec = Path(main.__file__).parents[1] / "installer" / name
            self.assertIn("kurakani/word_lists/*.txt",
                          spec.read_text("utf-8"))


class Dictating(test_app.AppHarness):
    def setUp(self):
        super().setUp()
        self.fake = FakeElevenLabs(self)
        self.patch(scribe, "URL", self.fake.url)
        self.key = KEY
        self.patch(scribe, "load_key", lambda: self.key)
        self.app = self.new_app(Config())

    def test_every_dictation_goes_to_scribe(self):
        self.start()
        self.dictate()
        self.fake.answer = {"text": "Kathmandu, Pokhara, Lalitpur"}  # not an echo of the hint
        self.dictate()
        self.assertEqual(self.injector.pasted, [WRITTEN, "Kathmandu, Pokhara, Lalitpur."])
        self.assertEqual(self.shown, [])
        saved = self.read()
        self.assertIn("Speech: ElevenLabs scribe_v3", saved)
        for secret in (KEY, "फाइल", "email", "Lalitpur"):
            self.assertNotIn(secret, saved)

    def test_nepali_skips_the_cleanup(self):
        self.fake.answer = {"text": "बिस्तारै बिस्तारै जाऊ"}
        groq = mock.Mock()
        groq.name = "Groq"
        self.app._cleaner._providers = [groq]
        self.start()
        self.dictate()
        self.assertEqual(self.injector.pasted, ["बिस्तारै बिस्तारै जाऊ"])
        groq.clean.assert_not_called()

    def test_the_quota_runs_out(self):
        self.start()
        self.fake.refuse(401, "quota_exceeded")
        for _ in range(3):
            self.dictate()
        # By the English model on this computer, as without a key.
        self.assertEqual(self.injector.pasted, ["The secret launch code is banana."] * 3)
        self.assertEqual(len(self.fake.requests), 1)
        self.assertEqual(len(self.shown), 1)
        self.assertIn("free limit", self.shown[0])
        self.assertIn("English only", self.shown[0])
        # It works again, and then fails again: that is news.
        self.fake.status, self.fake.answer = 200, {"text": HEARD}
        self.app._scribe._blocked_until = 0
        self.dictate()
        self.assertEqual(self.injector.pasted[-1], WRITTEN)
        self.fake.refuse(500, "internal_error")
        self.dictate()
        self.assertEqual(len(self.shown), 2)

    def test_offline(self):
        self.patch(scribe, "URL", "http://127.0.0.1:9")
        self.start()
        self.dictate()
        self.dictate()
        self.assertEqual(len(self.injector.pasted), 2)
        self.assertEqual(len(self.shown), 1)
        self.assertIn("cannot connect", self.shown[0])

    def test_without_a_key_nothing_changes(self):
        self.key = None
        self.start()
        self.dictate()
        self.assertEqual((self.fake.requests, self.shown), ([], []))
        self.assertEqual(len(self.injector.pasted), 1)
        self.assertNotIn("ElevenLabs", self.read())

    def test_on_this_computer_only_sends_nothing(self):
        self.app = self.new_app(Config(speech_engine="local"))
        self.start()
        self.dictate()
        self.assertEqual((self.fake.requests, self.shown), ([], []))
        self.assertEqual(len(self.injector.pasted), 1)

    def test_a_key_saved_in_the_settings_works_at_once(self):
        self.key = None
        self.start()
        self.dictate()
        self.key = KEY
        self.app.change_settings({"elevenlabs_key": True})
        wait_for(lambda: self.app._scribe.has_key())
        self.dictate()
        self.assertEqual(self.injector.pasted[-1], WRITTEN)


class SavingTheKey(test_settings.Saving):
    def test_kept_only_in_the_keychain_next_to_the_other(self):
        self.form["groq_key"] = test_settings.NEW_KEY
        self.form["elevenlabs_key"] = KEY
        done, errors = self.save()
        self.assertEqual((done, errors), ({"groq_key": True, "elevenlabs_key": True}, []))
        self.assertEqual(self.keys[scribe.KEYRING_SERVICE, scribe.KEYRING_USER], KEY)
        self.assertNotIn(KEY, self.path.read_text("utf-8"))
        self.assertNotIn(KEY, repr(vars(self.form)))
        self.assertTrue(settings.read_form(self.path).has_elevenlabs_key)
        self.form["remove_elevenlabs_key"] = True
        self.assertEqual(self.save()[0], {"elevenlabs_key": True})
        self.assertEqual(list(self.keys.values()), [test_settings.NEW_KEY])
        self.assertTrue(self.form.has_key)

    def test_the_id_of_a_key_is_refused(self):
        self.form["elevenlabs_key"] = "0123456789abcdef" * 4
        self.assertIn("sk_", settings.problem_in(self.form))
        self.form["elevenlabs_key"] = KEY
        self.assertIsNone(settings.problem_in(self.form))


for name in dir(test_settings.Saving):
    if name.startswith("test_"):
        setattr(SavingTheKey, name, None)


if __name__ == "__main__":
    unittest.main()
