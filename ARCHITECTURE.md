# Architecture — designed from the problem statement

This app was architected from Noah's problem statement **only**, not from any
previous app. Every module below exists because a sentence in the problem
needs it. If a feature cannot be traced to the problem, it is not here
(see *Non-goals* and *What was deliberately NOT copied*).

> **Problem, in short:** Biomedical technicians maintain many device types and
> often need to search long, model-specific manuals to locate fault
> explanations, inspection requirements, accessory references and service
> information. Manual searching and separate ticket documentation can be
> time-consuming. A generic chatbot is unsafe because it may invent
> procedures or apply information from the wrong model.
>
> **Product:** a Streamlit information-retrieval and workflow-support
> prototype for trained biomedical engineering personnel. It helps staff
> locate maintenance information in manufacturer manuals, capture source
> references, prepare maintenance tickets, review documented spare-parts
> references, and record preventive-maintenance plans whose due dates are
> set by authorized staff. It is **not** a medical device, clinical
> decision-support system, repair authorization system, or replacement for
> manufacturer service training and hospital procedures.

## Problem → design response

| Problem sentence | Design response | Where |
|---|---|---|
| "maintain **many device types**" | Device identity (exact manufacturer + model) is step 1 of every workflow; the Start page asks "Which device?" before anything else | `domain/models.DeviceIdentity`, `ui/pages.page_start` |
| "search **long, model-specific manuals**" | Manuals are ingested once, split into page chunks with page numbers preserved, and searched by a keyword (BM25-style) index instead of reading cover to cover | `application.ingest_manual`, `infrastructure/pdf_extraction`, `infrastructure/retrieval_index` |
| "locate **fault explanations, inspection requirements, accessory references and service information**" | These four topics are the Start/Ask topic buttons (`domain.rules.TOPICS`) — the UI vocabulary comes from the problem, not from a feature list | `domain/rules.py`, `ui/pages.py` |
| "**Manual searching** … can be time-consuming" | One Ask flow: pick exact device → ask → cited excerpts in seconds; example/topic buttons remove blank-page typing | `application.ask_manual`, `ui/pages.page_ask_manual` |
| "**separate ticket documentation** can be time-consuming" | Capturing the source and preparing the ticket are the *same* flow: "Make a ticket from this" carries question, answer/excerpts and citations into a draft the technician reviews and saves | `application.capture_source`, `application.prepare_ticket_draft` |
| "a generic chatbot … may **invent procedures**" | Evidence-first: retrieval runs before any AI. No/weak evidence → plain "Not found in this manual", Groq is never called. Groq only *summarises* retrieved excerpts, citations mandatory | `domain/rules.evidence_is_sufficient`, `application.ask_manual` gates |
| "… or apply information from the **wrong model**" | Exact-model scoping at every layer: UI picker → use-case gate → SQL `WHERE lower(manufacturer)=… AND lower(model)=…`. No fuzzy/cross-model search exists anywhere. X100 ≠ X1000 (tested) | `domain/rules.require_exact_device`, `infrastructure/sqlite_repository.chunks_for_exact_device` |
| "helps staff **capture source references**" | Every excerpt is a `SourceReference` (manual + page + verbatim text); citations travel into the ticket's `source_refs` | `domain/models.SourceReference` |
| "review **documented spare-parts references**" | Parts are references only: a part cannot be saved without its manual name + page; search is exact-model; no generated numbers/substitutes | `domain/rules.validate_documented_part`, `application.review_parts` |
| "PM plans whose **due dates are set by authorized staff**" | The app records staff-set dates and flags overdue/due-soon. It never suggests or prescribes an interval; a missing staff date is an error, never auto-filled | `domain/rules.validate_staff_set_pm`, `application.record_pm` |
| "for **trained** personnel … **not** a repair authorization" | Safety scope is on the login, Start and Ask screens; answers end with "check the cited page / follow hospital procedures"; simple single `admin` login (prototype gate, not an identity system) | `ui/components.SAFETY*`, `ui/shell` |

## Core workflow (the architecture is this workflow)

```text
1. Identify exact device ──► 2. Find it in that model's manual
   (manufacturer + model)       (fault / inspection / accessory / service)
                                        │
4. Capture source + prepare ticket ◄── 3. Verify the source
   (same flow, no re-typing)            (page citation + verbatim excerpt)
```

Supporting modules (not the centre): documented **Parts**, staff-set
**Maintenance** plans, **Settings** (AI model/status, demo data, help).

