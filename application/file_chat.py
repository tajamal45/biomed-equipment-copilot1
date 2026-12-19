"""Use-case: chat with uploaded files through prompts (file-chat RAG).

    upload files -> choose files -> prompt -> retrieve excerpts ONLY from
    the chosen files -> answer with citations (or plain "not found")

Same safety idea as Ask Manual: no evidence = no invented answer, Groq is
never called without evidence + consent, and a key is optional
(retrieval-only mode shows the exact excerpts).
"""
from domain import rules
from domain.models import ChatAnswer
from infrastructure import file_extraction, groq_adapter, retrieval_index
from infrastructure import sqlite_repository as repo


# 1) Upload + index -----------------------------------------------------------
def upload_chat_file(data, filename, db_path=None):
    """Returns (file_id, is_duplicate, chunk_count). Plain errors for
    unsupported type, too-big file, or no readable text."""
    ext = file_extraction.validate_upload(filename, data)
    sections = file_extraction.extract_sections(filename, data)
    file_id, duplicate = repo.add_uploaded_file(
        filename, ext, sections, file_hash_value=repo.file_hash(data),
        size_bytes=len(data), db_path=db_path)
    chunks = repo.chunks_for_files([file_id], db_path=db_path)
    return file_id, duplicate, len(chunks)


def list_chat_files(db_path=None):
    return repo.list_uploaded_files(db_path=db_path)


def delete_chat_file(file_id, db_path=None):
    repo.delete_uploaded_file(file_id, db_path=db_path)


def clear_chat_files(db_path=None):
    repo.clear_uploaded_files(db_path=db_path)


# 2) Chat through prompts ------------------------------------------------------
def _retrieval_query(prompt, history):
    """Follow-ups like 'what about the second one?' need earlier prompts
    added to the search words, or retrieval has nothing to match."""
    recent_user = [t.get("content", "") for t in (history or [])
                   if t.get("role") == "user"][-2:]
    return " ".join(recent_user + [prompt]).strip()


def chat_with_files(prompt, selected_file_ids, history=None, groq_key="",
                    groq_model="", consent_to_send=False, answerer=None,
                    db_path=None):
    """Returns domain ChatAnswer.

    Gates: no chosen files -> no_files; weak/no evidence -> not_found
    (Groq never called); evidence + no key/consent -> evidence_only;
    evidence + key + consent -> Groq answers from excerpts only.
    `answerer` is injectable for tests; defaults to the Groq adapter.
    """
    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("Type a prompt first, or tap an example.")
    chunks = repo.chunks_for_files(selected_file_ids, db_path=db_path)
    if not chunks:
        return ChatAnswer(status="no_files", question=prompt,
                          note=rules.NO_FILES_MESSAGE)
    if rules.is_summary_prompt(prompt):
        sources = retrieval_index.broad_evidence(chunks)
    else:
        sources = retrieval_index.find_evidence(
            _retrieval_query(prompt, history), chunks)
    if not rules.evidence_is_sufficient(sources):
        return ChatAnswer(status="not_found", question=prompt,
                          note=rules.FILE_NOT_FOUND_MESSAGE)
    if not groq_key or not consent_to_send:
        note = ("File-search mode (no Groq key): here are the exact excerpts "
                "from your files. Add your free key for an AI-written answer."
                if not groq_key else
                "Nothing was sent to Groq (box not ticked). "
                "Here are the exact excerpts from your files.")
        return ChatAnswer(status="evidence_only", question=prompt,
                          sources=sources, note=note)
    answer = answerer or groq_adapter.answer_from_files
    ai_text = answer(groq_key, groq_model, prompt,
                     retrieval_index.format_evidence(sources), history)
    return ChatAnswer(status="answered", question=prompt, sources=sources,
                      ai_text=ai_text)
