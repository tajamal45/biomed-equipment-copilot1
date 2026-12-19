"""PDF extraction: manual PDF -> [(page_number, text), ...] via PyMuPDF.

Page numbers are kept so every excerpt can cite its exact page. A scanned
PDF with no text layer is rejected plainly instead of indexed as nothing.
"""


class NoReadableText(Exception):
    pass


def extract_pages(pdf_bytes):
    import pymupdf
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    pages = [(i + 1, page.get_text()) for i, page in enumerate(doc)]
    if not any(text.strip() for _, text in pages):
        raise NoReadableText(
            "This PDF has no readable text (it may be scanned images). "
            "Please OCR it first, then upload again. Nothing was saved.")
    return pages
