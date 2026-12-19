"""Groq key setup: robust secret lookup, fix-box text, connection test.

No real key is used anywhere here — fake values only, Groq always mocked.
"""
import os
import pathlib
import sys
import unittest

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
        for phrase in ("Secrets", "Save", "Reboot", "Groq key: Set",
                       "biomed-equipment-copilot1", "console.groq.com"):
            self.assertIn(phrase, joined)
        checklist = " ".join(rules.GROQ_FIX_CHECKLIST)
        for phrase in ("exactly GROQ_API_KEY", "Quotes", "SAME app",
                       "Save AND Reboot", "Never put the key in GitHub"):
            self.assertIn(phrase, checklist)
        self.assertIn(".streamlit/secrets.toml", rules.GROQ_FIX_LOCAL_NOTE)

    def test_fix_box_wired_into_controls_and_settings(self):
        ui = (ROOT / "ui" / "components.py").read_text()
        self.assertIn("groq_fix_box(key_prefix)", ui)      # chat / Ask
        self.assertIn('groq_fix_box("settings")', ui)      # Settings
        self.assertIn("Test Groq connection", ui)
        self.assertIn("no file text", ui)


def fake_client_factory(reply="OK", error=None, seen=None):
    class Msg:
        content = reply

    class Choice:
        message = Msg()

    class Completion:
        choices = [Choice()]

    class Completions:
        def create(self, **kwargs):
            if seen is not None:
                seen.update(kwargs)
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
        self.assertLessEqual(seen["max_tokens"], 16)
        self.assertNotIn("fake-key", message)

    def test_failures_plain_and_key_never_echoed(self):
        for status, phrase in ((401, "rejected the key"),
                               (404, "not found"),
                               (429, "rate limit")):
            ok, message = groq_adapter.test_connection(
                "fake-key",
                client_factory=fake_client_factory(
                    error=FakeHttpError(status)))
            self.assertFalse(ok)
            self.assertIn(phrase, message)
            self.assertNotIn("fake-key", message)


if __name__ == "__main__":
    unittest.main()
