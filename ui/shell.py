"""App shell: login + sidebar navigation. No workflow logic."""
import streamlit as st

from infrastructure import sqlite_repository as repo
from ui.components import PAGES, SAFETY_SHORT, go, secret
from ui.pages import PAGE_FUNCS
from ui.styles import inject_css


def _login():
    _, center, _ = st.columns([1, 2, 1])  # centered PC, full-width mobile (CSS)
    with center:
        st.markdown('<h1 class="login-title">🩺 BioMed Equipment Copilot</h1>',
                    unsafe_allow_html=True)
        st.markdown('<p class="login-sub">Find manual information for the exact '
                    'model, with the page number.</p>', unsafe_allow_html=True)
        st.warning(SAFETY_SHORT)
        st.info("**Username is:** `admin`\n\n"
                "Password: the one set when this app was deployed. "
                "If no password was set, the first-time password is `admin123` — "
                "the admin must set a real `ADMIN_PASSWORD` in Streamlit secrets.")
        with st.form("login"):
            username = st.text_input("Username", value="admin")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("🔓 Sign in", type="primary",
                                              use_container_width=True)
        if submitted:
            if username.strip() == "admin" and \
                    password == secret("ADMIN_PASSWORD", "admin123"):
                st.session_state["logged_in"] = True
                st.rerun()
            else:
                st.error("Wrong username or password. Username is `admin`.")


def run():
    inject_css()
    repo.init_db()
    if not st.session_state.get("logged_in"):
        _login()
        return
    if not secret("ADMIN_PASSWORD"):
        st.sidebar.warning("⚠️ Using default password `admin123`. "
                           "Set `ADMIN_PASSWORD` in Streamlit secrets.")
    st.session_state.setdefault("page", "🏠 Start")
    if st.session_state["page"] not in PAGE_FUNCS:
        st.session_state["page"] = "🏠 Start"
    st.sidebar.title("🩺 BioMed Copilot")
    st.sidebar.caption("Pick a page:")
    for page in PAGES:
        if st.sidebar.button(page, use_container_width=True, key=f"nav_{page}",
                             type="primary" if st.session_state["page"] == page
                             else "secondary"):
            go(page)
    st.sidebar.divider()
    if st.sidebar.button("🚪 Sign out", use_container_width=True):
        st.session_state.clear()
        st.rerun()
    PAGE_FUNCS[st.session_state["page"]]()
