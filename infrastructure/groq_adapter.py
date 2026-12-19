"""Groq adapter (free tier, BYOK).

Groq's only job here: summarise evidence already retrieved from the exact
model's manual. It never searches, never sees other models, and is never
called without evidence + user consent (enforced in application.ask_manual).
The user's key is passed per call; never stored, logged, or written anywhere.
"""

DEFAULT_MODEL = "llama-3.3-70b-versatile"
NON_CHAT_HINTS = ("whisper", "tts", "speech", "audio", "embedding", "guard",
                  "moderation", "vision-only", "playai")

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
- Keep the answer short, plain, and structured."""


def filter_chat_models(model_ids):
    return sorted({str(m) for m in (model_ids or [])
                   if not any(h in str(m).lower() for h in NON_CHAT_HINTS)})


def list_models(api_key):
    """Chat models available to this key. Raises on a bad key."""
    from groq import Groq
    response = Groq(api_key=api_key).models.list()
    ids = [getattr(m, "id", None) or (m.get("id") if isinstance(m, dict) else None)
           for m in getattr(response, "data", [])]
    return filter_chat_models([i for i in ids if i])


def summarise_evidence(api_key, model, device, question, evidence_text):
    """AI summary of retrieved evidence only. Returns text with citations."""
    from groq import Groq
    completion = Groq(api_key=api_key).chat.completions.create(
        model=model or DEFAULT_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content":
                f"Exact device: {device.manufacturer} {device.model}\n\n"
                f"Manual excerpts (only source you may use):\n{evidence_text}\n\n"
                f"Question: {question}"},
        ],
        temperature=0.1,
    )
    return completion.choices[0].message.content
