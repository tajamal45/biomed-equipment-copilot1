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


def groq_setup_steps():
    """Full Secrets setup steps — Settings only, compact expander."""
    with st.expander("🔧 Admin setup: add GROQ_API_KEY in Streamlit Secrets"):
        for i, step in enumerate(rules.GROQ_FIX_STEPS, 1):
            st.markdown(f"{i}. {step}")
        st.code(rules.GROQ_FIX_TOML, language="toml")
        st.markdown("**Then click Save → Reboot app.** After reboot the "
                    "status must say **🤖 AI: ON**.")
        st.markdown("**Common mistakes — check these:**")
        for item in rules.GROQ_FIX_CHECKLIST:
            st.markdown(f"- {item}")
        st.caption(rules.GROQ_FIX_LOCAL_NOTE)


def groq_status_panel():
    """Settings view: model + key status (never the key value)."""
    st.markdown(f"**🤖 AI model:** `{groq_model()}` (fixed)")
    if groq_key():
        st.success("✅ AI is ON automatically — just ask. No tick-box.")
        groq_test_button("settings")
    else:
        st.warning("🤖 AI: OFF — admin add GROQ_API_KEY in Streamlit "
                   "Secrets, then reboot. Until then the app shows exact "
                   "text only.")
        groq_setup_steps()
    st.caption("AI usage counts against the app admin's Groq account for "
               "everyone who uses this app. The login protects it — do "
               "not share the password widely.")


def groq_ai_status(kind):
    """Small one-line AI status above the chat / Ask button.

    No tick-box, no big box: AI is automatically ON when the admin server
    key is set. Returns True when AI will run."""
    # Drop any old tick-box / BYOK session values so they can never gate AI.
    for stale in ("groq_consent", "chat_consent", "groq_key",
                  "groq_models", "groq_model"):
        st.session_state.pop(stale, None)
    what = "file" if kind == "files" else "manual"
    key_set = bool(groq_key())
    st.markdown(f"**{rules.ai_status_text(key_set, groq_model())}**")
    st.caption(f"Matching {what} text is sent to Groq for AI answers. "
               "Do not upload confidential or patient files."
               + ("" if key_set else
                  " Setup steps: ⚙️ Settings. Until then you get exact "
                  "text only."))
    return key_set
