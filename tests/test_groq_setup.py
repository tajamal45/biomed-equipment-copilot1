"""Groq key setup + adapter robustness (starts-and-stops fix).

Robust secret lookup, Settings setup text, connection test, and the
answer-truncation fixes: reasoning off, 4096 budget, length-continue,
empty/transient retry, parameter-name fallback.

No real key is used anywhere here — fake values only, Groq always mocked.
"""
import os
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from domain import rules  # noqa: E402
from infrastructure import groq_adapter, server_config  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent


class SecretResolverTest(unittest.TestCase):
    def resolve(self, secrets=None, environ=None, name="GROQ_API_KEY",
                default=""):
        return server_config.resolve_secret(
            name, secrets or {}, environ or {}, default)

    def test_exact_and_case_insensitive(self):
        self.assertEqual(self.resolve({"GROQ_API_KEY": "fake-key-1"}),
                         "fake-key-1")
        self.assertEqual(self.resolve({"groq_api_key": "fake-key-2"}),
                         "fake-key-2")
        self.assertEqual(self.resolve({"Groq_Api_Key": "fake-key-3"}),
                         "fake-key-3")

    def test_alias_and_nested_section(self):
        self.assertEqual(self.resolve({"GROQ_KEY": "fake-alias"}),
                         "fake-alias")
        self.assertEqual(self.resolve({"groq": {"api_key": "fake-nested"}}),
                         "fake-nested")
        self.assertEqual(self.resolve({"Groq": {"API_KEY": "fake-nested2"}}),
                         "fake-nested2")

    def test_quotes_whitespace_and_placeholder(self):
        self.assertEqual(
            self.resolve({"GROQ_API_KEY": '  "fake quoted key"  '}),
            "fakequotedkey")  # whitespace removed from API keys
        self.assertEqual(
            self.resolve({"GROQ_API_KEY": "'fake-single'"}), "fake-single")
        self.assertEqual(
            self.resolve({"GROQ_API_KEY": "paste-your-new-groq-key-here"}),
            "")
        self.assertEqual(self.resolve({"GROQ_API_KEY": "   "}), "")

    def test_env_fallback_and_secrets_win(self):
        self.assertEqual(self.resolve({}, {"groq_api_key": "env-key"}),
                         "env-key")
        self.assertEqual(
            self.resolve({"GROQ_API_KEY": "secret-key"},
                         {"GROQ_API_KEY": "env-key"}), "secret-key")
        self.assertEqual(self.resolve({}, {}), "")

    def test_model_and_admin_password_variants(self):
        self.assertEqual(
            self.resolve({"groq": {"model": '"other/model"'}},
                         name="GROQ_MODEL"), "other/model")
        self.assertEqual(
            self.resolve({"admin_password": ' "my pass" '},
                         name="ADMIN_PASSWORD"), "my pass")
        self.assertEqual(
            self.resolve({}, name="ADMIN_PASSWORD", default="admin123"),
            "admin123")


class FixBoxTextTest(unittest.TestCase):
    def test_fix_toml_steps_and_checklist(self):
        self.assertIn('GROQ_API_KEY = "paste-your-new-groq-key-here"',
                      rules.GROQ_FIX_TOML)
        self.assertIn('ADMIN_PASSWORD = "your-new-strong-password"',
                      rules.GROQ_FIX_TOML)
        joined = " ".join(rules.GROQ_FIX_STEPS)
        for phrase in ("Secrets", "Save", "Reboot", "🤖 AI: ON",
                       "biomed-equipment-copilot1", "console.groq.com"):
            self.assertIn(phrase, joined)
        checklist = " ".join(rules.GROQ_FIX_CHECKLIST)
        for phrase in ("exactly GROQ_API_KEY", "Quotes", "SAME app",
                       "Save AND Reboot", "Never put the key in GitHub"):
            self.assertIn(phrase, checklist)
        self.assertIn(".streamlit/secrets.toml", rules.GROQ_FIX_LOCAL_NOTE)

    def test_no_box_small_status_setup_only_in_settings(self):
        ui = (ROOT / "ui" / "components.py").read_text()
        pages = (ROOT / "ui" / "pages.py").read_text()
        # No consent tick-box / big fix box anywhere in the UI.
        for banned in ("Allow Groq AI answer", "groq_fix_box",
                       "groq_ai_controls", "st.checkbox(\n            f\"✅"):
            self.assertNotIn(banned, ui + pages)
        # Small status line on chat/Ask; setup steps + test button Settings.
        self.assertIn('groq_ai_status("files")', pages)
        self.assertIn('groq_ai_status("manual")', pages)
        self.assertIn("groq_setup_steps()", ui)
        self.assertEqual(ui.count("groq_test_button("), 2)  # def + Settings
        self.assertIn("Test Groq connection", ui)
        self.assertIn("no file text", ui)
        self.assertIn("AI is answering…", pages)  # spinner, not "stopped"


def fake_client_factory(reply="OK", error=None, seen=None,
                        finish_reason="stop"):
    class Msg:
        content = reply

    class Choice:
        message = Msg()

    Choice.finish_reason = finish_reason

    class Completion:
        choices = [Choice()]

    class Completions:
        def create(self, **kwargs):
            if seen is not None:
                seen.update(kwargs)
                seen.setdefault("calls", []).append(kwargs)
            if error is not None:
                raise error
            return Completion()

    class Chat:
        completions = Completions()

    class Client:
        chat = Chat()

    return lambda api_key: Client()


class FakeHttpError(Exception):
    def __init__(self, status_code):
        super().__init__("fake http error with fake-key-inside")
        self.status_code = status_code


