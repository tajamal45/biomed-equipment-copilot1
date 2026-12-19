"""Use-cases — one function per step of the problem workflow.

    identify_device -> ingest_manual -> ask_manual -> capture_source
                    -> prepare_ticket   (+ review_parts, record_pm supporting)

The UI calls only these; domain rules and infrastructure stay behind them.
Safety gates live here and in domain.rules, so no screen can bypass them.
"""
from domain import rules
from domain.models import Answer
from infrastructure import groq_adapter, pdf_extraction, retrieval_index
from infrastructure import sqlite_repository as repo


# 1) Identify the exact device ----------------------------------------------
def identify_device(manufacturer, model, serial="", department="", location="",
                    db_path=None):
    device = rules.require_exact_device(manufacturer, model)
    repo.add_device(device.manufacturer, device.model, serial, department,
                    location, db_path=db_path)
    return device


def known_devices(db_path=None):
    """Exact identities the user can pick from (devices + uploaded manuals)."""
    return [rules.require_exact_device(m, mo)
            for m, mo in repo.list_device_identities(db_path)]


# 2) Ingest a manual for one exact device ------------------------------------
def ingest_manual(pdf_bytes, filename, manufacturer, model, db_path=None):
    """Returns (manual_id, is_duplicate, pages_with_text)."""
    device = rules.require_exact_device(manufacturer, model)
    pages = pdf_extraction.extract_pages(pdf_bytes)  # may raise NoReadableText
    manual_id, duplicate = repo.add_manual_document(
        filename, device.manufacturer, device.model, pages,
        file_hash_value=repo.file_hash(pdf_bytes), db_path=db_path)
    return manual_id, duplicate, sum(1 for _, t in pages if t.strip())


# 3) Ask the manual (the core; every safety gate) ----------------------------
def ask_manual(device, question, groq_key="", groq_model="",
               consent_to_send=False, summariser=None, db_path=None):
    """device: DeviceIdentity or None. Returns domain Answer.

    Gates, in order: no exact device -> blocked; no manual for it -> no_manual;
    weak/no evidence -> not_found (never guess); evidence + no key/consent ->
    evidence_only; evidence + key + consent -> Groq summarises evidence only.
    `summariser` is injectable for tests; defaults to the Groq adapter.
    """
    if device is None:
        return Answer(status="blocked_no_device", question=question or "",
                      note=rules.NO_DEVICE_MESSAGE)
    device = rules.require_exact_device(device.manufacturer, device.model)
    question = (question or "").strip()
    if not question:
        raise ValueError("Type a question first, or tap an example.")
    chunks = repo.chunks_for_exact_device(device.manufacturer, device.model,
                                          db_path=db_path)
    if not chunks:
        return Answer(status="no_manual", device=device, question=question,
                      note=f"No manual uploaded for {device.manufacturer} "
                           f"{device.model} yet. Upload it in 📚 Manuals first.")
    sources = retrieval_index.find_evidence(question, chunks)
    if not rules.evidence_is_sufficient(sources):
        return Answer(status="not_found", device=device, question=question,
                      note=rules.NOT_FOUND_MESSAGE)
    if not groq_key or not consent_to_send:
        note = ("Manual-search mode (no Groq key): here are the exact manual "
                "excerpts. Add your free key for an AI-written summary."
                if not groq_key else
                "Nothing was sent to Groq (box not ticked). "
                "Here are the exact manual excerpts.")
        return Answer(status="evidence_only", device=device, question=question,
                      sources=sources, note=note)
    summarise = summariser or groq_adapter.summarise_evidence
    ai_text = summarise(groq_key, groq_model, device, question,
                        retrieval_index.format_evidence(sources))
    return Answer(status="answered", device=device, question=question,
                  sources=sources, ai_text=ai_text)


# 4) Capture the source + prepare the ticket in the same flow ----------------
def capture_source(answer):
    """The captured references that must travel with the ticket."""
    return rules.require_citations(answer.sources)


def prepare_ticket_draft(answer):
    """Draft from an Ask result — technician reviews/edits before saving.
    This is what removes the 'separate ticket documentation' step."""
    if answer is None or answer.device is None:
        raise ValueError("Ask the manual first, then make a ticket from the answer.")
    body = answer.ai_text or retrieval_index.format_evidence(answer.sources) \
        or answer.note
    return {
        "title": f"{answer.device.manufacturer} {answer.device.model}: "
                 f"{answer.question[:80]}",
        "manufacturer": answer.device.manufacturer,
        "model": answer.device.model,
        "description": body[:1500],
        "source_refs": answer.citations,   # captured sources, may be "" if not found
    }


def save_ticket(title, manufacturer="", model="", serial="", description="",
                source_refs="", db_path=None):
    if not (title or "").strip():
        raise ValueError("Ticket title is required.")
    return repo.add_ticket(title, manufacturer, model, serial, description,
                           source_refs, db_path=db_path)


# Supporting: documented parts + staff-set PM --------------------------------
def record_documented_part(part_name, part_number, manufacturer, model,
                           manual_name, page, notes="", db_path=None):
    device = rules.require_exact_device(manufacturer, model)
    page = rules.validate_documented_part(part_name, manual_name, page)
    return repo.add_documented_part(part_name, part_number, device.manufacturer,
                                    device.model, manual_name, page, notes,
                                    db_path=db_path)


def review_parts(device, search="", db_path=None):
    """Documented references for the exact device only."""
    if device is None:
        return []
    return repo.search_documented_parts(device.manufacturer, device.model,
                                        search, db_path=db_path)


def record_pm(task, due_date, manufacturer="", model="", serial="",
              responsible="", db_path=None):
    due = rules.validate_staff_set_pm(task, due_date)
    return repo.add_pm_plan(task, due.isoformat(), manufacturer, model, serial,
                            responsible, db_path=db_path)
