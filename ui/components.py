"""Shared UI components: navigation, page header, device picker, Groq panel.

Pages are workflow steps, in workflow order. Labels are plain words.
"""
import html
import os

import streamlit as st

from application import use_cases
from domain.models import DeviceIdentity
from infrastructure import groq_adapter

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
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return os.environ.get(name, default)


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
    """User's own key (session only) first, optional server secret as fallback."""
    return st.session_state.get("groq_key", "").strip() or secret("GROQ_API_KEY")


def groq_panel(key_prefix):
    """BYOK Groq key + load-models picker. Key lives only in this session."""
    st.markdown("**🔑 Your free Groq key**")
    st.write("Get a free key at **console.groq.com → API Keys**, then paste it here. "
             "It stays only in this browser session — never saved or sent to GitHub.")
    if st.session_state.get("groq_key", "").strip():
        st.success("✅ Your Groq key is added for this session.")
    st.text_input("Groq API key", type="password", key="groq_key",
                  placeholder="Paste your free Groq key here")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("📋 Load models from my key", key=f"{key_prefix}_load",
                     use_container_width=True):
            key = st.session_state.get("groq_key", "").strip()
            if not key:
                st.error("Paste your Groq key first.")
            else:
                try:
                    models = groq_adapter.list_models(key)
                    if models:
                        st.session_state["groq_models"] = models
                        st.success(f"Found {len(models)} chat models for your key. "
                                   "Pick one below.")
                    else:
                        st.warning("No chat models found for this key. "
                                   "Type a model name manually below.")
                except Exception as exc:
                    st.session_state.pop("groq_models", None)
                    st.error("Could not load models. Check the key is correct and "
                             f"not expired. ({type(exc).__name__})")

    def _remove_key():
        st.session_state["groq_key"] = ""
        st.session_state.pop("groq_models", None)

    with col2:
        st.button("🗑️ Remove my key", key=f"{key_prefix}_remove",
                  use_container_width=True, on_click=_remove_key)

    models = st.session_state.get("groq_models", [])
    manual = st.checkbox("Type model name manually", key=f"{key_prefix}_manual")
    if manual or not models:
        st.session_state.setdefault("groq_model", groq_adapter.DEFAULT_MODEL)
        st.text_input("Groq model name", key="groq_model")
        if not models:
            st.caption(f"Default model: `{groq_adapter.DEFAULT_MODEL}`. Or paste your "
                       "key and tap **Load models from my key** to pick from a list.")
    else:
        if st.session_state.get("groq_model") not in models:
            st.session_state["groq_model"] = (
                groq_adapter.DEFAULT_MODEL
                if groq_adapter.DEFAULT_MODEL in models else models[0])
        st.selectbox("Pick a Groq model", models, key="groq_model")
