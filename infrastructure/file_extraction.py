"""Uploaded-file extraction for Chat with Files.

Turns a file into [(locator, page_or_None, text), ...] so every excerpt can
cite where it came from: PDF keeps page numbers, text/Markdown keep section
or line references, CSV keeps row lines, DOCX keeps paragraph sections.
Stdlib only, except PyMuPDF for PDF (already a dependency).
"""
import csv
import io
import os
import re
import zipfile
import xml.etree.ElementTree as ET

SUPPORTED_TYPES = ["pdf", "txt", "md", "csv", "docx"]
MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MB per file, shown plainly in the UI


class UnsupportedFile(Exception):
    pass


class NoReadableText(Exception):
    pass


def file_extension(filename):
    return os.path.splitext(filename or "")[1].lower().lstrip(".")


def validate_upload(filename, data):
    """Plain validation: supported type + size. Returns the extension."""
    ext = file_extension(filename)
    if ext not in SUPPORTED_TYPES:
        raise UnsupportedFile(
            f"'{filename}' is not supported. Please upload one of: "
            "PDF, TXT, MD, CSV, or DOCX.")
    if not data:
        raise UnsupportedFile(f"'{filename}' is empty. Nothing was saved.")
    if len(data) > MAX_FILE_BYTES:
        raise UnsupportedFile(
            f"'{filename}' is too big ({len(data) / 1024 / 1024:.1f} MB). "
            "The limit is 25 MB per file. Nothing was saved.")
    return ext


def _decode(data):
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _text_sections(text):
    """Split text/Markdown by headings; fall back to line ranges."""
    lines = text.splitlines()
    sections, title, start, buf = [], None, 1, []

    def flush(end_line):
        body = "\n".join(buf).strip()
        if body:
            locator = (f"section: {title}" if title
                       else f"lines {start}-{end_line}")
            sections.append((locator, None, body))

    for i, line in enumerate(lines, start=1):
        heading = re.match(r"^#{1,6}\s+(.*)$", line.strip())
        if heading:
            flush(i - 1)
            title, start, buf = heading.group(1).strip(), i, [line]
        else:
            if not buf:
                start = i
            buf.append(line)
    flush(len(lines))
    return sections


def _csv_sections(text):
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return []
    header = " | ".join(c.strip() for c in rows[0] if c.strip())
    sections, batch, batch_start = [], [], 2
    for i, row in enumerate(rows[1:], start=2):  # line 1 is the header
        cells = [c.strip() for c in row]
        if any(cells):
            batch.append(f"Row {i}: " + " | ".join(cells))
        if len(batch) >= 20:
            sections.append((f"lines {batch_start}-{i}", None,
                             (f"Columns: {header}\n" if header else "")
                             + "\n".join(batch)))
            batch, batch_start = [], i + 1
    if batch:
        sections.append((f"lines {batch_start}-{len(rows)}", None,
                         (f"Columns: {header}\n" if header else "")
                         + "\n".join(batch)))
    if not sections and header:  # header-only CSV still says something
        sections.append(("line 1", None, f"Columns: {header}"))
    return sections


def _docx_sections(data):
    """DOCX is a zip of XML — read paragraphs with stdlib only."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            xml_bytes = zf.read("word/document.xml")
    except Exception:
        raise UnsupportedFile(
            "Could not read this DOCX file. Please check it opens in Word, "
            "then upload again. Nothing was saved.")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs = []
    for para in root.iter("{%s}p" % ns["w"]):
        style = para.find(".//w:pStyle", ns)
        style_val = style.get("{%s}val" % ns["w"], "") if style is not None else ""
        text = "".join(t.text or "" for t in para.iter("{%s}t" % ns["w"])).strip()
        if text:
            paragraphs.append((style_val.lower().startswith("heading"), text))
    sections, title, buf, start = [], None, [], 1

    def flush(end):
        body = "\n".join(buf).strip()
        if body:
            locator = (f"section: {title}" if title
                       else f"paragraphs {start}-{end}")
            sections.append((locator, None, body))

    for i, (is_heading, text) in enumerate(paragraphs, start=1):
        if is_heading:
            flush(i - 1)
            title, start, buf = text, i, [text]
        else:
            if not buf:
                start = i
            buf.append(text)
    flush(len(paragraphs))
    return sections


def extract_sections(filename, data):
    """Returns [(locator, page_or_None, text), ...]; raises plain errors."""
    ext = validate_upload(filename, data)
    if ext == "pdf":
        from infrastructure import pdf_extraction
        try:
            pages = pdf_extraction.extract_pages(data)
        except pdf_extraction.NoReadableText:
            raise NoReadableText(
                "This PDF has no readable text (it may be scanned images). "
                "Please OCR it first, then upload again. Nothing was saved.")
        sections = [(f"p. {n}", n, t.strip()) for n, t in pages if t.strip()]
    elif ext == "csv":
        sections = _csv_sections(_decode(data))
    elif ext == "docx":
        sections = _docx_sections(data)
    else:  # txt / md
        sections = _text_sections(_decode(data))
    if not any(text.strip() for _, _, text in sections):
        raise NoReadableText(
            f"No readable text found in '{filename}'. Nothing was saved.")
    return sections
