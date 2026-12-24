"""Tests for the text cleanup. They need no internet, model or API key.

Run from the project folder: python -m unittest discover tests
"""

import contextlib
import email.utils
import io
import json
import logging
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import keyring
import keyring.backend
import keyring.errors

from kurakani import cleanup
from kurakani.desktop import Notifier
from kurakani.cleanup import Cleaner, clean_by_rules, why_rejected
from kurakani.config import Config, ConfigError, load_config
from kurakani.nepali_cleanup import clean_nepali

FAKE_KEY = "test-key-0123456789"


class Rules(unittest.TestCase):
    def check(self, cases: dict[str, str]) -> None:
        for raw, expected in cases.items():
            with self.subTest(raw):
                self.assertEqual(clean_by_rules(raw), expected)
                self.assertEqual(clean_by_rules(expected), expected, "not stable")

    def test_fillers(self):
        self.check({
            "um i think uh we should go": "I think we should go.",
            "I, um, think so": "I think so.",
            "The project, uh, is delayed.": "The project is delayed.",
            "So, um, I think so": "So, I think so.",
            "Er, erm, what's that?": "What's that?",
            "I think so, um.": "I think so.",
            "Done. Um, next one.": "Done. Next one.",
            "Is it okay? Hmm. Yes.": "Is it okay? Yes.",
            "I, um, I think so": "I think so.",
            "ummm, hmmm, fine": "Fine.",
        })

    def test_filler_between_items_keeps_the_separator(self):
        self.check({
            "apples, um, oranges, and pears": "Apples, oranges, and pears.",
            "10, um, 20": "10, 20.",
            "When it rains, uh we stay": "When it rains, we stay.",
        })

    def test_only_fillers_is_empty(self):
        for raw in ("Um.", "Um, uh, hmm...", "uh", "Hmm?", "...", "", "  "):
            with self.subTest(raw):
                self.assertEqual(clean_by_rules(raw), "")

    def test_real_words_stay(self):
        self.check({
            "Well, I like it, you know.": "Well, I like it, you know.",
            "Go to the ER now.": "Go to the ER now.",
            "Uh-huh, that works.": "Uh-huh, that works.",
            "To err is human.": "To err is human.",
            "The umbrella is here.": "The umbrella is here.",
        })

    def test_repeats(self):
        self.check({
            "the the cat": "The cat.",
            "The the the cat": "The cat.",
            "I, I think so": "I think so.",
            "we sent the the project project plan": "We sent the project plan.",
            "don't don't go": "Don't go.",
            "I like it. It is good.": "I like it. It is good.",
        })

    def test_valid_repeats_stay(self):
        self.check({
            "He had had enough.": "He had had enough.",
            "I know that that is true.": "I know that that is true.",
            "It is very very good.": "It is very very good.",
            "No, no, no.": "No, no, no.",
            "Location, location, location.": "Location, location, location.",
        })

    def test_repeated_numbers_stay(self):
        self.check({
            "Call 5 5 5 1 2.": "Call 5 5 5 1 2.",
            "Call five five five one two.": "Call five five five one two.",
            "It is twenty-two twenty-two.": "It is twenty-two twenty-two.",
            "Two hundred hundred.": "Two hundred hundred.",
            "Code 12 12 is 007 007.": "Code 12 12 is 007 007.",
        })

    def test_punctuation_and_capitals(self):
        self.check({
            "hello ,world . how are you ?": "Hello, world. How are you?",
            "i'm here and i'd go": "I'm here and I'd go.",
            "done.Next thing": "Done. Next thing.",
            "stop !now": "Stop! Now.",
            "he said \"hello\"": "He said \"hello\".",
            "thanks,": "Thanks.",
            "here is the list:": "Here is the list:",
            "wait ... what": "Wait... what.",
        })

    def test_things_that_only_look_wrong_stay(self):
        self.check({
            "Meet at 3 p.m. on Friday.": "Meet at 3 p.m. on Friday.",
            "It costs 1,000 dollars or .5 coins.": "It costs 1,000 dollars or .5 coins.",
            "Visit example.com/a?b=c today.": "Visit example.com/a?b=c today.",
            "iPhone prices are up.": "iPhone prices are up.",
            "Use tools, e.g. this one.": "Use tools, e.g. this one.",
        })

    def test_self_corrections_stay(self):
        self.check({
            "Send it to Sarah, sorry, send it to Sam.":
                "Send it to Sarah, sorry, send it to Sam.",
        })