**Added at Noah's request — 💬 Chat with Files:** a separate document-Q&A
flow over files the user uploads and chooses (PDF/TXT/MD/CSV/DOCX). It does
not replace Ask Manual's exact-model safety scope; it reuses the same
evidence-first gates (chosen-files-only retrieval, citations, no evidence =
no AI call; AI automatic with server key). See *Chat-with-Files data flow* below.

## Diagram

```mermaid
flowchart TD
    subgraph UI["ui/ — Streamlit, mobile + PC"]
        START["Start<br/>Which device? What to find?"]
        ASK["Ask Manual<br/>3 steps"]
        PAGES["Devices · Manuals · Tickets<br/>Parts · Maintenance · Settings"]
    end
    subgraph APP["application/ — use-cases"]
        UC["identify_device · ingest_manual · ask_manual<br/>capture_source · prepare_ticket<br/>review_parts · record_pm"]
    end
    subgraph DOM["domain/ — safety rules"]
        RULES["exact device required · evidence sufficient?<br/>citations mandatory · staff-set PM · documented part"]
    end
    subgraph INF["infrastructure/"]
        REPO["SQLite repository"]
        PDF["PDF extraction<br/>(page numbers kept)"]
        IDX["Retrieval index<br/>(BM25-style, exact-model chunks only)"]
        GROQ["Groq adapter<br/>(summarises evidence only,<br/>fixed qwen/qwen3.8-27b, server key)"]
    end
    START --> UC
    ASK --> UC
    PAGES --> UC
    UC --> RULES
    UC --> REPO
    UC --> PDF
    UC --> IDX
    UC -->|"only with evidence + server key (AI automatic)"| GROQ
```

Dependency rule: `ui → application → domain`, and `application → infrastructure`.
Domain imports nothing from the other layers, so the safety rules can be
tested without Streamlit, a database, or Groq.

## Layers and module map

```text
app.py                              Thin entry: page config + ui.shell.run()
domain/
  models.py                         DeviceIdentity, SourceReference, Answer
  rules.py                          Safety gates + the four problem topics
application/
  use_cases.py                      One function per workflow step (see below)
  file_chat.py                      Upload -> choose files -> chat via prompts
  demo.py                           Fictional demo data (incl. look-alike model)
infrastructure/
  sqlite_repository.py              SQLite tables mirroring the workflow
  pdf_extraction.py                 PDF -> [(page, text)], scanned-PDF rejection
  file_extraction.py                PDF/TXT/MD/CSV/DOCX -> cited sections
  retrieval_index.py                BM25-style evidence search over page chunks
  groq_adapter.py                   Groq: fixed qwen/qwen3.8-27b, server key,
                                    summarise evidence only
ui/
  shell.py                          Login (admin) + sidebar navigation
  pages.py                          Start, Devices, Manuals, Ask Manual,
                                    Chat with Files, Tickets, Parts,
                                    Maintenance, Settings
  components.py                     Page header, device picker, small AI status line
  styles.py                         Responsive CSS (mobile single-column,
                                    big tap targets; PC sidebar + wide layout)
tests/test_problem_workflow.py      Domain/workflow tests (12)
tests/test_file_chat.py             Chat-with-Files tests (9)
```

Use-cases (`application/use_cases.py`): `identify_device`, `known_devices`,
`ingest_manual`, `ask_manual`, `capture_source`, `prepare_ticket_draft`,
`save_ticket`, `record_documented_part`, `review_parts`, `record_pm`.
Pages call only use-cases (plus read-only repository lists for display);
they contain no SQL, retrieval, or safety logic.

## Data model

| Entity | Table | Key fields | Why it exists |
|---|---|---|---|
| Device identity | `devices` | manufacturer, model, serial, department, location | Scopes manuals/search to the exact model. Identity only — not asset management |
| Manual document | `manual_documents` | name, manufacturer, model, file_hash (unique), page_count | One manufacturer manual for one exact model; hash blocks duplicate uploads |
| Page chunk | `page_chunks` | manual_id, page, text | Searchable text with the page number preserved for citations |
| Evidence / source reference | *(in-memory `SourceReference`)* | manual_name, page, excerpt, score | What the user verifies; captured into the ticket as citations |
| Answer | *(in-memory `Answer`)* | status, device, question, sources, ai_text | One Ask result; `status` is the safety-gate outcome (below) |
| Ticket | `tickets` | title, manufacturer, model, serial, description, source_refs, status | Prepared from captured sources in the same flow |
| Documented part | `documented_parts` | part_name, part_number, manufacturer, model, manual_name, page, notes | A reference that must point at manual + page |
| PM plan | `pm_plans` | task, due_date (staff-set), device fields, responsible, done | Records staff decisions; never computes intervals |
| Uploaded chat file | `uploaded_files` | name, file_type, file_hash (unique), size_bytes, page_count, created_at | A file the user chose to chat with; hash blocks duplicates |
| Uploaded file chunk | `uploaded_file_chunks` | file_id, locator, page, chunk_index, text | Searchable text; locator/page preserved for `[filename, p. N]` / section / line citations |

