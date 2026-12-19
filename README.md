# BioMed Equipment Copilot (new)

A simple Streamlit web app for **trained hospital biomedical engineering personnel**.
It helps you find maintenance information in manufacturer manuals, see the exact
source page, prepare maintenance tickets, check documented spare-parts references,
and record preventive-maintenance plans with due dates set by authorized staff.

> ⚠️ **Safety:** This is an information-retrieval and workflow-support prototype.
> It is **not** a medical device, not clinical decision support, not a repair
> authorization system, and not a replacement for manufacturer service training
> or hospital procedures. Answers use **only** manuals uploaded for the exact
> manufacturer + model selected. If the documentation is not enough, the app
> says so instead of guessing. It never invents fault codes, procedures, part
> numbers, or maintenance intervals.

## Designed from the problem (read this)

This app is built around one job: **find it in the right manual, check the
page, capture the source, make the ticket** — without a chatbot guessing or
using the wrong model's information. The full design, in plain words and
diagrams, is in **[ARCHITECTURE.md](ARCHITECTURE.md)**.

## What is inside (big buttons, plain names)

- **🏠 Start** — "Which device? What do you need to find?" (fault, inspection,
  accessory, or service information)
- **🩺 Devices** — device identity (exact manufacturer + model) so manuals
  match the right model
- **📚 Manuals** — upload a manufacturer PDF for one exact model (text read page by page)
- **🔎 Ask Manual** — 3 steps: pick the exact device, ask, then check the
  cited source page. If it is not in that manual, the app says so — it never guesses
- **💬 Chat with Files** — upload your own files (**PDF, TXT, MD, CSV, DOCX**,
  up to 25 MB each), choose which files, then chat with them through prompts
  ("Summarize this file", "What does E42 mean?", follow-ups work). Answers
  cite `[filename, p. N]` or `[filename, section/line]` and show the exact
  excerpts. If it is not in your chosen files, it says so — it never guesses.
  Do not upload patient-identifiable or confidential files
- **🎫 Tickets** — draft one from an Ask Manual answer, sources already
  attached (you review before saving)
- **🔩 Parts** — documented spare parts only, each tied to a manual + page
- **🗓️ Maintenance** — PM plans with due dates set by staff; overdue items are highlighted
- **⚙️ Settings / Help** — AI model/status, demo data, help

## Mobile + PC

The app works on **both phone and computer** with the same link:

- **On a phone:** big full-width buttons, one column, easy to tap.
  Start from **🏠 Start → 🔎 Ask Manual**. The menu is at the top-left (☰) if you need it.
- **On a computer:** sidebar menu on the left, wider layout, buttons in two columns.
- Ask Manual is always 3 steps: **1** choose the exact device,
  **2** say what you need to find (tick the big ✅ box for an AI answer),
  **3** check the cited source page, then capture it into a ticket.

## Login (read this first)

- **Username: `admin`**
- **Password:** the `ADMIN_PASSWORD` set in Streamlit secrets when deploying.
- If no password was set, the first-time password is `admin123`. Set a real
  `ADMIN_PASSWORD` before sharing the app.

## Groq AI (admin key, fixed model — no BYOK)

Users do **not** paste a key and do **not** pick a model. The app uses:

- **Model (fixed): `qwen/qwen3.8-27b`** (admin may override with a
  `GROQ_MODEL` secret — users cannot change it)
- **Key (server-side):** the app admin puts a **new** Groq key in Streamlit
  Secrets as `GROQ_API_KEY` (see Deploy below). It is never shown in the
  app, never saved in the database, and must never be put in GitHub or chat.
  Rotate it in the Groq console if it is ever exposed.

To get an AI answer, just tick the big **✅ Allow Groq AI answer** box above
the chat / Ask button, then ask. The status line shows
`Model: qwen/qwen3.8-27b · Groq key: Set ✅ · AI consent: ON ✅`.

> ⚠️ **Usage counts against the admin's Groq account** for everyone who
> uses the app, and `qwen/qwen3.8-27b` may have free-tier limits or cost —
> check your Groq console. The login protects the app; do not share the
> password widely.