class TestConnectionTest(unittest.TestCase):
    def test_missing_key_no_call(self):
        called = []
        ok, message = groq_adapter.test_connection(
            "", client_factory=lambda k: called.append(k))
        self.assertFalse(ok)
        self.assertIn("add GROQ_API_KEY in Streamlit Secrets", message)
        self.assertEqual(called, [])

    def test_success_uses_fixed_model_tiny_ping(self):
        seen = {}
        ok, message = groq_adapter.test_connection(
            "fake-key", client_factory=fake_client_factory(seen=seen))
        self.assertTrue(ok)
        self.assertIn("Groq working", message)
        self.assertIn("qwen/qwen3.8-27b", message)
        self.assertEqual(seen["model"], "qwen/qwen3.8-27b")
        self.assertLessEqual(seen["max_completion_tokens"], 16)
        self.assertEqual(seen["reasoning_effort"], "none")
        self.assertNotIn("fake-key", message)

    def test_failures_plain_and_key_never_echoed(self):
        for status, phrase in ((401, "rejected the key"),
                               (404, "not found"),
                               (429, "rate limit")):
            with mock.patch.object(groq_adapter.time, "sleep",
                                   lambda *_: None):
                ok, message = groq_adapter.test_connection(
                    "fake-key",
                    client_factory=fake_client_factory(
                        error=FakeHttpError(status)))
            self.assertFalse(ok)
            self.assertIn(phrase, message)
            self.assertNotIn("fake-key", message)


class ScriptedFactory:
    """Fake Groq client returning/raising scripted outcomes in order.
    Each outcome: (reply, finish_reason) or an Exception instance."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []
        self.timeout = None

    def __call__(self, api_key, timeout=None):
        self.timeout = timeout
        outer = self

        class Completions:
            def create(self, **kwargs):
                outer.calls.append(kwargs)
                outcome = outer.outcomes.pop(0)
                if isinstance(outcome, Exception):
                    raise outcome
                reply, finish = outcome

                class Msg:
                    content = reply

                class Choice:
                    message = Msg()
                    finish_reason = finish

                class Completion:
                    choices = [Choice()]

                return Completion()

        class Chat:
            completions = Completions()

        class Client:
            chat = Chat()

        return Client()


class AdapterStartsStopsTest(unittest.TestCase):
    """Answer must not start then stop: reasoning off, big budget,
    continue on length, retry empty/transient, param fallback."""

    def ask(self, factory):
        return groq_adapter.answer_from_files(
            "fake-key", "", "fault code E42?", "[guide.md, p. 1] excerpt",
            client_factory=factory)

    def test_qwen_params_reasoning_none_4096_timeout(self):
        factory = ScriptedFactory([("Answer [guide.md, p. 1].", "stop")])
        self.assertIn("Answer", self.ask(factory))
        call = factory.calls[0]
        self.assertEqual(call["model"], "qwen/qwen3.8-27b")
        self.assertEqual(call["reasoning_effort"], "none")
        self.assertEqual(call["max_completion_tokens"], 4096)
        self.assertEqual(call["temperature"], 0.7)
        self.assertEqual(call["top_p"], 0.8)
        self.assertEqual(factory.timeout, 60.0)

    def test_length_finish_auto_continues_and_appends(self):
        factory = ScriptedFactory([
            ("First part of the answer", "length"),
            ("second part [guide.md, p. 1].", "stop"),
        ])
        text = self.ask(factory)
        self.assertEqual(
            text, "First part of the answer second part [guide.md, p. 1].")
        self.assertEqual(len(factory.calls), 2)
        continue_msgs = factory.calls[1]["messages"]
        self.assertIn("Continue exactly from where you stopped",
                      continue_msgs[-1]["content"])
        self.assertEqual(continue_msgs[-2]["role"], "assistant")

    def test_empty_then_success_retries_once(self):
        factory = ScriptedFactory([
            ("<think>only thinking</think>", "stop"),
            ("Real answer [guide.md, p. 1].", "stop"),
        ])
        self.assertIn("Real answer", self.ask(factory))
        self.assertEqual(len(factory.calls), 2)

    def test_empty_twice_plain_error(self):
        factory = ScriptedFactory([("", "stop"), ("  ", "stop")])
        with self.assertRaises(RuntimeError) as ctx:
            self.ask(factory)
        self.assertIn("empty answer", str(ctx.exception))

    def test_transient_429_and_500_retry_once(self):
        for status in (429, 503):
            factory = ScriptedFactory([
                FakeHttpError(status),
                ("Recovered [guide.md, p. 1].", "stop"),
            ])
            with mock.patch.object(groq_adapter.time, "sleep",
                                   lambda *_: None):
                self.assertIn("Recovered", self.ask(factory))
            self.assertEqual(len(factory.calls), 2)

    def test_param_rejection_falls_back(self):
        # SDK/model rejects reasoning_effort, then max_completion_tokens.
        factory = ScriptedFactory([
            TypeError("unexpected keyword argument 'reasoning_effort'"),
            FakeHttpError(400),
            ("Fallback answer [guide.md, p. 1].", "stop"),
        ])
        # 400 message must name the param to trigger fallback:
        factory.outcomes[1] = Exception(
            "max_completion_tokens is not supported")
        factory.outcomes[1].status_code = 400
        self.assertIn("Fallback answer", self.ask(factory))
        self.assertNotIn("reasoning_effort", factory.calls[1])
        self.assertIn("max_tokens", factory.calls[2])
        self.assertNotIn("max_completion_tokens", factory.calls[2])


if __name__ == "__main__":
    unittest.main()