## Ask-Manual data flow (step by step)

1. **Step 1 — Which exact device?** User picks a `DeviceIdentity`
   (from devices + uploaded manuals). No device → the page shows the gate
   message and offers no search. *(Gate: no model = no answer.)*
2. **Step 2 — What do you need to find?** Topic button (fault / inspection /
   accessory / service) or free-text question. Optional: paste own free
   AI answers automatically when the admin server key is set (fixed
   model qwen/qwen3.8-27b — users never paste a key, no tick-box; a
   small status line + caption say matching text is sent to Groq).
3. `ask_manual` loads page chunks **only** for that exact manufacturer+model
   (SQL filter), then `retrieval_index.find_evidence` scores them.
   - No manual for the model → `no_manual`: "upload it first".
   - Weak/no evidence → `not_found`: "Not found in this manual…" —
     Groq is **not** called, nothing is invented.
   - Evidence, no server key → `evidence_only`: verbatim excerpts
     with citations (retrieval-only mode).
   - Evidence + server key → `answered`: Groq summarises *only* those
     excerpts; the excerpts and citations are shown under the answer.
4. **Step 3 — Check the source, then capture it.** User opens the citation
   expanders, verifies the page, then taps **Make a ticket from this**:
   `prepare_ticket_draft` carries title, device, answer/excerpts and
   `source_refs` into the Tickets form for review before saving.

## Chat-with-Files data flow (💬, added feature)

1. **Step 1 — Upload.** Multi-file upload (PDF/TXT/MD/CSV/DOCX, 25 MB each).
   `file_extraction` validates type/size, extracts text with locators
   (PDF page numbers; headings/sections or line ranges for text; CSV rows;
   DOCX paragraphs/sections via stdlib zip+XML), chunks it into
   `uploaded_file_chunks`. Duplicate hash, unsupported type, and
   scanned/no-text files are rejected with plain messages.
2. **Step 2 — Choose files.** All uploaded files ticked by default; retrieval
   SQL only ever loads chunks for ticked file ids
   (`chunks_for_files`). Unchosen files cannot leak into an answer (tested).
   Files can be deleted (chunks removed) or cleared.
3. **Step 3 — Chat through prompts.** Chat history lives in the session;
   recent user prompts are added to the retrieval query so follow-ups
   ("How do I check it?") still find evidence, and recent turns are passed
   to Groq as context. Summary prompts use broad retrieval (excerpts spread
   across the chosen files; plain limit: not every word of a very long file).
   Same gates as Ask Manual: no chosen files → plain message; weak/no
   evidence → "I could not find that in your uploaded files", Groq not
   called; evidence + no server key → verbatim excerpts; evidence + key →
   Groq answers only from excerpts, citations mandatory, source
   expanders shown. Page warns: no patient-identifiable/confidential files;
   document Q&A is not clinical advice or repair authorization.

## Safety gates (first-class, enforced below the UI)

1. **No exact model = no answer** — `require_exact_device` in the use-case;
   the UI cannot search without a `DeviceIdentity`.
2. **Exact-model isolation** — retrieval input is SQL-filtered to one
   manufacturer+model; there is no cross-model query in the codebase.
3. **No evidence = no AI** — `evidence_is_sufficient` must pass before the
   Groq adapter is reachable; insufficient → plain "not found" (tested:
   summariser is not called).
4. **Citations mandatory** — answers always render their `SourceReference`s;
   `capture_source` refuses an answer without manual+page sources.
