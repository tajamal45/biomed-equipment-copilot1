"""BioMed Equipment Copilot — thin Streamlit entry point.

Architecture is problem-first (see ARCHITECTURE.md):
  domain/         safety rules + entities from the problem statement
  application/    use-cases: identify -> ingest -> ask -> capture -> ticket
  infrastructure/ SQLite, PDF extraction, retrieval index, Groq adapter
  ui/             Start workflow, pages, components, responsive CSS
"""
import streamlit as st

# "auto": sidebar open on PC, collapsed on small (mobile) screens.
st.set_page_config(page_title="BioMed Equipment Copilot", page_icon="🩺",
                   layout="wide", initial_sidebar_state="auto")

from ui.shell import run  # noqa: E402

if __name__ == "__main__":
    run()
