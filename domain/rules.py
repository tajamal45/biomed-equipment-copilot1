"""Domain rules — the safety gates, as plain functions.

Each rule exists because of one sentence in the problem statement:
- "apply information from the wrong model"  -> exact device required, exact match
- "may invent procedures"                   -> no evidence = no answer
- "capture source references"               -> citations are mandatory
- "due dates are set by authorized staff"   -> PM date must come from staff
- "documented spare-parts references"       -> a part needs manual + page
"""
from datetime import date

from domain.models import DeviceIdentity

NOT_FOUND_MESSAGE = (
    "Not found in this manual. The uploaded documentation for this exact model "
    "does not contain enough information to answer this question. Check you picked "
    "the correct model, or upload the correct manufacturer manual. "
    "Do not guess a procedure, fault code, part number, or inspection interval."
)

NO_DEVICE_MESSAGE = (
    "Choose the exact device (manufacturer + model) first. "
    "Without it, the app will not search — information from a different "
    "model could be unsafe."
)

TOPICS = ["Fault explanation", "Inspection requirement",
          "Accessory reference", "Service information"]


def require_exact_device(manufacturer, model):
    """Gate 1: no exact model selected = no search, no answer."""
    manufacturer = (manufacturer or "").strip()
    model = (model or "").strip()
    if not manufacturer or not model:
        raise ValueError(NO_DEVICE_MESSAGE)
    return DeviceIdentity(manufacturer, model)


def same_device(a_manufacturer, a_model, b_manufacturer, b_model):
    """Exact match (case-insensitive). X100 is never X1000; no fuzzy models."""
    return ((a_manufacturer or "").strip().lower() == (b_manufacturer or "").strip().lower()
            and (a_model or "").strip().lower() == (b_model or "").strip().lower())


def evidence_is_sufficient(sources):
    """Gate 2: at least one real source, or no answer. A source must name its
    document and where in it (manual page, or file page/section/line)."""
    return bool(sources) and all(
        s.manual_name and (s.page or getattr(s, "locator", "")) and s.excerpt.strip()
        for s in sources)


def require_citations(sources):
    """Gate 3: every answer/ticket must carry its source references."""
    if not evidence_is_sufficient(sources):
        raise ValueError("A source reference (manual name + page) is required.")
    return ", ".join(s.citation for s in sources)


def validate_documented_part(part_name, manual_name, page):
    """A spare part is only a *documented* reference: manual + page required."""
    if not (part_name or "").strip():
        raise ValueError("Part name is required.")
    if not (manual_name or "").strip() or not page:
        raise ValueError("A documented spare part needs its manual name and page number.")
    return int(page)


def validate_staff_set_pm(task, due_date):
    """PM due date must be set by authorized staff. The app never prescribes
    an interval, so a missing/invalid staff date is an error — never filled in."""
    if not (task or "").strip():
        raise ValueError("Maintenance task is required.")
    if due_date in (None, ""):
        raise ValueError("Authorized staff must set the due date. "
                         "This app does not suggest maintenance intervals.")
    return date.fromisoformat(str(due_date))  # raises ValueError if not a date


# --- Chat with uploaded files -------------------------------------------------
FILE_NOT_FOUND_MESSAGE = (
    "I could not find that in your uploaded files. Try different words, "
    "choose more files in Step 2, or upload the file that contains it. "
    "I will not guess an answer that is not in your files."
)
NO_FILES_MESSAGE = (
    "Upload a file first (Step 1), then ask about it here. "
    "I can only answer from files you upload and choose."
)
SUMMARY_HINTS = ("summarize", "summarise", "summary", "key points",
                 "main points", "overview", "what is this file about",
                 "what is this document about", "brief me")


def is_summary_prompt(prompt):
    """Summary prompts need broad retrieval, not one keyword match."""
    text = (prompt or "").lower()
    return any(h in text for h in SUMMARY_HINTS)


# --- Groq consent UX: plain status, never pre-ticked --------------------------
# No BYOK: the key is server-side (Streamlit Secrets / env, admin only) and
# the model is fixed. Users only tick consent before excerpts are sent.
ADMIN_KEY_MESSAGE = ("Groq key is not set. App admin: add GROQ_API_KEY in "
                     "Streamlit Secrets, then reboot.")

# Shown in-app when the key is missing, so the admin can fix it without
# guessing. Placeholder values only — a real key never goes in code/chat.
GROQ_FIX_TOML = (
    'ADMIN_PASSWORD = "your-new-strong-password"\n'
    'GROQ_API_KEY = "paste-your-new-groq-key-here"'
)
GROQ_FIX_STEPS = (
    "Streamlit Cloud → your app (biomed-equipment-copilot1) → "
    "⋮ / Settings → Secrets",
    "Paste the two lines below (replace the placeholder with a NEW "
    "Groq key from console.groq.com)",
    "Click Save, then Reboot the app",
    "Come back here — the status must say Groq key: Set ✅. "
    "Tick the big ✅ box, then ask",
)
GROQ_FIX_CHECKLIST = (
    "Name is exactly GROQ_API_KEY (capital letters)",
    'Quotes around the key: GROQ_API_KEY = "your-key-here"',
    "No spaces or line breaks inside the key",
    "Saved in the SAME app you are using (biomed-equipment-copilot1), "
    "not a different app",
    "You clicked Save AND Reboot after saving",
    "It is a NEW key from console.groq.com — not an old key that was "
    "ever pasted in chat",
    "Never put the key in GitHub or in chat",
)
GROQ_FIX_LOCAL_NOTE = (
    "Running on your own computer instead? Put the same two lines in "
    ".streamlit/secrets.toml, then restart the app."
)


def ai_status_text(key_set, consent, model=""):
    """One clear status line shown right above the chat / Ask button."""
    return (f"Model: {model or 'default'} · "
            f"Groq key: {'Set ✅' if key_set else 'Not set ❌'} · "
            f"AI consent: {'ON ✅' if consent else 'OFF ❌'}")


def ai_warning_text(key_set, consent):
    """Prominent warning when AI will not run, or None when it will."""
    if key_set and consent:
        return None
    if not key_set:
        return (f"⚠️ AI is OFF. {ADMIN_KEY_MESSAGE} "
                "Until then you get the exact text only and nothing is "
                "sent to Groq.")
    return "⚠️ AI is OFF because the tick-box is off. Tick it, then ask."


def ai_off_note(source="files", key_set=True):
    """Retrieval-only note that tells the user/admin exactly what to do."""
    where = "the Ask button" if source == "manual" else "the chat"
    exact = ("the exact text from the manual" if source == "manual"
             else "the exact text from your files")
    if not key_set:
        return (f"AI is OFF. {ADMIN_KEY_MESSAGE} "
                f"For now, here is {exact}:")
    return (f"AI is OFF because the tick-box is off. Tick the big ✅ box "
            f"above {where}, then ask again. For now, here is {exact}:")