5. **Server key = AI ON (no BYOK, no tick-box)** — the admin setting
   `GROQ_API_KEY` in Streamlit Secrets/env turns AI on automatically for
   everyone; there is no consent checkbox. A small status line
   (`🤖 AI: ON · qwen/qwen3.8-27b`, or OFF + admin instruction) and a
   caption (matching text is sent to Groq; do not upload confidential/
   patient files) sit above the chat input / Ask button. Model is fixed
   to `qwen/qwen3.8-27b` (admin `GROQ_MODEL` override only). Users never
   paste a key or pick a model; the key value is never displayed, stored
   in the DB, logged, or committed. Secret lookup is robust
   (`infrastructure/server_config.py`: exact name, case-insensitive,
   `GROQ_KEY` alias, nested `[groq] api_key`, quotes/whitespace cleaned,
   placeholders = not set; env fallback). Missing key → exact-text mode;
   full Secrets TOML setup steps (Save → Reboot, common mistakes) and the
   **Test Groq connection** button (tiny ping, no file text, plain
   invalid-key/model/rate-limit errors, key never echoed) live in
   Settings only. Usage counts against the admin's Groq account.
   **Starts-and-stops fix** (`infrastructure/groq_adapter.py`): Qwen is a
   reasoning model, so requests set `reasoning_effort="none"` (instruct
   mode — no reasoning tokens eating the budget), temperature 0.7,
   top_p 0.8, `max_completion_tokens=4096` (was 1024), 60s client
   timeout, parameter-name fallback (`max_tokens`, drop reasoning/top_p)
   if an SDK/model rejects a parameter, one retry on empty/think-only
   answers and on transient 429/5xx/timeout, and auto-continue-once
   (append) when `finish_reason="length"`. The UI shows an
   "AI is answering…" spinner and chat errors flash via session state so
   the post-send rerun cannot wipe them.
6. **Documented parts only** — manual + page required to save a part.
7. **Staff-set PM only** — missing due date is an error; no interval logic.
8. **Scope honesty** — "not a medical device / not repair authorization"
   on login, Start and Ask; demo data is labelled fictional everywhere.

## Deployment

```text
GitHub repo (tajamal45/biomed-equipment-copilot1, public)
        │  push this folder
        ▼
Streamlit Community Cloud ── main file: app.py
        │  Secrets: ADMIN_PASSWORD + GROQ_API_KEY (new key)
        ▼
Users sign in as admin ──► ask (AI automatic) ──► Groq qwen/qwen3.8-27b
```

- Dependencies are only `streamlit`, `groq`, `PyMuPDF`; storage is stdlib
  `sqlite3`, so Community Cloud deployment stays light.
- **SQLite limits (known, accepted for a prototype):** Community Cloud
  storage is ephemeral — database and uploads can reset on restart/redeploy;
  single-file SQLite suits a pilot, not concurrent hospital-wide use. Real
  deployment would need managed Postgres + object storage behind hospital
  SSO/VPN, which is out of scope here.
- Scanned-image PDFs have no text layer and are rejected with a plain
  "OCR it first" message instead of being silently indexed as empty.
- Never commit keys, `secrets.toml`, `data.db`, or uploaded manuals
  (`.gitignore` blocks them).

## Non-goals (explicit)

- **Not** a medical device, clinical decision support, diagnosis, or repair
  authorization. No clinical advice, no "you may return this to service".
- No reports/analytics dashboard as a centrepiece (Start shows one quiet
  counts line, secondary to the workflow).
- No RBAC / multi-role user system — one prototype `admin` login only.
- No second AI provider (no Gemini), no BYOK/model picker: Groq with a
  fixed model + admin server key only, plus retrieval-only mode when the
  key is not set.
- No inventory/asset management beyond the device identity needed to scope
  manuals (no purchasing, depreciation, location tracking workflows).
- No prescribed PM intervals, part substitutions, or generated part numbers.
- No OCR, table-structure extraction, or multi-hospital tenancy.

## What was deliberately NOT copied from the previous app

The previous app (a separate project) had a broader, feature-led design.
This architecture intentionally does **not** carry over:

- Its `core/` + multi-page structure — replaced by problem-workflow layers
  (`domain / application / infrastructure / ui`) and use-case names taken
  from the workflow steps.
- A KPI/dashboard home page — Start now begins the job ("Which device?
  What do you need to find?"); counts are one secondary line.
- Reports/analytics pages, role-based access (admin/engineer/technician),
  and the Gemini provider option.
- Equipment-registry-as-asset-management framing — here a "device" is only
  an identity that scopes manual search.
- Generic "Ask AI" chat framing for manuals — renamed **Ask Manual**,
  because the manual (not the chatbot) is the source of truth; AI only
  summarises retrieved evidence. (💬 Chat with Files, added later at Noah's
  request, is a separate chosen-files document Q&A with the same gates.)
- Heavier stack choices (SQLAlchemy, optional embeddings) — stdlib
  `sqlite3` + keyword retrieval keeps the prototype deployable and auditable.

What *was* kept is only what the problem itself demands and what Noah asked
for in this build: exact-model cited retrieval, ticket preparation from
captured sources, documented parts, staff-set PM, simple mobile+PC UI,
Streamlit + GitHub + Groq (fixed model, admin server key).