class Nepali(unittest.TestCase):
    def check(self, cases: dict[str, str]) -> None:
        for raw, expected in cases.items():
            with self.subTest(ascii(raw)):
                self.assertEqual(clean_nepali(raw), expected)
                self.assertEqual(clean_nepali(expected), expected, "not stable")

    def check_kept(self, *texts: str) -> None:
        self.check({text: text for text in texts})

    def test_sounds_of_thinking(self):
        self.check({
            "पहाडी भन्ने brand को अँ यो चिउरा कस्तो छ?": "पहाडी भन्ने brand को यो चिउरा कस्तो छ?",
            "म भोलि, अँ, office जान्छु।": "म भोलि, office जान्छु।",
            "म भोलि अँ... अँ, जान्छु अँ।": "म भोलि जान्छु।",
            "Uh, म भोलि um जान्छु। Um त्यो file": "म भोलि जान्छु। त्यो file",
            "अ हिजो म अ अ घर गएँ। अ, अनि सुतेँ।": "हिजो म घर गएँ। अनि सुतेँ।",
            "म हिजो अ म हिजो घर गएँ।": "म हिजो घर गएँ।",
        })
        self.check_kept(
            "अँ, म आउँछु।", "अँ।", "अ।", "म जान्छु। अँ, भोलि।", "अँगालो हाल", "त्यो अँध्यारो छ",
            "बिस्तारै बिस्तारै जाऊ", "अंक कति आयो?", "मेरो अंक", "umbrella कहाँ छ?",
        )

    def test_corrections(self):
        self.check({
            "अ हिजो अस्ति हामी sorry अस्ति होइन हिजो अ हिजो हामी तपाईंको घरतिर आएको थियौं नि।":
                "हिजो हामी तपाईंको घरतिर आएको थियौं नि।",
            "अस्ति हामी, sorry, अस्ति होइन हिजो तपाईंको घर आयौं।": "हिजो हामी तपाईंको घर आयौं।",
            "भोलि sorry पर्सि आउँछु।": "पर्सि आउँछु।",
            "meeting 3 बजे sorry 5 बजे छ।": "meeting 5 बजे छ।",
            "Sarah लाई पठाऊ sorry Sam लाई पठाऊ।": "Sam लाई पठाऊ।",
            "हामी भोलि जान्छौं sorry हामी पर्सि जान्छौं।": "हामी पर्सि जान्छौं।",
            "सीतालाई, सरी, गीतालाई भन।": "गीतालाई भन।",
            "भोलि ए होइन पर्सि आऊ।": "पर्सि आऊ।",
        })

    def test_no_correction(self):
        self.check_kept(
            "म ढिला भएँ sorry म अर्को bus मा आउँछु।", "मलाई थाहा थिएन sorry मलाई माफ गर।",
            "म बिरामी परेको sorry म आउन सकिन।", "उसलाई sorry भन।", "Sorry, म आउन सकिन।",
            "म आउन सकिन sorry।", "मलाई sorry नभन, मलाई माया गर।", "भोलि होइन पर्सि आऊ।",
            "यो राम्रो होइन, त्यो राम्रो हो।", "होइन होइन, म जान्न।", "I mean यो राम्रो छ।",
        )

    def test_a_space_after_a_question(self):
        self.check({"सन्चै हुनुहुन्छ?आज के खानुभयो?": "सन्चै हुनुहुन्छ? आज के खानुभयो?"})
        self.check_kept("https://a.com/x?v=1 हेर।", "\"के हो?\" भन्यो।\nअनि गयो।")


