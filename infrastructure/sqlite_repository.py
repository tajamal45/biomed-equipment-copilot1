"""SQLite repositories (stdlib only).

Table names mirror the problem workflow: devices (identity only, to scope
manuals), manual_documents, page_chunks, tickets (with captured source
references), documented_parts, pm_plans. No analytics/asset tables.
"""
import hashlib
import os
import sqlite3
from datetime import date, timedelta

DEFAULT_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    manufacturer TEXT NOT NULL,
    model TEXT NOT NULL,
    serial TEXT DEFAULT '',
    department TEXT DEFAULT '',
    location TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS manual_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    manufacturer TEXT NOT NULL,
    model TEXT NOT NULL,
    file_hash TEXT UNIQUE,
    page_count INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS page_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    manual_id INTEGER NOT NULL REFERENCES manual_documents(id),
    page INTEGER NOT NULL,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    manufacturer TEXT DEFAULT '',
    model TEXT DEFAULT '',
    serial TEXT DEFAULT '',
    description TEXT DEFAULT '',
    source_refs TEXT DEFAULT '',
    status TEXT DEFAULT 'Open',
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS documented_parts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    part_name TEXT NOT NULL,
    part_number TEXT DEFAULT '',
    manufacturer TEXT NOT NULL,
    model TEXT NOT NULL,
    manual_name TEXT DEFAULT '',
    page INTEGER,
    notes TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS uploaded_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    file_type TEXT DEFAULT '',
    file_hash TEXT UNIQUE,
    size_bytes INTEGER DEFAULT 0,
    page_count INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS uploaded_file_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER NOT NULL REFERENCES uploaded_files(id),
    locator TEXT DEFAULT '',
    page INTEGER,
    chunk_index INTEGER DEFAULT 0,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pm_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    manufacturer TEXT DEFAULT '',
    model TEXT DEFAULT '',
    serial TEXT DEFAULT '',
    task TEXT NOT NULL,
    due_date TEXT NOT NULL,
    responsible TEXT DEFAULT '',
    done INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now'))
);
"""


def connect(db_path=None):
    path = db_path or os.environ.get("BIOMED_DB_PATH") or DEFAULT_DB
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path=None):
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def _rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _insert(sql, params, db_path=None):
    conn = connect(db_path)
    try:
        cur = conn.execute(sql, params)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


# --- Device identity (only enough to scope manuals to the exact model) -----
def add_device(manufacturer, model, serial="", department="", location="", db_path=None):
    return _insert(
        "INSERT INTO devices (manufacturer, model, serial, department, location)"
        " VALUES (?,?,?,?,?)",
        (manufacturer.strip(), model.strip(), serial.strip(),
         department.strip(), location.strip()), db_path)


def list_devices(search="", db_path=None):
    conn = connect(db_path)
    try:
        if search.strip():
            like = f"%{search.strip()}%"
            return _rows(conn, """SELECT * FROM devices WHERE manufacturer LIKE ? OR model LIKE ?
                                  OR serial LIKE ? OR department LIKE ? OR location LIKE ?
                                  ORDER BY manufacturer, model""", (like,) * 5)
        return _rows(conn, "SELECT * FROM devices ORDER BY manufacturer, model")
    finally:
        conn.close()


def list_device_identities(db_path=None):
    """Distinct exact (manufacturer, model) pairs from devices + manuals."""
    conn = connect(db_path)
    try:
        rows = _rows(conn, """
            SELECT manufacturer, model FROM devices
            UNION
            SELECT manufacturer, model FROM manual_documents
            ORDER BY manufacturer, model""")
        return [(r["manufacturer"], r["model"]) for r in rows]
    finally:
        conn.close()


# --- Manual documents + page chunks ----------------------------------------
def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def add_manual_document(name, manufacturer, model, pages, file_hash_value=None, db_path=None):
    """pages: list of (page_number, text). Returns (manual_id, is_duplicate).
    Page numbers are preserved on every chunk so citations stay exact."""
    conn = connect(db_path)
    try:
        if file_hash_value:
            existing = conn.execute(
                "SELECT id FROM manual_documents WHERE file_hash = ?",
                (file_hash_value,)).fetchone()
            if existing:
                return existing["id"], True
        cur = conn.execute(
            "INSERT INTO manual_documents (name, manufacturer, model, file_hash, page_count)"
            " VALUES (?,?,?,?,?)",
            (name.strip(), manufacturer.strip(), model.strip(), file_hash_value, len(pages)))
        manual_id = cur.lastrowid
        for page_number, text in pages:
            text = (text or "").strip()
            for start in range(0, len(text), 1200):  # chunk long pages, keep page no.
                conn.execute("INSERT INTO page_chunks (manual_id, page, text) VALUES (?,?,?)",
                             (manual_id, int(page_number), text[start:start + 1200]))
        conn.commit()
        return manual_id, False
    finally:
        conn.close()


def list_manual_documents(db_path=None):
    conn = connect(db_path)
    try:
        return _rows(conn, """SELECT m.*,
                              (SELECT COUNT(*) FROM page_chunks c WHERE c.manual_id = m.id)
                              AS chunk_count
                              FROM manual_documents m
                              ORDER BY m.manufacturer, m.model, m.name""")
    finally:
        conn.close()


def chunks_for_exact_device(manufacturer, model, db_path=None):
    """Page chunks ONLY for the exact manufacturer + model. This SQL filter is
    the wrong-model safety gate; there is no cross-model search anywhere."""
    conn = connect(db_path)
    try:
        return _rows(conn, """SELECT c.id, c.page, c.text, m.name AS manual_name,
                                     m.manufacturer, m.model
                              FROM page_chunks c JOIN manual_documents m ON m.id = c.manual_id
                              WHERE lower(m.manufacturer) = lower(?)
                                AND lower(m.model) = lower(?)
                              ORDER BY m.name, c.page, c.id""",
                     (manufacturer.strip(), model.strip()))
    finally:
        conn.close()


# --- Tickets (prepared from captured sources) -------------------------------
TICKET_STATUSES = ["Open", "In Progress", "Waiting for Parts", "Done", "Closed"]


def add_ticket(title, manufacturer="", model="", serial="", description="",
               source_refs="", db_path=None):
    return _insert(
        """INSERT INTO tickets (title, manufacturer, model, serial, description, source_refs)
           VALUES (?,?,?,?,?,?)""",
        (title.strip(), manufacturer.strip(), model.strip(), serial.strip(),
         description.strip(), source_refs.strip()), db_path)


def list_tickets(status="", db_path=None):
    conn = connect(db_path)
    try:
        if status:
            return _rows(conn, "SELECT * FROM tickets WHERE status = ? ORDER BY id DESC",
                         (status,))
        return _rows(conn, "SELECT * FROM tickets ORDER BY id DESC")
    finally:
        conn.close()


def update_ticket_status(ticket_id, status, db_path=None):
    if status not in TICKET_STATUSES:
        raise ValueError(f"Status must be one of {TICKET_STATUSES}")
    conn = connect(db_path)
    try:
        conn.execute("UPDATE tickets SET status = ? WHERE id = ?", (status, ticket_id))
        conn.commit()
    finally:
        conn.close()


# --- Documented parts --------------------------------------------------------
def add_documented_part(part_name, part_number, manufacturer, model,
                        manual_name, page, notes="", db_path=None):
    return _insert(
        """INSERT INTO documented_parts
           (part_name, part_number, manufacturer, model, manual_name, page, notes)
           VALUES (?,?,?,?,?,?,?)""",
        (part_name.strip(), part_number.strip(), manufacturer.strip(), model.strip(),
         manual_name.strip(), int(page), notes.strip()), db_path)


def search_documented_parts(manufacturer="", model="", search="", db_path=None):
    conn = connect(db_path)
    try:
        sql, params = "SELECT * FROM documented_parts WHERE 1=1", []
        if manufacturer.strip():
            sql += " AND lower(manufacturer) = lower(?)"; params.append(manufacturer.strip())
        if model.strip():
            sql += " AND lower(model) = lower(?)"; params.append(model.strip())
        if search.strip():
            sql += " AND (part_name LIKE ? OR part_number LIKE ?)"
            params += [f"%{search.strip()}%"] * 2
        sql += " ORDER BY manufacturer, model, part_name"
        return _rows(conn, sql, params)
    finally:
        conn.close()


# --- PM plans (staff-set due dates only) -------------------------------------
def add_pm_plan(task, due_date_iso, manufacturer="", model="", serial="",
                responsible="", db_path=None):
    return _insert(
        """INSERT INTO pm_plans (manufacturer, model, serial, task, due_date, responsible)
           VALUES (?,?,?,?,?,?)""",
        (manufacturer.strip(), model.strip(), serial.strip(), task.strip(),
         due_date_iso, responsible.strip()), db_path)


def list_pm_plans(db_path=None, today=None):
    today = today or date.today()
    conn = connect(db_path)
    try:
        rows = _rows(conn, "SELECT * FROM pm_plans ORDER BY done, due_date")
    finally:
        conn.close()
    for r in rows:
        due = date.fromisoformat(r["due_date"])
        r["overdue"] = (not r["done"]) and due < today
        r["due_soon"] = (not r["done"]) and today <= due <= today + timedelta(days=30)
    return rows


def mark_pm_done(pm_id, db_path=None):
    conn = connect(db_path)
    try:
        conn.execute("UPDATE pm_plans SET done = 1 WHERE id = ?", (pm_id,))
        conn.commit()
    finally:
        conn.close()


def small_counts(db_path=None, today=None):
    """Secondary counts for the Start page footer — not a dashboard."""
    today = (today or date.today()).isoformat()
    conn = connect(db_path)
    try:
        def one(sql, params=()):
            return conn.execute(sql, params).fetchone()[0]
        return {
            "devices": one("SELECT COUNT(*) FROM devices"),
            "manuals": one("SELECT COUNT(*) FROM manual_documents"),
            "open_tickets": one(
                "SELECT COUNT(*) FROM tickets WHERE status NOT IN ('Done','Closed')"),
            "uploaded_files": one("SELECT COUNT(*) FROM uploaded_files")
            if conn.execute("SELECT name FROM sqlite_master WHERE type='table'"
                            " AND name='uploaded_files'").fetchone() else 0,
            "overdue_pm": one(
                "SELECT COUNT(*) FROM pm_plans WHERE done = 0 AND due_date < ?", (today,)),
        }
    finally:
        conn.close()


# --- Uploaded files for Chat with Files --------------------------------------
def add_uploaded_file(name, file_type, sections, file_hash_value=None,
                      size_bytes=0, db_path=None):
    """sections: [(locator, page_or_None, text)]. Returns (file_id, duplicate).
    Long sections are chunked; locator/page stay on every chunk for citations."""
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)  # migration-safe for older databases
        if file_hash_value:
            existing = conn.execute(
                "SELECT id FROM uploaded_files WHERE file_hash = ?",
                (file_hash_value,)).fetchone()
            if existing:
                return existing["id"], True
        pages = {page for _, page, _ in sections if page}
        cur = conn.execute(
            "INSERT INTO uploaded_files (name, file_type, file_hash, size_bytes, page_count)"
            " VALUES (?,?,?,?,?)",
            (name.strip(), file_type, file_hash_value, int(size_bytes), len(pages)))
        file_id, index = cur.lastrowid, 0
        for locator, page, text in sections:
            text = (text or "").strip()
            for start in range(0, len(text), 1200):
                conn.execute(
                    "INSERT INTO uploaded_file_chunks"
                    " (file_id, locator, page, chunk_index, text) VALUES (?,?,?,?,?)",
                    (file_id, locator, page, index, text[start:start + 1200]))
                index += 1
        conn.commit()
        return file_id, False
    finally:
        conn.close()


def list_uploaded_files(db_path=None):
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        return _rows(conn, """SELECT f.*,
                              (SELECT COUNT(*) FROM uploaded_file_chunks c
                               WHERE c.file_id = f.id) AS chunk_count
                              FROM uploaded_files f ORDER BY f.id""")
    finally:
        conn.close()


def chunks_for_files(file_ids, db_path=None):
    """Chunks ONLY from the chosen uploaded files. Empty selection = no chunks,
    so chat can never silently search files the user did not choose."""
    ids = [int(i) for i in (file_ids or [])]
    if not ids:
        return []
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        marks = ",".join("?" * len(ids))
        return _rows(conn, f"""SELECT c.id, c.locator, c.page, c.chunk_index, c.text,
                                     f.id AS file_id, f.name AS manual_name
                              FROM uploaded_file_chunks c
                              JOIN uploaded_files f ON f.id = c.file_id
                              WHERE f.id IN ({marks})
                              ORDER BY f.id, c.chunk_index""", ids)
    finally:
        conn.close()


def delete_uploaded_file(file_id, db_path=None):
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.execute("DELETE FROM uploaded_file_chunks WHERE file_id = ?", (file_id,))
        conn.execute("DELETE FROM uploaded_files WHERE id = ?", (file_id,))
        conn.commit()
    finally:
        conn.close()


def clear_uploaded_files(db_path=None):
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.execute("DELETE FROM uploaded_file_chunks")
        conn.execute("DELETE FROM uploaded_files")
        conn.commit()
    finally:
        conn.close()
