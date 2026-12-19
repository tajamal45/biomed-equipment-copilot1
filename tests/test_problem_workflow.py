"""Tests for the problem-first architecture.

Each test maps to a problem-statement risk: wrong model, invented answer,
missing source, separate ticket documentation, prescribed PM, undocumented part.
Run: python -m unittest discover -s tests -v
"""
import os
import pathlib
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from application import use_cases
from application.demo import load_demo
from domain import rules
from domain.models import DeviceIdentity
from infrastructure import sqlite_repository as repo
from infrastructure import groq_adapter

X100 = DeviceIdentity("Acme", "VitaMonitor X100")
X1000 = DeviceIdentity("Acme", "VitaMonitor X1000")


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        fd, self.db = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        repo.init_db(self.db)
        load_demo(self.db)

    def tearDown(self):
        os.unlink(self.db)

    # Gate: no exact model = no answer --------------------------------------
    def test_no_device_is_blocked(self):
        ans = use_cases.ask_manual(None, "What does fault code E42 mean?",
                                   db_path=self.db)
        self.assertEqual(ans.status, "blocked_no_device")
        self.assertEqual(ans.sources, [])
        self.assertEqual(ans.ai_text, "")
        with self.assertRaises(ValueError):
            rules.require_exact_device("Acme", "")
        with self.assertRaises(ValueError):
            use_cases.identify_device("", "X100", db_path=self.db)

    def test_wrong_model_isolation_x100_vs_x1000(self):
        ans = use_cases.ask_manual(X100, "What does fault code E42 mean?",
                                   db_path=self.db)
        self.assertEqual(ans.status, "evidence_only")
        joined = " ".join(s.excerpt for s in ans.sources)
        self.assertIn("sensor cable", joined)
        self.assertNotIn("display module", joined)  # X1000 meaning must not leak
        self.assertTrue(all(s.model == "VitaMonitor X100" for s in ans.sources))
        self.assertFalse(rules.same_device("Acme", "VitaMonitor X100",
                                           "Acme", "VitaMonitor X1000"))

    def test_no_manual_for_model(self):
        ans = use_cases.ask_manual(DeviceIdentity("Acme", "NoSuch Z9"),
                                   "fault code?", db_path=self.db)
        self.assertEqual(ans.status, "no_manual")

    # Gate: insufficient evidence = no invented answer -----------------------
    def test_insufficient_evidence_not_found_no_ai(self):
        called = []
        ans = use_cases.ask_manual(
            X100, "What is the helicopter landing pad weight limit?",
            groq_key="fake", consent_to_send=True,
            summariser=lambda *a: called.append(a) or "invented",
            db_path=self.db)
        self.assertEqual(ans.status, "not_found")
        self.assertIn("Not found in this manual", ans.note)
        self.assertEqual(ans.ai_text, "")
        self.assertEqual(called, [])  # Groq never called without evidence

    def test_groq_only_summarises_evidence_with_consent(self):
        seen = {}

        def fake_summariser(key, model, device, question, evidence):
            seen["model"] = model
            seen["evidence"] = evidence
            return "Sensor cable not detected [DEMO, p. 12]."

        # No consent -> evidence only, summariser not called.
        ans = use_cases.ask_manual(X100, "fault code E42", groq_key="fake",
                                   consent_to_send=False,
                                   summariser=fake_summariser, db_path=self.db)
        self.assertEqual(ans.status, "evidence_only")
        self.assertNotIn("evidence", seen)
        # Consent -> answered, and Groq saw only cited X100 excerpts.
        ans = use_cases.ask_manual(X100, "fault code E42", groq_key="fake",
                                   consent_to_send=True,
                                   summariser=fake_summariser, db_path=self.db)
        self.assertEqual(ans.status, "answered")
        self.assertEqual(seen["model"], "qwen/qwen3.8-27b")  # fixed model
        self.assertIn("p. 12", seen["evidence"])
        self.assertNotIn("display module", seen["evidence"])

    # Capture source -> ticket in same flow ----------------------------------
    def test_citation_page_preserved_and_captured(self):
        ans = use_cases.ask_manual(X100, "fault code E42 sensor cable",
                                   db_path=self.db)
        self.assertEqual(ans.sources[0].page, 12)
        self.assertIn("p. 12", use_cases.capture_source(ans))

    def test_ticket_draft_carries_captured_sources(self):
        ans = use_cases.ask_manual(X100, "What does fault code E42 mean?",
                                   db_path=self.db)
        draft = use_cases.prepare_ticket_draft(ans)
        self.assertIn("p. 12", draft["source_refs"])
        self.assertEqual(draft["model"], "VitaMonitor X100")
        tid = use_cases.save_ticket(db_path=self.db, **draft)
        row = repo.list_tickets(db_path=self.db)[0]
        self.assertEqual(row["id"], tid)
        self.assertIn("p. 12", row["source_refs"])
        self.assertEqual(row["status"], "Open")

    # Supporting modules ------------------------------------------------------
    def test_pm_requires_staff_set_date(self):
        with self.assertRaises(ValueError):
            use_cases.record_pm("Task", "", db_path=self.db)
        with self.assertRaises(ValueError):
            use_cases.record_pm("Task", None, db_path=self.db)
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        pm_id = use_cases.record_pm("Overdue demo task", yesterday,
                                    manufacturer="Acme",
                                    model="VitaMonitor X100", db_path=self.db)
        row = [r for r in repo.list_pm_plans(db_path=self.db)
               if r["id"] == pm_id][0]
        self.assertTrue(row["overdue"])
        repo.mark_pm_done(pm_id, db_path=self.db)
        row = [r for r in repo.list_pm_plans(db_path=self.db)
               if r["id"] == pm_id][0]
        self.assertFalse(row["overdue"])

    def test_documented_part_requires_manual_and_page(self):
        with self.assertRaises(ValueError):
            use_cases.record_documented_part(
                "Mystery part", "X-1", "Acme", "VitaMonitor X100",
                manual_name="", page=None, db_path=self.db)
        rows = use_cases.review_parts(X100, db_path=self.db)
        self.assertEqual(rows[0]["part_number"], "DEMO-BAT-100")
        self.assertEqual(rows[0]["page"], 18)
        self.assertEqual(use_cases.review_parts(X1000, db_path=self.db), [])

    def test_duplicate_manual_detected(self):
        _, dup = repo.add_manual_document(
            "Copy.pdf", "Acme", "VitaMonitor X100", [(1, "text")],
            file_hash_value="demo-x100-manual", db_path=self.db)
        self.assertTrue(dup)

    def test_fixed_model_and_admin_override(self):
        self.assertEqual(groq_adapter.DEFAULT_MODEL, "qwen/qwen3.8-27b")
        self.assertEqual(groq_adapter.resolve_model(""), "qwen/qwen3.8-27b")
        self.assertEqual(groq_adapter.resolve_model(None), "qwen/qwen3.8-27b")
        # Admin GROQ_MODEL override only (passed from server config).
        self.assertEqual(groq_adapter.resolve_model("other/model"),
                         "other/model")

    def test_missing_server_key_retrieval_only_admin_message(self):
        ans = use_cases.ask_manual(X100, "fault code E42", groq_key="",
                                   consent_to_send=True, db_path=self.db)
        self.assertEqual(ans.status, "evidence_only")
        self.assertIn("Groq key is not set. App admin: add GROQ_API_KEY "
                      "in Streamlit Secrets, then reboot.", ans.note)

    def test_no_byok_ui_strings(self):
        import glob
        ui_text = ""
        for path in glob.glob(os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "ui", "*.py")):
            ui_text += pathlib.Path(path).read_text()
        for banned in ("Load models from my key", "Paste your free Groq key",
                       "Pick a Groq model", "Groq API key",
                       "Remove my key", "groq_panel"):
            self.assertNotIn(banned, ui_text)

    def test_qwen_reasoning_stripped_from_answer(self):
        class Msg: content = "<think>secret reasoning</think>Answer [x, p. 1]."
        class Choice: message = Msg()
        class Completion: choices = [Choice()]
        self.assertEqual(groq_adapter._extract_text(Completion()),
                         "Answer [x, p. 1].")

    def test_topics_match_problem_statement(self):
        self.assertEqual(rules.TOPICS, ["Fault explanation",
                                        "Inspection requirement",
                                        "Accessory reference",
                                        "Service information"])


if __name__ == "__main__":
    unittest.main()