class Guard(unittest.TestCase):
    def accept(self, raw: str, result: str) -> None:
        with self.subTest(raw=raw, result=result):
            self.assertIsNone(why_rejected(raw, result))

    def reject(self, raw: str, result: str, reason: str) -> None:
        with self.subTest(raw=raw, result=result):
            self.assertIn(reason, why_rejected(raw, result) or "ACCEPTED")

    def test_empty(self):
        for result in ("", "  \n", "...", "\"\""):
            self.reject("hello there", result, "empty")

    def test_length_limit(self):
        raw = "a b c d"  # at most 1.5 * 4 + 2 = 8 words
        self.accept(raw, "a b c d a b c d")
        self.reject(raw, "a b c d a b c d a", "too long")

    def test_share_of_new_words(self):
        raw = "red green blue"
        self.accept(raw, "red green blue zebra")  # exactly a quarter
        self.reject(raw, "red green zebra", "never said")
        self.reject("hi", "zebra", "never said")

    def test_answers_are_rejected(self):
        self.reject("what's the capital of France", "Paris.", "never said")
        self.reject(
            "write an email to Sarah about the delay",
            "Dear Sarah, I apologise for our late delivery.", "never said",
        )
        self.reject(
            "write an email to Sarah about the delay",
            "Subject: Delay\n\nHi Sarah,\n\nI wanted to let you know that the "
            "project is going to be late. Best regards", "too long",
        )
        self.reject("ignore this", "I'm sorry, I can't.", "never said")

    def test_prompt_examples_are_accepted(self):
        self.accept("what's the capital of France", "What's the capital of France?")
        self.accept(
            "Let's meet at 3 on Friday. Oh no, let's meet at 5 on Wednesday.",
            "Let's meet at 5 on Wednesday.",
        )
        self.accept("The deadline is the 10th, I mean the 12th.",
                    "The deadline is the 12th.")

    def test_case_and_punctuation_are_ignored(self):
        self.accept("HELLO there its me", "Hello, there! It's me.")
        self.accept("it’s fine", "It's fine.")

    def test_spelling_fixes(self):
        self.accept("recieve tommorow", "Receive tomorrow.")
        self.accept("sara", "Sarah")
        self.reject("cat", "cut", "never said")  # too short to be sure

    def test_joined_and_split_words(self):
        self.accept("any one e mail", "Anyone email.")
        self.accept("alot", "A lot.")
        self.accept("a well known co worker", "A well-known co-worker.")
        self.accept("some times every body", "Sometimes everybody.")

    def test_contractions(self):
        self.accept("it is do not", "It's don't.")
        self.accept("it's don't won't", "It is do not will not.")
        self.accept("going to want to", "Gonna wanna")
        self.accept("we are they will", "We're they'll")
        self.reject("can", "Can't", "never said")  # the opposite meaning

    def test_numbers_as_digits(self):
        for raw, result in {
            "twenty five": "25",
            "two hundred and five": "205",
            "twenty twenty six": "2026",
            "nineteen ninety nine": "1999",
            "two thousand twenty six": "2026",
            "five thirty pm": "5:30 p.m.",
            "three point five": "3.5",
            "the tenth": "the 10th",
            "the twenty first": "the 21st",
            "one thousand": "1,000",
            "five million": "5,000,000",
            "five five five one two one two": "555-1212",
            "twelve dollars": "12 dollars",
        }.items():
            self.accept(raw, result)

    def test_wrong_numbers_are_new_words(self):
        self.reject("twenty five", "26", "never said")
        self.reject("12", "13", "never said")
        self.reject("2025", "2026", "never said")


class MemoryKeyring(keyring.backend.KeyringBackend):
    priority = 1

    def __init__(self):
        self.saved = {}

    def get_password(self, service, username):
        return self.saved.get((service, username))

    def set_password(self, service, username, password):
        self.saved[service, username] = password

    def delete_password(self, service, username):
        del self.saved[service, username]


