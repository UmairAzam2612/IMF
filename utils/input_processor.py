"""
utils/input_processor.py
PDF ingestion layer. One public function: extract_text(file_bytes).

Responsibilities:
  - Enforce the 2 MB file size limit.
  - Detect scanned PDFs (no text layer + image-only pages) and reject them.
  - Extract layout-aware markdown text via pymupdf4llm.
  - Return the text string or raise a descriptive ValueError.
"""

import pymupdf          # PyMuPDF — installed automatically with pymupdf4llm
import pymupdf4llm

MAX_BYTES = 2 * 1024 * 1024  # 2 MB


def _is_scanned(doc: pymupdf.Document) -> bool:
    """
    A PDF is considered scanned when EVERY page has no selectable text
    but contains at least one embedded image.
    A page that has any real text is enough to treat the PDF as digital.
    """
    for page in doc:
        text = page.get_text().strip()
        if text:
            # At least one page has real text — it's a digital PDF
            return False

    # Zero pages had text. Check whether there are images (scan signature).
    for page in doc:
        if page.get_images(full=True):
            return True

    # No text AND no images — blank or corrupt PDF, handled separately
    return False


def extract_text(file_bytes: bytes) -> str:
    """
    Extract layout-aware markdown text from a digital PDF.

    Args:
        file_bytes: raw bytes of the uploaded PDF file.

    Returns:
        Markdown string of the PDF's text content.

    Raises:
        ValueError with a user-facing message for every rejection case.
    """
    if len(file_bytes) > MAX_BYTES:
        raise ValueError(
            "File exceeds the 2 MB limit. Lab report PDFs are typically under "
            "500 KB. Please verify you have uploaded the correct file."
        )

    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise ValueError("The uploaded file could not be read as a valid PDF.") from exc

    if doc.page_count == 0:
        raise ValueError("The uploaded PDF appears to be blank or empty.")

    if _is_scanned(doc):
        raise ValueError(
            "This appears to be a scanned PDF image. IMF can only process "
            "digital (text-layer) PDFs. Please upload a digital PDF or enter "
            "your lab values manually using the manual entry form."
        )

    # pymupdf4llm works from the file path or a Document object.
    # We pass the already-opened document to avoid re-opening.
    markdown_text: str = pymupdf4llm.to_markdown(doc)

    if not markdown_text.strip():
        raise ValueError(
            "No readable text could be extracted from this PDF. "
            "Please try the manual entry pathway instead."
        )

    return markdown_text
