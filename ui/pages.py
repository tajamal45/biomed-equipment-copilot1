"""Pages = the problem workflow, in order.

Start (which device? what do you need to find?) -> Devices -> Manuals ->
Ask Manual (find + verify source + capture) -> Tickets, with Parts and
Maintenance as supporting pages. Pages call application use-cases only;
they contain no retrieval, SQL, or safety logic of their own.
"""
import html
from datetime import date

import streamlit as st

from application import file_chat, use_cases
from application.demo import load_demo
from domain.rules import TOPICS
from infrastructure import file_extraction, pdf_extraction
from infrastructure import sqlite_repository as repo
from ui.components import (SAFETY, SAFETY_SHORT, bottom_nav, device_picker, go,
                           groq_key, groq_panel, page_header)

TOPIC_QUESTIONS = {
    "Fault explanation": "What does this fault code mean? ",
    "Inspection requirement": "What inspection is required? ",
    "Accessory reference": "Which accessories are documented for this model? ",
    "Service information": "What service information is documented? ",
}


# ---------------------------------------------------------------------- Start
def page_start():
    st.title("🩺 BioMed Equipment Copilot")
    st.markdown('<p class="page-hint">Find maintenance information in the '
                'manufacturer manual — for the exact model, with the page '
                'number to check yourself.</p>', unsafe_allow_html=True)
    st.warning(SAFETY_SHORT)
    with st.expander("ℹ️ Safety information (please read)"):
        st.markdown(SAFETY)

    # The workflow starts here, not with statistics.
    st.subheader("1️⃣ Which device?")
    device = device_picker("start")
    st.subheader("2️⃣ What do you need to find?")
    cols = st.columns(2)  # 2 columns on PC, stacked full-width on mobile (CSS)
    for i, topic in enumerate(TOPICS):
        with cols[i % 2]:
            if st.button(f"🔎 {topic}", key=f"start_topic_{i}",
                         use_container_width=True,
                         type="primary" if i == 0 else "secondary"):
                st.session_state["ask_question"] = TOPIC_QUESTIONS[topic]
                go("🔎 Ask Manual")
    if st.button("🔎 Ask the manual a question", key="start_ask",
                 type="primary", use_container_width=True):
        go("🔎 Ask Manual")
    if st.button("💬 Chat with your uploaded files", key="start_chat_files",
                 use_container_width=True):
        go("💬 Chat with Files")
    st.caption("Upload PDF, TXT, MD, CSV or DOCX files and ask questions "
               "about them in a chat, with source citations.")
    if device:
        st.caption(f"Searching will use **only** manuals for "
                   f"**{device.manufacturer} {device.model}**.")

    st.subheader("Other jobs")
    buttons = [
        ("🩺 Add / find a device", "🩺 Devices"),
        ("📚 Upload a manual (PDF)", "📚 Manuals"),
        ("🎫 Make / check a ticket", "🎫 Tickets"),
        ("🔩 Documented spare parts", "🔩 Parts"),
        ("🗓️ Maintenance dates", "🗓️ Maintenance"),
        ("⚙️ Settings / Help", "⚙️ Settings"),
    ]
    cols = st.columns(2)
    for i, (label, page) in enumerate(buttons):
        with cols[i % 2]:
            if st.button(label, use_container_width=True, key=f"start_{page}"):
                go(page)

    # Counts are secondary: one quiet line, not a KPI dashboard.
    c = repo.small_counts()
    st.caption(f"{c['devices']} device(s) · {c['manuals']} manual(s) · "
               f"{c.get('uploaded_files', 0)} chat file(s) · "
               f"{c['open_tickets']} open ticket(s) · "
               f"{c['overdue_pm']} overdue maintenance")
    if c["devices"] == 0 and c["manuals"] == 0:
        st.info("First time here? Go to **⚙️ Settings** and tap **Load demo data** "
                "to test the app in 1 minute.")


