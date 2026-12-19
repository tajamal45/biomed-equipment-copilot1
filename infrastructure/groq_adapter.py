"""Groq adapter — server-side key, fixed model.

The app admin sets GROQ_API_KEY in Streamlit Secrets (or the GROQ_API_KEY
environment variable). Users never paste a key and never pick a model:
the model is fixed to DEFAULT_MODEL unless the admin overrides it with a
GROQ_MODEL secret/env var. The key is passed per call from server config;
it is never shown in the UI, stored in the database, logged, or committed.

Groq's only job: summarise evidence already retrieved (exact-model manual
or chosen uploaded files). It never searches and is never called without
evidence. There is no consent tick-box: the admin enabling the server key
means AI is ON automatically (a small status line + caption say matching
text is sent to Groq; do not upload confidential/patient files).
"""
import inspect
import re
import time

# A reasoning model with a small token budget can spend it all thinking and
# then stop mid-answer (or return nothing). So: reasoning OFF for Qwen
# (instruct mode), a generous completion budget, auto-continue if the
# answer still hits the length limit, one retry on empty/transient errors.
MAX_COMPLETION_TOKENS = 4096
CLIENT_TIMEOUT_SECONDS = 60.0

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
    if "Timeout" in name or "Connect" in name or "APIConnection" in name:
        return ("Groq took too long / connection failed. Try again in a "
                "moment.")
    if status == 429 or "RateLimit" in name:
        return ("Groq rate limit / quota reached for this key. Wait a "
                "little and try again, or check limits in the Groq console.")
    return (f"Groq request failed ({name}). The admin key or model "
            f"({resolve_model(model)}) may be invalid, or the Groq rate "
            "limit / quota was reached. Check the Groq console.")


def _finish_reason(completion):
    try:
        return completion.choices[0].finish_reason or ""
    except Exception:
        return ""


def _make_client(api_key, client_factory=None):
    if client_factory is None:
        from groq import Groq
        # Own retry logic below, so SDK retries off (no long hidden waits).
        return Groq(api_key=api_key, timeout=CLIENT_TIMEOUT_SECONDS,
                    max_retries=0)
    try:
        params = inspect.signature(client_factory).parameters
    except (TypeError, ValueError):
        params = {}
    if "timeout" in params or any(
            p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return client_factory(api_key, timeout=CLIENT_TIMEOUT_SECONDS)
    return client_factory(api_key)


def _param_variants(model, messages, max_tokens, temperature, top_p):
    """Request shapes, best first. If an SDK/model rejects a newer
    parameter name, fall back instead of failing the whole answer."""
    base = {"model": resolve_model(model), "messages": messages,
            "temperature": temperature}
    if top_p is not None:
        base["top_p"] = top_p
    full = dict(base, max_completion_tokens=max_tokens)
    if "qwen" in resolve_model(model).lower():
        # Instruct mode: no reasoning tokens eating the answer budget.
        full["reasoning_effort"] = "none"
    variants = [full]
    if "reasoning_effort" in full:
        variants.append({k: v for k, v in full.items()
                         if k != "reasoning_effort"})
    variants.append(dict(base, max_tokens=max_tokens))
    if "top_p" in base:
        variants.append({k: v for k, v in variants[-1].items()
                         if k != "top_p"})
    # De-duplicate, keep order.
    seen, out = set(), []
    for v in variants:
        rkey = repr(sorted((k, repr(val)) for k, val in v.items()))
        if rkey not in seen:
            seen.add(rkey)
            out.append(v)
    return out


def _is_param_error(exc):
    if isinstance(exc, TypeError):
        return True
    status = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None)
    text = str(exc).lower()
    markers = ("reasoning_effort", "max_completion_tokens", "max_tokens",
               "top_p", "unknown parameter", "unexpected keyword",
               "unsupported parameter", "unrecognized", "invalid parameter",
               "extra inputs are not permitted")
    return status == 400 and any(m in text for m in markers) or \
        any(m in text for m in markers[:5])


def _is_transient(exc):
    status = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None)
    name = type(exc).__name__
    return (status == 429 or (isinstance(status, int) and status >= 500)
            or "Timeout" in name or "Connect" in name
            or "APIConnection" in name)


def _request(api_key, model, messages, max_tokens, temperature, top_p,
             client_factory=None):
    """One logical request -> (clean_text, finish_reason).

    Falls back across parameter names, retries once on transient
    429/5xx/timeout. Raises RuntimeError with a plain message."""
    client = _make_client(api_key, client_factory)
    variants = _param_variants(model, messages, max_tokens, temperature,
                               top_p)
    transient_retried = False
    index = 0
    while True:
        try:
            completion = client.chat.completions.create(**variants[index])
            return _extract_text(completion), _finish_reason(completion)
        except Exception as exc:
            if _is_param_error(exc) and index < len(variants) - 1:
                index += 1
                continue
            if _is_transient(exc) and not transient_retried:
                transient_retried = True
                time.sleep(1.0)
                continue
            raise RuntimeError(plain_groq_error(exc, model)) from None


def _call(api_key, model, messages, max_tokens=MAX_COMPLETION_TOKENS,
          temperature=0.7, top_p=0.8, client_factory=None):
    text, finish = _request(api_key, model, messages, max_tokens,
                            temperature, top_p, client_factory)
    if not text:
        # Empty / think-only answer: retry once before giving up.
        text, finish = _request(api_key, model, messages, max_tokens,
                                temperature, top_p, client_factory)
    if not text:
        raise RuntimeError("Groq returned an empty answer. Try again, or "
                           "use the exact text below.")
    if finish == "length":
        # Answer stopped at the token limit: continue it once, append.
        continuation_messages = list(messages) + [
            {"role": "assistant", "content": text},
            {"role": "user", "content":
                "Continue exactly from where you stopped. Do not repeat "
                "anything. Keep the same citations and finish the answer."},
        ]
        try:
            more, _ = _request(api_key, model, continuation_messages,
                               max_tokens, temperature, top_p,
                               client_factory)
        except RuntimeError:
            more = ""  # keep the partial answer rather than losing it
        if more:
            joiner = "" if text.endswith(("-", "(")) else " "
            text = text + joiner + more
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
              max_tokens=16, temperature=0, top_p=None,
              client_factory=client_factory)
    except RuntimeError as exc:
        return False, f"❌ Groq test failed. {exc}"
    return True, (f"✅ Groq working — model {resolve_model(model)} "
                  "answered the test. AI is ON automatically — just ask.")


def summarise_evidence(api_key, model, device, question, evidence_text,
                       client_factory=None):
    """AI summary of retrieved evidence only. Returns text with citations."""
    return _call(api_key, model, [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content":
            f"Exact device: {device.manufacturer} {device.model}\n\n"
            f"Manual excerpts (only source you may use):\n{evidence_text}\n\n"
            f"Question: {question}"},
    ], client_factory=client_factory)


def answer_from_files(api_key, model, question, evidence_text, history=None,
                      client_factory=None):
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
    return _call(api_key, model, messages, client_factory=client_factory)