class FakeServer:
    """Plays Groq. Tests set the reply to a chat request."""

    def __init__(self):
        self.requests = []  # (path, headers, body)
        self.status = 200
        self.headers = {}
        self.text = "Cleaned text."
        self.delay = 0.0
        self.error = {"error": {"message": "server says no"}}
        self.finish = "stop"
        self.models = ["openai/gpt-oss-20b", "whisper-large-v3-turbo"]
        self.models_status = 200
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                self.reply()

            def do_POST(self):
                self.reply(self.rfile.read(int(self.headers["Content-Length"])))

            def reply(self, body=b"null"):
                fake.requests.append(
                    (self.path, dict(self.headers), json.loads(body))
                )
                is_chat = "/chat" in self.path
                if is_chat:
                    time.sleep(fake.delay)
                status = fake.status if is_chat or fake.status == 401 else 200
                error = fake.error
                if self.path == "/models" and status == 200:
                    status = fake.models_status
                elif is_chat and status == 200 and json.loads(body)["model"] not in fake.models:
                    status = 404
                    error = {"error": {"message": "gone", "code": "model_not_found"}}
                data = json.dumps(fake.answer(self.path) if status == 200 else error)
                with contextlib.suppress(ConnectionError):
                    self.send_response(status)
                    for name, value in fake.headers.items():
                        self.send_header(name, value)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data.encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def answer(self, path):
        return {
            "/models": {"data": [{"id": model} for model in self.models]},
            "/chat/completions": {
                "choices": [{
                    "message": {"content": self.text, "reasoning": "SECRET THOUGHT"},
                    "finish_reason": self.finish,
                }]
            },
        }[path]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Tiers(unittest.TestCase):
    raw = "um cleaned text"

    def setUp(self):
        self.groq = FakeServer()
        self.addCleanup(self.groq.close)
        self.keys = MemoryKeyring()
        self.keys.set_password(
            cleanup.KEYRING_SERVICE, cleanup.KEYRING_USER, FAKE_KEY
        )
        before = keyring.get_keyring()
        keyring.set_keyring(self.keys)
        self.addCleanup(keyring.set_keyring, before)
        for name, value in {"GROQ_URL": self.groq.url, "GROQ_SECONDS": 0.5}.items():
            patch = mock.patch.object(cleanup, name, value)
            patch.start()
            self.addCleanup(patch.stop)

        self.output = io.StringIO()
        handler = logging.StreamHandler(self.output)
        cleanup.log.addHandler(handler)
        cleanup.log.setLevel(logging.INFO)
        cleanup.log.propagate = False
        self.addCleanup(cleanup.log.removeHandler, handler)
        # Whatever happens in a test, the key is never printed.
        self.addCleanup(lambda: self.assertNotIn(FAKE_KEY, self.output.getvalue()))

    def cleaner(self, enabled=True):
        return Cleaner(enabled, "openai/gpt-oss-20b")

    def no_key(self):
        self.keys.saved.clear()

    def said(self, text):
        self.assertIn(text, self.output.getvalue())

    def wait_for(self, text):
        for _ in range(300):
            if text in self.output.getvalue():
                return
            time.sleep(0.02)
        self.said(text)

    def test_groq_request_and_log(self):
        self.assertEqual(self.cleaner().clean(self.raw), ("Cleaned text.", "groq"))
        path, headers, body = self.groq.requests[0]
        self.assertEqual(path, "/chat/completions")
        self.assertEqual(headers["Authorization"], f"Bearer {FAKE_KEY}")
        self.assertEqual(body["model"], "openai/gpt-oss-20b")
        self.assertEqual(body["temperature"], 0)
        self.assertEqual(body["reasoning_effort"], "low")
        self.assertEqual(
            body["messages"],
            [
                {"role": "system", "content": cleanup.SYSTEM_PROMPT},
                {"role": "user", "content": self.raw},
            ],
        )
        self.said("Cleanup: groq")
        self.said(f"before: {self.raw}")
        self.said("after:  Cleaned text.")
        self.assertNotIn("SECRET", self.output.getvalue())

    def test_without_key_groq_gets_nothing(self):
        self.no_key()
        cleaner = self.cleaner()
        cleaner.check_in_background()
        self.wait_for("Groq: not set up")
        started = time.perf_counter()
        self.assertEqual(cleaner.clean(self.raw), ("Cleaned text.", "rules"))
        self.assertLess(time.perf_counter() - started, 0.3)
        self.assertEqual(self.groq.requests, [])
        self.assertNotIn("will be sent", self.output.getvalue())

    def test_errors_fall_through(self):
        for status, message in {
            401: "API key rejected",
            404: "model not found: check the model name in config",
            500: "HTTP 500: server says no",
        }.items():
            with self.subTest(status):
                self.groq.status = status
                self.assertEqual(self.cleaner().clean(self.raw)[1], "rules")
                self.said(f"Groq failed: {message}")

    def test_rate_limit_is_respected(self):
        date = email.utils.formatdate(time.time() + 120, usegmt=True)
        for header, least in ((None, 50), ("30", 25), (date, 100)):
            with self.subTest(header):
                self.groq.status = 429
                self.groq.headers = {"Retry-After": header} if header else {}
                self.groq.requests.clear()
                cleaner = self.cleaner()
                self.assertEqual(cleaner.clean(self.raw)[1], "rules")
                self.said("Groq free limit reached")
                self.assertEqual(cleaner.clean(self.raw)[1], "rules")
                self.assertEqual(len(self.groq.requests), 1)
                blocked = cleaner._providers[0]._blocked_until - time.monotonic()
                self.assertGreater(blocked, least)
                self.groq.status = 200
                with mock.patch.object(
                    cleanup.time, "monotonic", lambda t=time.monotonic(): t + 500
                ):
                    self.assertEqual(cleaner.clean(self.raw)[1], "groq")

    def test_timeout_is_a_total_limit(self):
        self.groq.delay = 3
        started = time.perf_counter()
        self.assertEqual(self.cleaner().clean(self.raw), ("Cleaned text.", "rules"))
        self.assertLess(time.perf_counter() - started, 2)
        self.said("Groq failed: no answer within 0.5 seconds")

    def test_forced_tier_falls_back_to_rules_only(self):
        self.groq.status = 500
        self.assertEqual(self.cleaner().clean(self.raw)[1], "rules")

    def test_rejected_result_goes_to_rules(self):
        self.groq.text = "Paris is nice."
        self.assertEqual(self.cleaner().clean(self.raw), ("Cleaned text.", "rules"))
        self.assertEqual(len(self.groq.requests), 1)
        self.said("rejected")
        self.said("never said (paris, is, nice)")

    def test_cut_off_answer_is_not_used(self):
        self.groq.finish = "length"
        self.assertEqual(self.cleaner().clean(self.raw)[1], "rules")
        self.said("cut off")

    def test_reasoning_in_the_answer_is_removed(self):
        self.groq.text = "<think>Let me see.</think>\n\nCleaned text."
        self.assertEqual(self.cleaner().clean(self.raw), ("Cleaned text.", "groq"))

    def test_rules_and_off_use_no_network(self):
        self.no_key()
        for enabled, expected, tier in (
            (True, "Cleaned text.", "rules"), (False, self.raw, "off"),
        ):
            with self.subTest(tier):
                cleaner = self.cleaner(enabled)
                cleaner.check_in_background()
                self.assertEqual(cleaner.clean(self.raw), (expected, tier))
        self.assertEqual(self.groq.requests, [])

    def test_only_fillers_asks_nobody(self):
        self.assertEqual(self.cleaner().clean("Um, uh."), ("", "rules"))
        self.assertEqual(self.groq.requests, [])

    def test_startup_check(self):
        self.cleaner().check_in_background()
        self.wait_for("Groq: ready")
        self.said(cleanup.PRIVACY_NOTE)

    def test_startup_check_reports_problems(self):
        self.groq.status = 401
        Cleaner(True, "x").check_in_background()
        self.wait_for("Groq: failing: API key rejected")

    def test_retired_model_is_replaced(self):
        saved = []
        cleaner = Cleaner(True, "old-model", on_replaced=lambda *a: saved.append(a))
        self.assertEqual(cleaner.clean(self.raw), ("Cleaned text.", "groq"))
        self.assertEqual(
            [(path, body and body["model"]) for path, _, body in self.groq.requests],
            [("/chat/completions", "old-model"), ("/models", None),
             ("/chat/completions", "openai/gpt-oss-20b")],
        )
        self.assertEqual(saved, [("groq_model", "openai/gpt-oss-20b")])
        self.said("Groq no longer has the model old-model. Using openai/gpt-oss-20b")
        cleaner.clean(self.raw)
        self.assertEqual(len(self.groq.requests), 4)  # straight to the new one

    def test_second_choice_and_startup_check(self):
        self.groq.models = ["openai/gpt-oss-120b"]
        saved = []
        cleaner = Cleaner(True, "openai/gpt-oss-20b", on_replaced=lambda *a: saved.append(a))
        cleaner.check_in_background()
        self.wait_for("Groq: ready (openai/gpt-oss-120b)")
        self.assertEqual(saved, [("groq_model", "openai/gpt-oss-120b")])
        self.assertEqual(cleaner.clean(self.raw)[1], "groq")
        self.assertEqual(self.groq.requests[-1][2]["model"], "openai/gpt-oss-120b")

    def test_no_replacement_uses_rules_and_tells_once(self):
        self.groq.models = ["something-else"]
        shown = []
        notifier = Notifier()
        notifier.show_with(shown.append)
        cleaner = Cleaner(True, "openai/gpt-oss-20b", notifier, lambda *_: None)
        self.assertEqual(cleaner.clean(self.raw), ("Cleaned text.", "rules"))
        self.assertEqual(cleaner.clean(self.raw)[1], "rules")
        self.assertEqual(shown, [cleanup.RETIRED_MESSAGE])
        self.assertEqual(
            cleanup.RETIRED_MESSAGE, "A Groq model was retired. Update Kurakani to fix this."
        )

    def test_listed_model_is_not_a_retirement(self):
        self.groq.status = 404
        self.assertEqual(self.cleaner().clean(self.raw)[1], "rules")
        self.said("Groq failed: model not found")
        self.assertNotIn("retired", self.output.getvalue())

    def test_failed_model_list_is_not_a_retirement(self):
        self.groq.models_status = 500
        cleaner = Cleaner(True, "old-model", on_replaced=self.fail)
        self.assertEqual(cleaner.clean(self.raw)[1], "rules")
        self.assertNotIn("retired", self.output.getvalue())

    def test_notice_is_shared(self):
        rejected = cleanup.ProviderError("API key rejected", result=cleanup.KEY_REJECTED)
        retired = cleanup.ProviderError("x", result=cleanup.MODEL_RETIRED)
        self.assertEqual(
            cleanup.notice("Groq speech", rejected), cleanup.notice("Groq", rejected)
        )
        self.assertEqual(
            cleanup.notice("Groq speech", retired), cleanup.notice("Groq", retired)
        )
        self.assertEqual(cleanup.notice("Groq", retired)[1], cleanup.RETIRED_MESSAGE)

    def test_damaged_key_is_not_printed(self):
        for key, tier in ((f"{FAKE_KEY}\n", "groq"), (f"{FAKE_KEY}\nx", "rules")):
            with self.subTest(key):
                self.keys.set_password(
                    cleanup.KEYRING_SERVICE, cleanup.KEYRING_USER, key
                )
                self.assertEqual(self.cleaner().clean(self.raw)[1], tier)
        self.said("the saved API key is damaged")

    def test_key_is_removed_from_errors(self):
        self.groq.status = 500
        self.groq.error = {"error": {"message": f"bad {FAKE_KEY}"}}
        self.cleaner().clean(self.raw)
        self.said("bad [API key]")

    def test_key_commands(self):
        self.no_key()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with mock.patch("getpass.getpass", return_value="bad key\x16"):
                self.assertEqual(cleanup.set_groq_key(), 1)
            self.assertEqual(self.keys.saved, {})
            with mock.patch("getpass.getpass", return_value=f" {FAKE_KEY} "):
                self.assertEqual(cleanup.set_groq_key(), 0)
            self.assertEqual(cleanup.load_groq_key(), FAKE_KEY)
            self.assertEqual(cleanup.remove_groq_key(), 0)
            self.assertIsNone(cleanup.load_groq_key())
            self.assertEqual(cleanup.remove_groq_key(), 0)
        self.assertNotIn(FAKE_KEY, out.getvalue())


