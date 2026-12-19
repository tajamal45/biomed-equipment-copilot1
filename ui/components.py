"""Shared UI components: navigation, page header, device picker, Groq panel.

Pages are workflow steps, in workflow order. Labels are plain words.
"""
import html
import os

import streamlit as st

from application import use_cases
from domain import rules
from domain.models import DeviceIdentity
from infrastructure import groq_adapter, server_config

PAGES = ["🏠 Start", "🩺 Devices", "📚 Manuals", "🔎 Ask Manual",
         "💬 Chat with Files", "🎫 Tickets", "🔩 Parts",
         "🗓️ Maintenance", "⚙️ Settings"]

SAFETY_SHORT = ("⚠️ This app only helps you find information in uploaded "
                "manufacturer manuals. Always check the cited manual page "
                "for the exact model before any work.")
SAFETY = (
    "⚠️ **Safety:** This app only helps you find information in uploaded manufacturer "
    "manuals. It is **not** a medical device, not clinical decision support, and not a "
    "repair authorization. Always follow the manufacturer manual for the exact model "
    "and your hospital procedures."
)


def secret(name, default=""):
    """Server secret, robust to case/alias/nested TOML (see
    infrastructure.server_config). Value is never displayed."""
    try:
        secrets = st.secrets
        list(secrets.keys())  # raises if no secrets are configured
    except Exception:
        secrets = {}
    return server_config.resolve_secret(name, secrets, os.environ, default)


def go(page):
    st.session_state["page"] = page
    st.rerun()


def page_header(title, hint):
    st.title(title)
    st.markdown(f'<p class="page-hint">{html.escape(hint)}</p>', unsafe_allow_html=True)
    if st.session_state.get("page") != "🏠 Start":
        if st.button("🏠 Back to Start", key=f"back_start_{title}",
                     use_container_width=True):
            go("🏠 Start")


def bottom_nav(page_name):
    st.divider()
    col1, col2 = st.columns(2)
    with col1:
        if st.button("🏠 Start", key=f"bottom_start_{page_name}",
                     use_container_width=True):
            go("🏠 Start")
    with col2:
        if st.button("🔎 Ask Manual", key=f"bottom_ask_{page_name}",
                     use_container_width=True):
            go("🔎 Ask Manual")


def device_picker(key_prefix, label="Choose the exact device (manufacturer + model)"):
    """Step 1 of the workflow. Returns DeviceIdentity or None (gate: no device,
    no search — the Ask page explains this instead of answering)."""
    devices = use_cases.known_devices()
    if not devices:
        st.info("No devices or manuals yet. Add a device, upload a manual, "
                "or load demo data in **⚙️ Settings**.")
        col1, col2 = st.columns(2)
        with col1:
            if st.button("🩺 Add a device", key=f"{key_prefix}_go_devices",
                         use_container_width=True):
                go("🩺 Devices")
        with col2:
            if st.button("🧪 Load demo data (Settings)", key=f"{key_prefix}_go_settings",
                         use_container_width=True):
                go("⚙️ Settings")
        return None
    labels = [d.label for d in devices]
    # Keep the device chosen on Start / earlier in the session, if still valid.
    current = st.session_state.get("device_label")
    index = labels.index(current) if current in labels else 0
    choice = st.selectbox(label, labels, index=index, key=f"{key_prefix}_device")
    st.session_state["device_label"] = choice
    picked = devices[labels.index(choice)]
    return DeviceIdentity(picked.manufacturer, picked.model)


def groq_key():
    """Server-side key only: Streamlit Secrets or env, set by the admin.

    Users never paste a key. The value is never displayed."""
    return secret("GROQ_API_KEY").strip()


def groq_model():
    """Fixed model. Admin may override via GROQ_MODEL secret/env only."""
    return groq_adapter.resolve_model(secret("GROQ_MODEL"))


def groq_test_button(key_prefix):
    """Admin test: tiny ping, no file/manual text, key never shown."""
    if st.button("🧪 Test Groq connection (sends a tiny test message, "
                 "no file text)", key=f"{key_prefix}_groq_test",
                 use_container_width=True):
        with st.spinner("Testing Groq…"):
            st.session_state["groq_test_result"] = groq_adapter.test_connection(
                groq_key(), groq_model())
    result = st.session_state.get("groq_test_result")
    if result:
        ok, message = result
        (st.success if ok else st.error)(message)


def groq_fix_box(key_prefix):
    """Prominent fix steps when the server key is missing."""
    st.error("❌ **Groq key: Not set — AI chatbot cannot answer yet.** "
             "The app admin must add the key in Streamlit Secrets "
             "(1 minute). Until then you only get exact text.")
    st.markdown("**Fix it now:**")
    for i, step in enumerate(rules.GROQ_FIX_STEPS, 1):
        st.markdown(f"{i}. {step}")
    st.code(rules.GROQ_FIX_TOML, language="toml")
    st.markdown("**Then click Save → Reboot app.** After reboot the "
                "status above must say **Groq key: Set ✅**.")
    with st.expander("✅ Common mistakes checklist — check these"):
        for item in rules.GROQ_FIX_CHECKLIST:
            st.markdown(f"- {item}")
        st.caption(rules.GROQ_FIX_LOCAL_NOTE)


def groq_status_panel():
    """Settings view: model + key status (never the key value)."""
    st.markdown(f"**🤖 AI model:** `{groq_model()}` (fixed)")
    if groq_key():
        st.success("✅ Groq key is set on the server. Tick the big ✅ box "
                   "above the chat / Ask button to get AI answers.")
        groq_test_button("settings")
    else:
        groq_fix_box("settings")
    st.caption("AI usage counts against the app admin's Groq account for "
               "everyone who uses this app. The login protects it — do "
               "not share the password widely.")


def groq_ai_controls(kind, key_prefix):
    """Big consent tick-box + status, directly above chat / Ask button.

    No BYOK: no key field, no model picker. Consent is one shared session
    choice ("groq_consent"), remembered across pages, NEVER pre-ticked:
    nothing is sent to Groq unless the user ticks it AND the server key
    is set. Returns the consent bool.
    """
    if "groq_consent" not in st.session_state and "chat_consent" in st.session_state:
        st.session_state["groq_consent"] = bool(st.session_state["chat_consent"])
    # Drop any old BYOK session values so they can never be used.
    for stale in ("groq_key", "groq_models", "groq_model"):
        st.session_state.pop(stale, None)
    what = "file" if kind == "files" else "manual"
    key_set = bool(groq_key())
    with st.container(border=True):
        st.markdown("### 🤖 Groq AI answer (optional)")
        st.write("**Want an AI-written answer?** Tick the big ✅ box "
                 "below, then ask. Without the tick you still get the "
                 "exact text — and nothing is sent to Groq.")
        consent = st.checkbox(
            f"✅ Allow Groq AI answer — send matching {what} text to Groq",
            key="groq_consent",
            help="Tick this = AI answer from the matching text, with "
                 "citations. Untick = only exact text, nothing sent.")
        st.caption("Tick this = AI answer. Untick = only exact text, "
                   "nothing sent.")
        st.markdown(f"**{rules.ai_status_text(key_set, consent, groq_model())}**")
        if not key_set:
            groq_fix_box(key_prefix)
        elif not consent:
            st.warning(rules.ai_warning_text(key_set, consent))
        else:
            st.success("✅ AI is ON. Ask below — Groq will answer only from "
                       "the matching text, with citations.")
        if key_set:
            groq_test_button(key_prefix)
    return consent
