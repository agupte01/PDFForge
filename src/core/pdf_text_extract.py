"""
PDF text layer extraction.

Pulls the embedded text directly from the PDF's content streams using pypdf.
This is fast and works well for digitally created PDFs, but produces no output
for scanned documents where pages are stored as images with no text layer.

When no meaningful text is found (fewer than 20 characters across the first
few pages) the result is flagged as potentially scanned via the `is_scanned`
field in `extra`, and the message includes a warning so the user knows to try
the OCR tool instead.

The `extract_text_preview` helper is intentionally lightweight — it opens the
file, reads up to `max_pages` pages, and returns without writing anything to
disk. Views can call it immediately after a file is dropped to display a quick
preview in the settings panel.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from pypdf import PdfReader

from . import OperationResult
from utils.exceptions import TextExtractionError, PDFReadError
from utils.validators import validate_pdf_file


@dataclass
class TextExtractionInput:
    """Parameters for a full text extraction run."""
    file: Path
    output: Path                           # the .txt file to write
    include_page_headers: bool = True      # insert "--- Page N ---" separators
    page_separator: str = "\n\n--- Page {n} ---\n\n"


def extract_text(inputs: TextExtractionInput, progress_cb: Callable) -> OperationResult:
    """Extract all text from a PDF and write it to a UTF-8 text file.

    Progress is reported per page. The final 15% of the bar is reserved for
    building the output string and writing the file.

    The `extra` dict in the result contains:
      - pages_text: list[str]  — raw text per page
      - total_chars: int       — total non-whitespace characters found
      - has_text: bool         — True if the PDF has a meaningful text layer
      - is_scanned: bool       — True if the document appears to be image-only

    Raises:
        TextExtractionError: if writing the output file fails.
        PDFReadError: if the source cannot be opened or is encrypted.
        FileValidationError: if path checks fail.
    """
    validate_pdf_file(inputs.file)

    progress_cb(5, "Opening PDF…")
    try:
        reader = PdfReader(str(inputs.file))
    except Exception as e:
        raise PDFReadError(f"Cannot read '{inputs.file.name}': {e}")

    if reader.is_encrypted:
        raise PDFReadError("PDF is password-protected. Decrypt it first.")

    total = len(reader.pages)
    pages_text: list[str] = []
    total_chars = 0

    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        pages_text.append(text)
        total_chars += len(text.strip())
        progress_cb(int((i + 1) / total * 85), f"Extracting page {i + 1}/{total}")

    # Heuristic: fewer than 20 characters across the whole document almost
    # certainly means the PDF is a scanned image with no embedded text.
    has_text = total_chars > 20
    is_scanned = not has_text and total > 0

    # Assemble the full document text with optional per-page headers
    lines = []
    for i, text in enumerate(pages_text):
        if inputs.include_page_headers:
            lines.append(inputs.page_separator.format(n=i + 1).lstrip("\n"))
        lines.append(text)
    full_text = "\n".join(lines)

    progress_cb(90, "Writing text file…")
    try:
        inputs.output.write_text(full_text, encoding="utf-8")
    except OSError as e:
        raise TextExtractionError(f"Cannot write output: {e}")

    progress_cb(100, "Done")

    status = "extracted" if has_text else "WARNING: PDF appears to be scanned (no selectable text found)"
    return OperationResult(
        success=True,
        output_path=inputs.output,
        pages_count=total,
        message=f"{total_chars:,} characters {status}.",
        extra={
            "pages_text": pages_text,
            "total_chars": total_chars,
            "has_text": has_text,
            "is_scanned": is_scanned,
        },
    )


def extract_text_preview(file: Path, max_pages: int = 3) -> tuple[str, bool]:
    """Quickly extract text from the first few pages for UI preview purposes.

    Does not write any files. Returns (preview_text, has_text) where
    has_text is True if at least 20 non-whitespace characters were found.
    Returns ("", False) silently if the file cannot be read.
    """
    try:
        reader = PdfReader(str(file))
    except Exception:
        return "", False

    lines = []
    total_chars = 0
    for i, page in enumerate(reader.pages[:max_pages]):
        text = page.extract_text() or ""
        total_chars += len(text.strip())
        lines.append(f"--- Page {i + 1} ---\n{text}")

    return "\n\n".join(lines), total_chars > 20