# -------------------------------------------------------------------- Devices
def page_devices():
    page_header("🩺 Devices",
                "Devices are listed only so manuals can be matched to the exact model.")
    with st.expander("➕ Add a device", expanded=True):
        with st.form("add_device"):
            manufacturer = st.text_input("Manufacturer *", placeholder="e.g. Philips")
            model = st.text_input("Exact model *", placeholder="e.g. IntelliVue MX450",
                                  help="Type the model exactly as printed on the device.")
            with st.expander("More details (optional)"):
                serial = st.text_input("Serial number")
                department = st.text_input("Department", placeholder="e.g. ICU")
                location = st.text_input("Location", placeholder="e.g. Bed 4")
            if st.form_submit_button("✅ Save device", type="primary",
                                     use_container_width=True):
                try:
                    device = use_cases.identify_device(
                        manufacturer, model, serial, department, location)
                    st.success(f"Saved {device.manufacturer} {device.model}.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
    search = st.text_input("🔍 Search devices", placeholder="Type model, serial, department…")
    rows = repo.list_devices(search)
    if not rows:
        st.info("No devices found. Add one above.")
    for r in rows:  # cards, not a wide table — readable on a phone
        with st.container(border=True):
            st.markdown(f"### {r['manufacturer']} — {r['model']}")
            st.markdown("  \n".join([
                f"**Serial:** {r['serial'] or '—'}",
                f"**Department:** {r['department'] or '—'}",
                f"**Location:** {r['location'] or '—'}"]))
    bottom_nav("devices")


# -------------------------------------------------------------------- Manuals
def page_manuals():
    page_header("📚 Manuals", "Upload the manufacturer PDF for one exact model.")
    st.write("The app reads the text page by page, so every answer can show "
             "the exact page to check.")
    with st.form("upload_manual"):
        manufacturer = st.text_input("Manufacturer *",
                                     placeholder="Must match the device exactly")
        model = st.text_input("Exact model *")
        uploaded = st.file_uploader("Manual PDF *", type=["pdf"])
        submitted = st.form_submit_button("⬆️ Upload and read manual",
                                          type="primary", use_container_width=True)
    if submitted:
        if not manufacturer.strip() or not model.strip() or uploaded is None:
            st.error("Fill manufacturer, exact model, and choose a PDF file.")
        else:
            try:
                _, duplicate, text_pages = use_cases.ingest_manual(
                    uploaded.getvalue(), uploaded.name, manufacturer, model)
                if duplicate:
                    st.warning("This exact file was already uploaded. "
                               "Nothing new was saved.")
                else:
                    st.success(f"Saved '{uploaded.name}' for {manufacturer} {model} "
                               f"({text_pages} pages with text). Now try Ask Manual.")
            except pdf_extraction.NoReadableText as exc:
                st.error(str(exc))
            except ValueError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Could not read this PDF. ({type(exc).__name__})")
    st.subheader("Uploaded manuals")
    rows = repo.list_manual_documents()
    if not rows:
        st.info("No manuals uploaded yet.")
    for r in rows:
        with st.container(border=True):
            st.markdown(f"### 📖 {r['name']}")
            st.markdown(f"**For:** {r['manufacturer']} — {r['model']}  \n"
                        f"**Pages:** {r['page_count']}")
    bottom_nav("manuals")


# ----------------------------------------------------------------- Ask Manual
def _render_answer(answer):
    """Step 3: verify the source, then capture it into a ticket."""
    st.markdown('<p class="step-label">Step 3 — Check the source, then capture it</p>',
                unsafe_allow_html=True)
    if answer.status in ("blocked_no_device", "no_manual", "not_found"):
        st.warning(answer.note)
        return
    if answer.ai_text:
        with st.container(border=True):
            st.subheader("✅ Answer (summary of the excerpts below)")
            st.markdown(answer.ai_text)
    elif answer.note:
        st.info(answer.note)
    st.subheader("📖 Source excerpts — check these yourself")
    for s in answer.sources:
        with st.expander(s.citation):
            st.write(s.excerpt)
    st.success(f"Captured sources: {answer.citations}")
    if st.button("🎫 Make a ticket from this (sources included)",
                 key="ask_make_ticket", type="primary", use_container_width=True):
        st.session_state["ticket_draft"] = use_cases.prepare_ticket_draft(answer)
        go("🎫 Tickets")


def page_ask_manual():
    page_header("🔎 Ask Manual",
                "Ask about one exact model. Answers come only from its manual.")
    st.warning(SAFETY_SHORT)

    st.markdown('<p class="step-label">Step 1 — Which exact device?</p>',
                unsafe_allow_html=True)
    device = device_picker("ask")
    if device is None:
        # Safety gate, shown plainly: no exact model = no answer.
        st.warning("Choose the exact device first. Without it the app will not "
                   "search, because information from a different model could "
                   "be unsafe.")
        bottom_nav("ask_empty")
        return
    st.success(f"Searching **only** manuals for **{device.manufacturer} "
               f"{device.model}** — no other model.")

    st.markdown('<p class="step-label">Step 2 — What do you need to find?</p>',
                unsafe_allow_html=True)
    cols = st.columns(2)
    for i, topic in enumerate(TOPICS):
        with cols[i % 2]:
            st.button(f"{topic}", key=f"ask_topic_{i}", use_container_width=True,
                      on_click=lambda t=topic: st.session_state.update(
                          ask_question=TOPIC_QUESTIONS[t]))
    question = st.text_area("Your question", key="ask_question",
                            placeholder="e.g. What does fault code E42 mean?",
                            height=110)
    key_set = bool(groq_key())
    with st.expander("✅ Groq key added — tap to change" if key_set else
                     "🔑 Add your free Groq key (optional)", expanded=not key_set):
        st.write("**No key? No problem.** The app still searches the manual and "
                 "shows the exact excerpts. Add a free Groq key only if you "
                 "want an AI-written summary of those excerpts.")
        groq_panel("ask")
    consent = st.checkbox("Send the matching manual excerpts to Groq for an AI "
                          "summary (optional — without this you still see the excerpts).")
    if st.button("🔍 Get answer", use_container_width=True, type="primary"):
        try:
            with st.spinner("Searching this model's manual…"):
                st.session_state["ask_answer"] = use_cases.ask_manual(
                    device, question, groq_key=groq_key(),
                    groq_model=st.session_state.get("groq_model", ""),
                    consent_to_send=consent)
        except ValueError as exc:
            st.error(str(exc))
        except Exception as exc:  # e.g. Groq key/model problem: excerpts still safe
            st.error(f"Groq did not answer ({type(exc).__name__}). Check your "
                     "key/model, or untick the Groq box and use the excerpts.")
            try:
                st.session_state["ask_answer"] = use_cases.ask_manual(
                    device, question)  # retrieval-only fallback
            except Exception:
                pass
    if st.session_state.get("ask_answer") is not None:
        st.divider()
        _render_answer(st.session_state["ask_answer"])
    bottom_nav("ask")



# ----------------------------------------------------------- Chat with Files
def _render_chat_answer(entry):
    if entry.get("ai_text"):
        st.markdown(entry["ai_text"])
    elif entry.get("note"):
        st.markdown(entry["note"])
    for source in entry.get("sources", []):
        with st.expander(f"📖 {source['citation']}"):
            st.text(source["text"])  # verbatim, not rendered as markdown


def _send_chat_prompt(prompt, selected_ids, consent):
    history = st.session_state.get("file_chat_history", [])
    history.append({"role": "user", "content": prompt})
    try:
        with st.spinner("Searching your chosen files…"):
            answer = file_chat.chat_with_files(
                prompt, selected_ids, history=history[:-1],
                groq_key=groq_key(),
                groq_model=st.session_state.get("groq_model", ""),
                consent_to_send=consent)
    except ValueError as exc:
        st.error(str(exc))
        history.pop()
        return
    except Exception as exc:  # Groq problem: fall back to exact excerpts
        st.error(f"Groq did not answer ({type(exc).__name__}). Check your "
                 "key/model, or untick the Groq box and use the excerpts.")
        try:
            answer = file_chat.chat_with_files(
                prompt, selected_ids, history=history[:-1])
        except Exception:
            history.pop()
            return
    history.append({
        "role": "assistant", "content": answer.ai_text or answer.note,
        "ai_text": answer.ai_text, "note": answer.note,
        "sources": [s.to_dict() for s in answer.sources],
    })
    st.session_state["file_chat_history"] = history


def page_chat_files():
    page_header("💬 Chat with Files",
                "Upload files, then ask questions about them in a chat.")
    st.warning("⚠️ Do not upload patient-identifiable or confidential files. "
               "Answers come only from your chosen files, with citations. "
               "This is document Q&A — not clinical advice and not a "
               "repair authorization.")

    st.markdown('<p class="step-label">Step 1 — Upload your files</p>',
                unsafe_allow_html=True)
    st.write("Supported: **PDF, TXT, MD, CSV, DOCX** · up to **25 MB** per file. "
             "You can upload many files at once.")
    uploaded = st.file_uploader(
        "Choose files", type=file_extraction.SUPPORTED_TYPES,
        accept_multiple_files=True, key="chat_file_uploader")
    if st.button("⬆️ Upload and read files", type="primary",
                 use_container_width=True, key="chat_upload_btn"):
        if not uploaded:
            st.error("Choose at least one file first.")
        for item in uploaded or []:
            try:
                _, duplicate, chunks = file_chat.upload_chat_file(
                    item.getvalue(), item.name)
                if duplicate:
                    st.warning(f"'{item.name}' was already uploaded. "
                               "Nothing new was saved.")
                else:
                    st.success(f"Saved '{item.name}' ({chunks} searchable parts).")
            except (file_extraction.UnsupportedFile,
                    file_extraction.NoReadableText, ValueError) as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Could not read '{item.name}'. ({type(exc).__name__})")
        st.rerun()

    files = file_chat.list_chat_files()
    st.markdown('<p class="step-label">Step 2 — Choose which files to chat with</p>',
                unsafe_allow_html=True)
    if not files:
        st.info("No files uploaded yet. Upload a file in Step 1, then ask "
                "about it in Step 3.")
        bottom_nav("chat_files_empty")
        return
    selected_ids = []
    for f in files:
        with st.container(border=True):
            picked = st.checkbox(
                f"Use 📄 {f['name']}", value=True, key=f"chat_use_{f['id']}")
            pages = f" · {f['page_count']} page(s)" if f["page_count"] else ""
            st.caption(f"{f['file_type'].upper()}{pages} · "
                       f"{f['chunk_count']} searchable part(s) · "
                       f"uploaded {str(f['created_at'])[:10]}")
            if st.button(f"🗑️ Delete {f['name']}", key=f"chat_del_{f['id']}",
                         use_container_width=True):
                file_chat.delete_chat_file(f["id"])
                st.rerun()
        if picked:
            selected_ids.append(f["id"])
    if st.button("🗑️ Delete all uploaded files", key="chat_clear_files",
                 use_container_width=True):
        file_chat.clear_chat_files()
        st.session_state["file_chat_history"] = []
        st.rerun()
    if not selected_ids:
        st.warning("Tick at least one file in Step 2, or the chat has "
                   "nothing to search.")

    st.markdown('<p class="step-label">Step 3 — Ask in the chat</p>',
                unsafe_allow_html=True)
    key_set = bool(groq_key())
    with st.expander("✅ Groq key added — tap to change" if key_set else
                     "🔑 Add your free Groq key (optional)",
                     expanded=not key_set):
        st.write("**No key? No problem.** The chat still searches your files "
                 "and shows the exact excerpts. Add a free Groq key only if "
                 "you want an AI-written answer from those excerpts.")
        groq_panel("chat")
    consent = st.checkbox(
        "Send the matching file excerpts to Groq for an AI answer "
        "(optional — without this you still see the excerpts).",
        key="chat_consent")

    examples = ["Summarize this file", "What are the key points?",
                "Find fault codes mentioned"]
    cols = st.columns(3)
    pending = None
    for i, example in enumerate(examples):
        with cols[i % 3]:
            if st.button(example, key=f"chat_example_{i}",
                         use_container_width=True):
                pending = example

    history = st.session_state.setdefault("file_chat_history", [])
    for entry in history:
        with st.chat_message(entry["role"]):
            if entry["role"] == "user":
                st.markdown(entry["content"])
            else:
                _render_chat_answer(entry)
    if history and st.button("🧹 Clear chat", key="chat_clear_chat",
                             use_container_width=True):
        st.session_state["file_chat_history"] = []
        st.rerun()

    prompt = st.chat_input("Ask about your files… e.g. What does E42 mean?")
    prompt = pending or prompt
    if prompt:
        if not selected_ids:
            st.error("Tick at least one file in Step 2 first.")
        else:
            _send_chat_prompt(prompt, selected_ids, consent)
            st.rerun()
    bottom_nav("chat_files")


# -------------------------------------------------------------------- Tickets
def page_tickets():
    page_header("🎫 Tickets",
                "Prepare a ticket — sources from Ask Manual are already attached.")
    draft = st.session_state.get("ticket_draft")
    if draft:
        st.info(f"Draft ready: **{draft['manufacturer']} {draft['model']}** — "
                f"“{draft['title']}”  \nSources: {draft['source_refs'] or '—'}  \n"
                "Check it below, then save.")
    with st.expander("➕ New ticket", expanded=True):
        with st.form("add_ticket"):
            title = st.text_input("Ticket title *",
                                  value=draft["title"] if draft else "")
            description = st.text_area("What is the problem? (you write / check this)",
                                       value=draft["description"] if draft else "",
                                       height=140)
            manufacturer = st.text_input("Manufacturer",
                                         value=draft["manufacturer"] if draft else "")
            model = st.text_input("Model", value=draft["model"] if draft else "")
            with st.expander("More details (optional)"):
                serial = st.text_input("Serial number")
                refs = st.text_input("Manual source references",
                                     value=draft["source_refs"] if draft else "")
            if st.form_submit_button("✅ Save ticket", type="primary",
                                     use_container_width=True):
                try:
                    use_cases.save_ticket(title, manufacturer, model, serial,
                                          description, refs)
                    st.session_state.pop("ticket_draft", None)
                    st.session_state.pop("ask_answer", None)
                    st.success("Ticket saved.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    st.subheader("Your tickets")
    status_filter = st.selectbox("Show tickets", ["All"] + repo.TICKET_STATUSES)
    rows = repo.list_tickets("" if status_filter == "All" else status_filter)
    if not rows:
        st.info("No tickets found.")
    status_icon = {"Open": "🔴", "In Progress": "🟠", "Waiting for Parts": "🟡",
                   "Done": "✅", "Closed": "⚪"}
    for r in rows:
        with st.expander(f"{status_icon.get(r['status'], '🎫')} #{r['id']} "
                         f"{r['title']} — {r['status']}"):
            st.markdown(f"**Device:** {r['manufacturer']} {r['model']}  \n"
                        f"**Serial:** {r['serial'] or '—'}")
            if r["description"]:
                st.write(r["description"])
            if r["source_refs"]:
                st.caption(f"Sources: {r['source_refs']}")
            new_status = st.selectbox("Change status", repo.TICKET_STATUSES,
                                      index=repo.TICKET_STATUSES.index(r["status"]),
                                      key=f"ticket_status_{r['id']}")
            if st.button("✅ Save status", key=f"ticket_save_{r['id']}",
                         use_container_width=True):
                repo.update_ticket_status(r["id"], new_status)
                st.success("Status saved.")
                st.rerun()
    bottom_nav("tickets")


# ---------------------------------------------------------------------- Parts
def page_parts():
    page_header("🔩 Parts", "Spare parts documented in the manual, with the page.")
    st.write("Only documented references are shown. This app never invents "
             "part numbers or substitutes.")
    manuals = repo.list_manual_documents()
    with st.expander("➕ Add a documented spare part", expanded=False):
        with st.form("add_part"):
            part_name = st.text_input("Part name *")
            manufacturer = st.text_input("Manufacturer *")
            model = st.text_input("Exact model *")
            if manuals:
                manual_name = st.selectbox("Manual it is documented in *",
                                           [m["name"] for m in manuals])
            else:
                manual_name = st.text_input("Manual it is documented in *")
            page = st.number_input("Manual page number *", min_value=1, step=1)
            with st.expander("More details (optional)"):
                part_number = st.text_input("Part number (exactly as printed)")
                notes = st.text_area("Notes")
            if st.form_submit_button("✅ Save spare part", type="primary",
                                     use_container_width=True):
                try:
                    use_cases.record_documented_part(
                        part_name, part_number, manufacturer, model,
                        manual_name=manual_name, page=int(page), notes=notes)
                    st.success("Spare part reference saved.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
    st.subheader("Find a part")
    device = device_picker("parts", label="Choose the exact device")
    search = st.text_input("🔍 Search part name or number")
    if device:
        rows = use_cases.review_parts(device, search)
        if not rows:
            st.info(f"No documented spare parts for {device.manufacturer} "
                    f"{device.model} yet.")
        for r in rows:
            with st.container(border=True):
                st.markdown(f"### 🔩 {r['part_name']}")
                lines = [f"**Part number:** {r['part_number'] or '—'}",
                         f"**Documented in:** {r['manual_name']}, p. {r['page']}"]
                if r["notes"]:
                    lines.append(f"**Notes:** {r['notes']}")
                st.markdown("  \n".join(lines))
    bottom_nav("parts")


# ---------------------------------------------------------------- Maintenance
def page_maintenance():
    page_header("🗓️ Maintenance", "Plans with due dates set by authorized staff.")
    st.write("Due dates are set by authorized staff only. This app never "
             "decides or suggests maintenance intervals.")
    with st.expander("➕ Add maintenance plan", expanded=True):
        with st.form("add_pm"):
            task = st.text_input("Task *", placeholder="e.g. Annual safety inspection")
            due = st.date_input("Due date (set by authorized staff) *",
                                value=date.today())
            with st.expander("More details (optional)"):
                manufacturer = st.text_input("Manufacturer")
                model = st.text_input("Model")
                serial = st.text_input("Serial number")
                responsible = st.text_input("Responsible person / team")
            if st.form_submit_button("✅ Save maintenance plan", type="primary",
                                     use_container_width=True):
                try:
                    use_cases.record_pm(task, due.isoformat(), manufacturer, model,
                                        serial, responsible)
                    st.success("Maintenance plan saved.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
    st.subheader("Maintenance plans")
    rows = repo.list_pm_plans()
    if not rows:
        st.info("No maintenance plans yet.")
    for r in rows:
        if r["done"]:
            label, icon = "Done", "✅"
        elif r["overdue"]:
            label, icon = "OVERDUE", "🔴"
        elif r["due_soon"]:
            label, icon = "Due within 30 days", "🟠"
        else:
            label, icon = "Upcoming", "🟢"
        with st.container(border=True):
            st.markdown(f"### {icon} {html.escape(r['task'])}")
            st.markdown("  \n".join([
                f"**Status:** {label}",
                f"**Due date:** {r['due_date']}",
                f"**Device:** {r['manufacturer']} {r['model']}".strip(),
                f"**Serial:** {r['serial'] or '—'}",
                f"**Responsible:** {r['responsible'] or '—'}"]))
            if not r["done"] and st.button("✔ Mark done", key=f"pm_done_{r['id']}",
                                           use_container_width=True):
                repo.mark_pm_done(r["id"])
                st.success("Marked done.")
                st.rerun()
    bottom_nav("maintenance")


# ------------------------------------------------------------------- Settings
def page_settings():
    page_header("⚙️ Settings", "Your Groq key, demo data, and help.")
    with st.expander("🔑 Free Groq AI key (your own key)",
                     expanded=not bool(groq_key())):
        groq_panel("settings")
    st.subheader("🧪 Test with demo data")
    st.write("Fictional Acme VitaMonitor demo devices and manuals, including a "
             "look-alike model. Use it to test citations. Never use demo text "
             "for real equipment.")
    if st.button("▶️ Load demo data", use_container_width=True, type="primary"):
        st.success(load_demo())
    st.subheader("❓ Help — how to use this app")
    st.markdown(
        "1. **🏠 Start** — pick the exact device, then what you need to find.\n"
        "2. **📚 Manuals** — upload the manufacturer PDF for that exact model "
        "(first time only).\n"
        "3. **🔎 Ask Manual** — ask your question, check the cited page "
        "yourself, then tap **Make a ticket** — the sources go with it.\n"
        "💬 **Chat with Files** — upload PDF/TXT/MD/CSV/DOCX files, choose "
        "which ones, then ask questions in the chat. Answers cite the file "
        "and page/section.\n"
        "4. Add your free Groq key (from [console.groq.com](https://console.groq.com)) "
        "only if you want an AI-written summary. It works without a key.\n\n"
        "**Login:** username is `admin`. The password is set by the person who "
        "deployed the app (`ADMIN_PASSWORD` in Streamlit secrets).\n\n"
        "**Phone or computer:** same link works on both. On a phone use the big "
        "buttons on Start; the menu is at the top-left (☰)."
    )
    with st.expander("ℹ️ Safety information"):
        st.markdown(SAFETY)
    bottom_nav("settings")


PAGE_FUNCS = {
    "🏠 Start": page_start,
    "🩺 Devices": page_devices,
    "📚 Manuals": page_manuals,
    "🔎 Ask Manual": page_ask_manual,
    "💬 Chat with Files": page_chat_files,
    "🎫 Tickets": page_tickets,
    "🔩 Parts": page_parts,
    "🗓️ Maintenance": page_maintenance,
    "⚙️ Settings": page_settings,
}
