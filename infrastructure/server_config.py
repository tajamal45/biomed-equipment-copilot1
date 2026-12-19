"""Robust server-secret lookup (Streamlit Secrets / environment).

Pure and testable: callers pass the secrets mapping and environment in.
Accepts the exact name, case-insensitive variants, a few plain aliases,
and nested TOML sections, e.g. all of these find the Groq key:

    GROQ_API_KEY = "..."          groq_api_key = "..."
    GROQ_KEY = "..."              [groq]  api_key = "..."

Values are cleaned (outer whitespace / surrounding quotes removed; all
whitespace removed from API keys). Placeholder values count as not set.
The value itself is never displayed or logged by callers.
"""

# canonical name -> (top-level aliases, {section: [keys in section]})
_ALIASES = {
    "GROQ_API_KEY": (
        ["GROQ_KEY"],
        {"groq": ["api_key", "key", "groq_api_key", "groq_key"]},
    ),
    "GROQ_MODEL": (
        ["GROQ_MODEL_ID"],
        {"groq": ["model", "model_id", "groq_model"]},
    ),
    "ADMIN_PASSWORD": (
        ["ADMIN_PASS"],
        {"admin": ["password", "admin_password"]},
    ),
}

_PLACEHOLDERS = {
    "", "paste-your-new-groq-key-here", "your-new-groq-key",
    "your-groq-api-key", "your-api-key", "changeme", "change-me",
    "your-new-strong-password",
}


def clean_secret_value(name, value):
    """Clean one raw secret value; '' means not set / placeholder."""
    if value is None:
        return ""
    text = str(value).strip()
    # Remove one or more layers of surrounding quotes (common paste error).
    while len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    if (name or "").upper() in ("GROQ_API_KEY", "GROQ_KEY"):
        text = "".join(text.split())  # API keys never contain whitespace
    if text.lower() in _PLACEHOLDERS:
        return ""
    return text


def _items(mapping):
    """(key, value) pairs from a dict-like, or [] if unreadable."""
    if mapping is None:
        return []
    try:
        return [(str(k), mapping[k]) for k in mapping.keys()]
    except Exception:
        pass
    try:
        return [(str(k), v) for k, v in dict(mapping).items()]
    except Exception:
        return []


def _lookup(mapping, wanted_names):
    """First non-empty cleaned value whose key matches (case-insensitive)."""
    wanted = [w.lower() for w in wanted_names]
    entries = _items(mapping)
    # Exact-case matches first, then any case.
    for exact in (True, False):
        for key, value in entries:
            if exact and key not in wanted_names:
                continue
            if not exact and key.lower() not in wanted:
                continue
            if isinstance(value, (dict,)) or hasattr(value, "keys"):
                continue  # a nested section, not a value
            cleaned = clean_secret_value(wanted_names[0], value)
            if cleaned:
                return cleaned
    return ""


def resolve_secret(name, secrets=None, environ=None, default=""):
    """Find `name` in secrets (exact/alias/nested), then environment."""
    canonical = (name or "").strip().upper()
    aliases, sections = _ALIASES.get(canonical, ([], {}))
    top_names = [canonical] + aliases

    value = _lookup(secrets, top_names)
    if value:
        return value
    for section, keys in sections.items():
        for key, section_value in _items(secrets):
            if key.lower() == section:
                value = _lookup(section_value, keys)
                if value:
                    return value
    value = _lookup(environ, top_names)
    if value:
        return value
    return clean_secret_value(canonical, default)