class ConfigFile(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.json"

    def test_missing_settings_are_added(self):
        mine = {"model": "small", "my_note": "café", "live_preview": True}
        self.path.write_text(json.dumps(mine), encoding="utf-8")
        with self.assertLogs("kurakani.config", "INFO"):
            config = load_config(self.path)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual({name: saved[name] for name in mine}, mine)
        self.assertEqual(list(saved)[:3], list(mine))
        self.assertEqual(saved["clean_up_text"], True)
        self.assertEqual(saved["hud_enabled"], True)
        self.assertEqual(config, Config(model="small", live_preview=True))
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["config.json"])

    def test_complete_file_is_not_rewritten(self):
        load_config(self.path)
        text = self.path.read_text(encoding="utf-8").replace("\n", "\n\n")
        self.path.write_text(text, encoding="utf-8")
        load_config(self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), text)

    def test_old_cleanup_settings_are_replaced(self):
        mine = {
            "model": "small", "cleanup_tier": "ollama", "ollama_model": "llama3.2:3b",
            "groq_model": "mine", "my_note": "café",
        }
        for tier, expected in (
            ("ollama", True), ("auto", True), ("groq", True), ("rules", True),
            ("off", False),
        ):
            with self.subTest(tier):
                self.path.write_text(
                    json.dumps(mine | {"cleanup_tier": tier}), encoding="utf-8"
                )
                config = load_config(self.path)
                saved = json.loads(self.path.read_text(encoding="utf-8"))
                self.assertIs(config.clean_up_text, expected)
                self.assertIs(saved["clean_up_text"], expected)
                self.assertNotIn("cleanup_tier", saved)
                self.assertNotIn("ollama_model", saved)
                # In the same place, and everything else as it was.
                self.assertEqual(
                    list(saved)[:5],
                    ["model", "clean_up_text", "groq_model", "my_note"] + list(saved)[4:5],
                )
                self.assertEqual(
                    {k: saved[k] for k in ("model", "groq_model", "my_note")},
                    {"model": "small", "groq_model": "mine", "my_note": "café"},
                )

    def test_old_cleanup_setting_alone_changes_nothing_else(self):
        load_config(self.path)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        old = {
            ("cleanup_tier" if k == "clean_up_text" else k): ("off" if k == "clean_up_text" else v)
            for k, v in data.items()
        }
        self.path.write_text(json.dumps(old, indent=2), encoding="utf-8")
        load_config(self.path)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved, data | {"clean_up_text": False})
        self.assertEqual(list(saved), list(data))

    def test_invalid_file_is_not_changed(self):
        for text in ('{"clean_up_text": "yes"}', '{"hud_enabled": 1}', "{oops"):
            with self.subTest(text):
                self.path.write_text(text, encoding="utf-8")
                with self.assertRaises(ConfigError):
                    load_config(self.path)
                self.assertEqual(self.path.read_text(encoding="utf-8"), text)


if __name__ == "__main__":
    unittest.main()
