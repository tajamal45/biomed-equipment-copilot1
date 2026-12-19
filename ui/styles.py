"""Responsive CSS in one place: mobile single-column/big tap targets,
PC sidebar + wider layout. Presentation only — no workflow logic."""
import streamlit as st


def inject_css():
    st.markdown("""
        <style>
        /* ---------- base: readable, no sideways scrolling ---------- */
        html, body, [data-testid="stAppViewContainer"] { overflow-x: hidden; }
        * { box-sizing: border-box; }
        .block-container {
            max-width: 1100px;              /* comfortable width on PC */
            padding: 1rem 1.5rem 3rem 1.5rem;
            margin: 0 auto;
        }
        /* hide Streamlit clutter (keep the sidebar open/close button) */
        [data-testid="stToolbar"], [data-testid="stDecoration"],
        #MainMenu, footer { display: none !important; }
        [data-testid="stHeader"] { background: transparent; }

        h1 { font-size: 2rem; line-height: 1.2; overflow-wrap: break-word; }
        h2 { font-size: 1.45rem; line-height: 1.25; }
        h3 { font-size: 1.2rem; line-height: 1.3; }
        p, li, .stMarkdown { font-size: 1rem; line-height: 1.55; overflow-wrap: break-word; }

        /* plain one-line "what to do here" hint under each page title */
        .page-hint { font-size: 1.05rem; color: #33565a; margin: -0.4rem 0 1rem 0; }
        .step-label { font-size: 1.15rem; font-weight: 700; margin: 1.2rem 0 0.4rem 0; }

        /* ---------- big tap targets everywhere ---------- */
        .stButton > button, .stFormSubmitButton > button,
        .stDownloadButton > button {
            min-height: 56px;
            font-size: 1.05rem;
            font-weight: 600;
            border-radius: 14px;
            padding: 0.6rem 1rem;
            white-space: normal;            /* long labels wrap, never clip */
            overflow-wrap: break-word;
            width: 100%;
        }
        .stButton > button[kind="primary"],
        .stFormSubmitButton > button[kind="primary"] { font-size: 1.15rem; }
        button:focus-visible, input:focus-visible, textarea:focus-visible,
        [data-baseweb="select"]:focus-visible {
            outline: 3px solid #0E7C7B !important; outline-offset: 2px;
        }
        /* sidebar nav: left-aligned, easy to tap */
        [data-testid="stSidebar"] .stButton > button {
            justify-content: flex-start; text-align: left; min-height: 52px;
        }
        [data-testid="stSidebar"] .stButton > button > div {
            justify-content: flex-start; width: 100%;
        }
        .stButton, .stFormSubmitButton { width: 100%; }
        [data-testid="stSidebar"] { min-width: 240px; }

        /* inputs: 16px+ text stops iOS auto-zoom; tall enough to tap */
        input, textarea, select { font-size: 16px !important; }
        [data-baseweb="input"] input, [data-baseweb="textarea"] textarea {
            min-height: 52px; font-size: 16px !important;
        }
        [data-baseweb="select"] > div { min-height: 52px; font-size: 16px; }
        [data-testid="stWidgetLabel"] p, label p {
            font-size: 1rem !important; font-weight: 600;
        }
        [data-testid="stCheckbox"] label { min-height: 44px; align-items: center; }
        [data-testid="stCheckbox"] label p { font-size: 1rem !important; font-weight: 500; }
        /* Groq consent: BIG yellow box, impossible to miss (shared key class) */
        .st-key-groq_consent {
            background: #FFF3CD; border: 3px solid #E6A700; border-radius: 16px;
            padding: 14px 16px; margin: 0.75rem 0;
        }
        .st-key-groq_consent label { min-height: 64px !important; align-items: center; }
        .st-key-groq_consent label p {
            font-size: 1.25rem !important; font-weight: 800 !important;
            line-height: 1.35 !important; color: #4A3600 !important;
        }
        .st-key-groq_consent [data-baseweb="checkbox"] > div:first-child {
            transform: scale(1.6); margin-right: 10px; flex: 0 0 auto;
        }
        /* Streamlit 1.6x checkbox visual square (label's 2nd child) */
        .st-key-groq_consent label > div:nth-child(2) {
            width: 34px !important; height: 34px !important;
            min-width: 34px; margin-right: 12px; flex: 0 0 auto;
            border: 3px solid #8A6400 !important; border-radius: 8px;
            background: #FFFFFF;
        }
        [data-testid="stFileUploader"] button { min-height: 52px; font-size: 1rem; }

        /* expanders: tall, clear headers */
        [data-testid="stExpander"] summary {
            min-height: 52px; font-size: 1.05rem; font-weight: 600;
            overflow-wrap: break-word;
        }
        /* forms and bordered containers look like simple cards */
        [data-testid="stForm"], [data-testid="stVerticalBlockBorderWrapper"] {
            border-radius: 16px;
        }
        [data-testid="stAlert"] { border-radius: 14px; font-size: 1rem; }
        [data-testid="stDataFrame"] { max-width: 100%; overflow-x: auto; }

        /* home counts: row of 4 on PC, 2x2 grid on mobile */
        .count-grid {
            display: grid; grid-template-columns: repeat(4, 1fr);
            gap: 0.75rem; margin: 0.5rem 0 1.25rem 0;
        }
        .count-card {
            background: #EEF6F6; border: 1px solid #C9DEDE; border-radius: 16px;
            padding: 0.9rem 0.6rem; text-align: center;
        }
        .count-card .num { font-size: 1.9rem; font-weight: 800; color: #0B4F4E; line-height: 1.1; }
        .count-card .lbl { font-size: 0.98rem; font-weight: 600; color: #173A3A; }

        .login-title { text-align: center; }
        .login-sub { text-align: center; font-size: 1.05rem; color: #33565a; }

        /* ---------- mobile (phones, ~390px) ---------- */
        @media (max-width: 640px) {
            .block-container { padding: 0.5rem 0.75rem 2.5rem 0.75rem; max-width: 100%; }
            h1 { font-size: 1.55rem; }
            h2 { font-size: 1.3rem; }
            h3 { font-size: 1.12rem; }
            .page-hint { font-size: 1rem; }
            /* every column row becomes one full-width column */
            [data-testid="stHorizontalBlock"] { flex-direction: column !important; gap: 0.6rem; }
            [data-testid="stHorizontalBlock"] > div {
                width: 100% !important; flex: 1 1 100% !important; min-width: 0 !important;
            }
            .count-grid { grid-template-columns: repeat(2, 1fr); }
            .stButton > button, .stFormSubmitButton > button { min-height: 58px; }
        }
        </style>
        """, unsafe_allow_html=True)