If the status says **Groq key: Not set ❌**, the app shows a red fix box
with the exact steps. In short: Streamlit Cloud → your app
(`biomed-equipment-copilot1`) → **⋮ / Settings → Secrets** → paste the two
lines from Deploy below → **Save → Reboot app**. The status must then say
**Groq key: Set ✅**; tap **🧪 Test Groq connection** to verify (tiny test
message, no file text). Common mistakes: wrong name (must be exactly
`GROQ_API_KEY`), missing quotes, spaces inside the key, saved in a
different app, or no reboot after saving. Until the key is set, Ask Manual
and Chat with Files still work in exact-text (retrieval-only) mode.

## Test it in 1 minute (demo data)

Sign in → **⚙️ Settings / Help** → **Load demo data** → **🔎 Ask Manual** →
pick **Acme — VitaMonitor X100** → ask: *What does fault code E42 mean?*
You should get the demo answer citing page 12. (Acme/VitaMonitor are fictional.)

## Chat with your files (3 steps)

1. **💬 Chat with Files → Step 1:** upload PDF, TXT, MD, CSV or DOCX files
   (many at once, 25 MB each) and tap **Upload and read files**.
2. **Step 2:** tick which files to chat with (all are ticked by default).
   Only ticked files are searched. Delete a file with 🗑️.
3. **Step 3:** for an AI answer, tick the big
   **✅ Allow Groq AI answer** box just above the chat box (check the status
   line says key Set ✅ and consent ON ✅), then type a prompt in the chat
   box, or tap an example
   ("Summarize this file", "What are the key points?",
   "Find fault codes mentioned"). Follow-up prompts work. Every answer
   shows its source excerpts with citations like `[manual.pdf, p. 2]`.
   For very long files, a summary is made from selected excerpts spread
   through the file, not every word.

## Run on your own computer

```bash
pip install -r requirements.txt
streamlit run app.py
```

Then open the link Streamlit shows. Username `admin`, password `admin123`
(unless you set `ADMIN_PASSWORD`).

## Put it on GitHub (new repo)

1. On [github.com](https://github.com), create a **new empty public** repository
   named **`biomed-equipment-copilot1`**
   (do **not** tick "Add a README" — it must be empty).
2. In this folder, run:

```bash
git init
git add .
git commit -m "BioMed Equipment Copilot (new)"
git branch -M main
git remote add origin https://github.com/<your-username>/biomed-equipment-copilot1.git
git push -u origin main
```

Never commit API keys, `secrets.toml`, the database (`data.db`), or uploaded
manuals — `.gitignore` already blocks them.

## Deploy free on Streamlit Community Cloud

1. Go to [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
2. **New app** → repository `biomed-equipment-copilot1`, branch `main`,
   main file **`app.py`**.
3. Open **Advanced settings → Secrets** and paste this (use a **new**
   password and a **new** Groq key from
   [console.groq.com](https://console.groq.com) → API Keys):

```toml
ADMIN_PASSWORD = "your-new-strong-password"
GROQ_API_KEY = "paste-your-new-groq-key-here"
```

The model is fixed to `qwen/qwen3.8-27b`. Optional admin override only:
`GROQ_MODEL = "qwen/qwen3.8-27b"`. Never commit a real key to GitHub.
AI usage counts against the admin's Groq account — check free-tier
limits/cost in the Groq console.

4. Tap **Deploy**. When it opens, sign in with username **`admin`** and your new password.

Note: Streamlit Community Cloud storage is temporary — the database and uploaded
manuals can reset when the app restarts/redeploys. This is a prototype/pilot setup,
not a hospital production system.

## Tests

```bash
python -m unittest discover -s tests -v
```

Covers the safety gates: no device = blocked, wrong-model isolation
(X100 vs X1000), insufficient evidence = no invented answer (Groq not
called), citation page numbers, ticket drafts carrying captured sources,
staff-set PM dates, documented parts, fixed Groq model/server-key
(no BYOK), and Chat with
Files (upload/index PDF-TXT-MD-CSV-DOCX, only chosen files searched,
filename+page citations, follow-ups, summary prompts, delete removes chunks).

## Project structure

```
app.py                  Thin Streamlit entry point
ARCHITECTURE.md         Problem-first design (start here)
domain/                 Safety rules + entities from the problem statement
application/            Use-cases: identify -> ingest -> ask -> capture -> ticket,
                        plus file_chat (upload -> choose -> chat with prompts)
infrastructure/         SQLite, PDF/file extraction, retrieval index, Groq adapter
ui/                     Start workflow, pages, components, responsive CSS
tests/                  Automated tests
```
