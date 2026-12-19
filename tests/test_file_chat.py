"""Tests for Chat with Files RAG.

Risks covered: searching files the user did not choose, invented answers,
missing citations, follow-ups losing context, deleted files still answering.
Run: python -m unittest discover -s tests -v
"""
import io
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from application import file_chat
from domain import rules
from infrastructure import file_extraction
from infrastructure import sqlite_repository as repo

GUIDE = b"""# Pump Guide
The infusion pump fault code E42 means the sensor cable is not detected.
Check the sensor cable connection before replacing the pump module.

# Cleaning
Clean the pump housing with a soft cloth. Do not spray liquid inside.
"""
OTHER = b"""# Ventilator Notes
Fault code E42 on this ventilator means the display module has failed.
Replace the display module and run the self test.
"""
CSV = b"part,code,location\nBattery,BAT-100,Store A\nSensor cable,SC-42,Store B\n"


def make_pdf(pages):
    import pymupdf
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    return doc.tobytes()


def make_docx(paragraphs):
    body = "".join(
        f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = ('<?xml version="1.0"?><w:document '
           'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body>{body}</w:body></w:document>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", xml)
    return buf.getvalue()


class FileChatTest(unittest.TestCase):
    def setUp(self):
        fd, self.db = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        repo.init_db(self.db)

    def tearDown(self):
        os.unlink(self.db)

    def upload(self, data=GUIDE, name="pump-guide.md"):
        return file_chat.upload_chat_file(data, name, db_path=self.db)

    def test_upload_txt_md_csv_docx_pdf_indexed(self):
        guide_id, dup, chunks = self.upload()
        self.assertFalse(dup)
        self.assertGreaterEqual(chunks, 2)
        _, dup2, _ = self.upload()
        self.assertTrue(dup2)  # duplicate hash detected
        csv_id, _, _ = self.upload(CSV, "parts.csv")
        docx_id, _, _ = self.upload(
            make_docx(["The battery lasts eight hours on a full charge."]),
            "notes.docx")
        pdf_id, _, _ = self.upload(
            make_pdf(["Page one about pump alarms.",
                      "Fault code E99 means the door is open."]),
            "manual.pdf")
        names = [f["name"] for f in file_chat.list_chat_files(self.db)]
        self.assertEqual(names, ["pump-guide.md", "parts.csv",
                                 "notes.docx", "manual.pdf"])
        ans = file_chat.chat_with_files(
            "Where is the sensor cable stored?", [csv_id], db_path=self.db)
        self.assertEqual(ans.status, "evidence_only")
        self.assertIn("SC-42", ans.sources[0].excerpt)
        ans = file_chat.chat_with_files(
            "How long does the battery last?", [docx_id], db_path=self.db)
        self.assertIn("eight hours", ans.sources[0].excerpt)
        self.assertTrue(guide_id and pdf_id)

    def test_pdf_citation_filename_and_page(self):
        pdf_id, _, _ = self.upload(
            make_pdf(["Page one about pump alarms.",
                      "Fault code E99 means the door is open."]),
            "manual.pdf")
        ans = file_chat.chat_with_files(
            "What does fault code E99 mean?", [pdf_id], db_path=self.db)
        self.assertEqual(ans.status, "evidence_only")
        self.assertEqual(ans.sources[0].citation, "[manual.pdf, p. 2]")

    def test_only_selected_files_are_searched(self):
        guide_id, _, _ = self.upload()
        other_id, _, _ = self.upload(OTHER, "ventilator.md")
        ans = file_chat.chat_with_files(
            "What does fault code E42 mean?", [guide_id], db_path=self.db)
        joined = " ".join(s.excerpt for s in ans.sources)
        self.assertIn("sensor cable", joined)
        self.assertNotIn("display module", joined)  # unchosen file must not leak
        ans = file_chat.chat_with_files(
            "What does fault code E42 mean?", [other_id], db_path=self.db)
        self.assertIn("display module", ans.sources[0].excerpt)
        ans = file_chat.chat_with_files(
            "fault code E42", [], db_path=self.db)
        self.assertEqual(ans.status, "no_files")

    def test_insufficient_evidence_not_found_no_ai(self):
        guide_id, _, _ = self.upload()
        called = []
        ans = file_chat.chat_with_files(
            "What is the helicopter landing pad weight limit?", [guide_id],
            groq_key="fake", consent_to_send=True,
            answerer=lambda *a: called.append(a) or "invented",
            db_path=self.db)
        self.assertEqual(ans.status, "not_found")
        self.assertIn("could not find that in your uploaded files", ans.note)
        self.assertEqual(ans.ai_text, "")
        self.assertEqual(called, [])  # Groq never called without evidence

    def test_groq_only_with_consent_and_cited_evidence(self):
        guide_id, _, _ = self.upload()
        seen = {}

        def fake_answerer(key, model, prompt, evidence, history):
            seen["model"] = model
            seen["evidence"] = evidence
            return "Sensor cable not detected [pump-guide.md, section: Pump Guide]."

        ans = file_chat.chat_with_files(
            "fault code E42", [guide_id], groq_key="fake",
            consent_to_send=False, answerer=fake_answerer, db_path=self.db)
        self.assertEqual(ans.status, "evidence_only")
        self.assertNotIn("evidence", seen)
        # Plain instruction, not the old confusing wording.
        self.assertIn("AI is OFF because the tick-box is off", ans.note)
        self.assertIn("big ✅ box above the chat", ans.note)
        self.assertNotIn("Nothing was sent to Groq (box not ticked)", ans.note)
        ans = file_chat.chat_with_files(
            "fault code E42", [guide_id], groq_key="fake",
            consent_to_send=True, answerer=fake_answerer, db_path=self.db)
        self.assertEqual(ans.status, "answered")
        self.assertEqual(seen["model"], "qwen/qwen3.8-27b")
        self.assertIn("pump-guide.md", seen["evidence"])

    def test_follow_up_uses_history_context(self):
        guide_id, _, _ = self.upload()
        history = [
            {"role": "user", "content": "What does fault code E42 mean?"},
            {"role": "assistant", "content": "Sensor cable not detected."},
        ]
        ans = file_chat.chat_with_files(
            "How do I check it?", [guide_id], history=history,
            db_path=self.db)
        self.assertEqual(ans.status, "evidence_only")
        self.assertIn("sensor cable", ans.sources[0].excerpt.lower())

    def test_summary_prompt_retrieves_broadly(self):
        guide_id, _, _ = self.upload()
        ans = file_chat.chat_with_files(
            "Summarize this file", [guide_id], db_path=self.db)
        self.assertEqual(ans.status, "evidence_only")
        joined = " ".join(s.excerpt for s in ans.sources)
        self.assertIn("Pump Guide", joined)
        self.assertIn("Cleaning", joined)  # more than one section

    def test_delete_file_removes_chunks(self):
        guide_id, _, _ = self.upload()
        file_chat.delete_chat_file(guide_id, db_path=self.db)
        self.assertEqual(file_chat.list_chat_files(self.db), [])
        self.assertEqual(repo.chunks_for_files([guide_id], db_path=self.db), [])
        ans = file_chat.chat_with_files(
            "fault code E42", [guide_id], db_path=self.db)
        self.assertEqual(ans.status, "no_files")

    def test_unsupported_and_scanned_files_plain_errors(self):
        with self.assertRaises(file_extraction.UnsupportedFile):
            self.upload(b"binary", "photo.png")
        blank_pdf = make_pdf(["", ""])
        with self.assertRaises(file_extraction.NoReadableText):
            self.upload(blank_pdf, "scan.pdf")
        with self.assertRaises(file_extraction.UnsupportedFile):
            file_extraction.validate_upload(
                "big.pdf", b"x" * (file_extraction.MAX_FILE_BYTES + 1))


class MissingServerKeyTest(unittest.TestCase):
    def test_missing_key_exact_text_plus_admin_message(self):
        # Reuse FileChatTest upload helper via a fresh instance setup.
        case = FileChatTest("test_summary_prompt_retrieves_broadly")
        case.setUp()
        try:
            guide_id, _, _ = case.upload()
            ans = file_chat.chat_with_files(
                "fault code E42", [guide_id], groq_key="",
                consent_to_send=True, db_path=case.db)
            self.assertEqual(ans.status, "evidence_only")
            self.assertIn("Groq key is not set. App admin: add "
                          "GROQ_API_KEY in Streamlit Secrets, then reboot.",
                          ans.note)
            self.assertTrue(ans.sources)
        finally:
            case.tearDown()


class GroqConsentUxTest(unittest.TestCase):
    """Status line + warning shown above the chat / Ask button."""

    def test_status_line_all_states(self):
        self.assertEqual(
            rules.ai_status_text(True, True, "qwen/qwen3.8-27b"),
            "Model: qwen/qwen3.8-27b · Groq key: Set ✅ · "
            "AI consent: ON ✅")
        self.assertEqual(
            rules.ai_status_text(False, False, "qwen/qwen3.8-27b"),
            "Model: qwen/qwen3.8-27b · Groq key: Not set ❌ · "
            "AI consent: OFF ❌")

    def test_warning_when_key_set_but_box_off(self):
        self.assertEqual(
            rules.ai_warning_text(True, False),
            "⚠️ AI is OFF because the tick-box is off. Tick it, then ask.")
        self.assertIsNone(rules.ai_warning_text(True, True))
        self.assertIn("add GROQ_API_KEY in Streamlit Secrets",
                      rules.ai_warning_text(False, True))
        self.assertIn("AI is OFF", rules.ai_warning_text(False, False))

    def test_ai_off_notes_instruct_user(self):
        self.assertIn("big ✅ box above the chat", rules.ai_off_note("files"))
        self.assertIn("exact text from your files", rules.ai_off_note("files"))
        self.assertIn("big ✅ box above the Ask button",
                      rules.ai_off_note("manual"))


if __name__ == "__main__":
    unittest.main()
