"""Groq adapter — server-side key, fixed model.

The app admin sets GROQ_API_KEY in Streamlit Secrets (or the GROQ_API_KEY
environment variable). Users never paste a key and never pick a model:
the model is fixed to DEFAULT_MODEL unless the admin overrides it with a
GROQ_MODEL secret/env var. The key is passed per call from server config;
it is never shown in the UI, stored in the database, logged, or committed.

Groq's only job: summarise evidence already retrieved (exact-model manual
or chosen uploaded files). It never searches and is never called without
evidence + explicit user consent (enforced in the application layer).
"""
import re

DEFAULT_MODEL = "qwen/qwen3.8-27b"

SYSTEM_PROMPT = """You are BioMed Equipment Copilot, a documentation-retrieval assistant
for trained hospital biomedical engineering personnel.

Rules you must follow:
- Summarise ONLY the manual excerpts provided, which are for one exact
  manufacturer and model.
- Cite every factual statement with its citation exactly as given, e.g. [Manual name, p. 12].
- Never invent procedures, fault codes, part numbers, accessory references, or
  inspection/PM intervals. Never use information from a different model.
- If the excerpts do not answer the question, say clearly they are insufficient.
- This is not a repair authorization. End with a short reminder to follow the
  manufacturer manual and hospital procedures, verified by a qualified person.
- Keep the answer short, plain, and structured. Do not show your reasoning."""

FILE_CHAT_SYSTEM_PROMPT = """You are BioMed Equipment Copilot, helping trained hospital
biomedical engineering personnel understand files they uploaded.

Rules you must follow:
- Answer ONLY from the file excerpts provided. They are your only source.
- Cite every factual statement with its citation exactly as given,
  e.g. [report.pdf, p. 3] or [notes.txt, section: Safety].
- If the excerpts do not answer the prompt, say clearly that you could not
  find it in the uploaded files. Never invent facts, procedures, fault
  codes, part numbers, or intervals.
- Use the conversation only to understand follow-up prompts; facts must
  still come from the excerpts.
- This is document question-answering, not clinical advice and not a repair
  authorization. Keep the answer short, plain, and structured.
- Do not show your reasoning."""


def resolve_model(model=""):
    """Admin override (GROQ_MODEL secret/env, passed in by the UI layer)
    or the fixed default model. Users cannot choose a model."""
    return (model or "").strip() or DEFAULT_MODEL


def _extract_text(completion):
    """Clean answer text from a Groq completion.

    Qwen reasoning models may return a separate `reasoning` field and/or
    <think>...</think> blocks in content — strip both so users only see
    the final answer. Never include the API key in any error/text.
    """
    try:
        message = completion.choices[0].message
    except Exception:
        return ""
    content = getattr(message, "content", "") or ""
    content = re.sub(r"<think>.*?</think>", "", content, flags=re.S | re.I)
    content = re.sub(r"^\s*</think>", "", content, flags=re.I)
    return content.strip()


def plain_groq_error(exc, model=""):
    """Plain error summary. Never includes the key or request headers."""
    status = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None)
    name = type(exc).__name__
    if status in (401, 403) or "Authentication" in name or "Permission" in name:
        return ("Groq rejected the key (invalid or revoked). App admin: "
                "make a NEW key at console.groq.com, update GROQ_API_KEY "
                "in Streamlit Secrets, save, and reboot.")
    if status == 404 or "NotFound" in name:
        return (f"Groq model {resolve_model(model)} was not found / not "
                "available for this key. Check the model name in the "
                "Groq console.")
    if status == 429 or "RateLimit" in name:
        return ("Groq rate limit / quota reached for this key. Wait a "
                "little and try again, or check limits in the Groq console.")
    return (f"Groq request failed ({name}). The admin key or model "
            f"({resolve_model(model)}) may be invalid, or the Groq rate "
            "limit / quota was reached. Check the Groq console.")


def _call(api_key, model, messages, max_tokens=1024, temperature=0.7,
          client_factory=None):
    if client_factory is None:
        from groq import Groq
        client_factory = lambda key: Groq(api_key=key)  # noqa: E731
    try:
        completion = client_factory(api_key).chat.completions.create(
            model=resolve_model(model), messages=messages,
            temperature=temperature, max_tokens=max_tokens)
    except Exception as exc:
        raise RuntimeError(plain_groq_error(exc, model)) from None
    text = _extract_text(completion)
    if not text:
        raise RuntimeError("Groq returned an empty answer. Try again, or "
                           "use the exact text below.")
    return text


def test_connection(api_key, model="", client_factory=None):
    """Tiny admin-initiated ping (no file/manual text) to verify the
    server key + fixed model. Returns (ok, plain_message)."""
    if not (api_key or "").strip():
        return False, ("Groq key is not set. App admin: add GROQ_API_KEY "
                       "in Streamlit Secrets, save, then reboot.")
    try:
        _call(api_key, model,
              [{"role": "user", "content": "Reply with the word OK."}],
              max_tokens=16, temperature=0, client_factory=client_factory)
    except RuntimeError as exc:
        return False, f"❌ Groq test failed. {exc}"
    return True, (f"✅ Groq working — model {resolve_model(model)} "
                  "answered the test. Tick the big ✅ box and ask.")


def summarise_evidence(api_key, model, device, question, evidence_text):
    """AI summary of retrieved evidence only. Returns text with citations."""
    return _call(api_key, model, [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content":
            f"Exact device: {device.manufacturer} {device.model}\n\n"
            f"Manual excerpts (only source you may use):\n{evidence_text}\n\n"
            f"Question: {question}"},
    ])


def answer_from_files(api_key, model, question, evidence_text, history=None):
    """AI answer from retrieved file excerpts only (+ chat context)."""
    messages = [{"role": "system", "content": FILE_CHAT_SYSTEM_PROMPT}]
    for turn in (history or [])[-6:]:  # recent context for follow-ups
        role = turn.get("role")
        content = (turn.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:1500]})
    messages.append({"role": "user", "content":
        f"File excerpts (only source you may use):\n{evidence_text}\n\n"
        f"Prompt: {question}"})
    return _call(api_key, model, messages)
