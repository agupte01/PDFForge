"""
Local OCR (Optical Character Recognition) via Tesseract.

Converts each PDF page to a high-resolution image using pdf2image (which
wraps the poppler library), then runs pytesseract on each image to extract
the text. The result is written to a plain UTF-8 text file.

This module is intentionally designed to degrade gracefully: `check_ocr_available`
can be called at any point to see whether both Python packages (pytesseract,
pdf2image) and the Tesseract binary are reachable. The OCR view calls it at
construction time and disables its action button if dependencies are missing,
rather than letting the user discover the problem after waiting for processing
to begin.

Supported languages match the most common Tesseract language packs. Additional
languages can be added to the LANGUAGES dict as long as the corresponding
Tesseract data file is installed on the system.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import OperationResult
from utils.exceptions import OCRError, DependencyError
from utils.validators import validate_pdf_file

LANGUAGES = {
    "English":              "eng",
    "French":               "fra",
    "German":               "deu",
    "Spanish":              "spa",
    "Italian":              "ita",
    "Portuguese":           "por",
    "Chinese (Simplified)": "chi_sim",
    "Japanese":             "jpn",
    "Arabic":               "ara",
}


@dataclass
class OCRInput:
    """Parameters for an OCR run."""
    file: Path
    output: Path           # .txt output file
    language: str = "eng"  # Tesseract language code
    dpi: int = 300         # render resolution — higher DPI improves accuracy on small text
    include_page_headers: bool = True


def check_ocr_available() -> tuple[bool, str]:
    """Check whether all OCR dependencies are importable.

    Returns (True, "") when everything is in order. Returns (False, hint)
    when something is missing, where hint is a human-readable install guide
    that can be shown directly in the UI.

    Note: this function checks Python package imports only. If pytesseract
    imports successfully but the Tesseract binary is not on PATH, the error
    will surface at runtime when `image_to_string` is first called.
    """
    missing = []
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        missing.append("pytesseract  →  pip install pytesseract")
    try:
        import pdf2image  # noqa: F401
    except ImportError:
        missing.append("pdf2image  →  pip install pdf2image")

    if missing:
        hint = "\n".join(missing)
        hint += "\n\nAlso requires Tesseract binary:\n  macOS:  brew install tesseract\n  Linux:  sudo apt install tesseract-ocr"
        return False, hint
    return True, ""


def run_ocr(inputs: OCRInput, progress_cb: Callable) -> OperationResult:
    """Run OCR on every page of a PDF and write the extracted text to a file.

    Steps:
      1. Render each PDF page to a PIL image at `inputs.dpi` resolution.
      2. Pass each image through Tesseract for text recognition.
      3. Concatenate results with optional page headers and write to disk.

    Progress is distributed as:
      0–5%   dependency check and input validation
      5–10%  PDF → images conversion
      10–90% per-page OCR (evenly divided)
      90–94% writing output file
      100%   done

    Raises:
        DependencyError: if pytesseract or pdf2image are not installed.
        OCRError: if rendering, OCR, or file writing fails.
        FileValidationError: if path checks fail.
    """
    available, hint = check_ocr_available()
    if not available:
        raise DependencyError(f"OCR dependencies missing:\n{hint}")

    validate_pdf_file(inputs.file)

    import pytesseract
    from pdf2image import convert_from_path

    progress_cb(5, "Converting PDF pages to images…")
    try:
        images = convert_from_path(str(inputs.file), dpi=inputs.dpi)
    except Exception as e:
        raise OCRError(f"Failed to render PDF: {e}")

    if not images:
        raise OCRError("No pages to process.")

    total = len(images)
    pages_text: list[str] = []
    total_chars = 0

    for i, img in enumerate(images):
        progress_cb(int(10 + (i / total) * 80), f"OCR page {i + 1}/{total}…")
        try:
            text = pytesseract.image_to_string(img, lang=inputs.language)
        except Exception as e:
            raise OCRError(f"OCR failed on page {i + 1}: {e}")
        pages_text.append(text)
        total_chars += len(text.strip())

    # Assemble the full text with optional per-page headers
    lines = []
    for i, text in enumerate(pages_text):
        if inputs.include_page_headers:
            lines.append(f"--- Page {i + 1} ---")
        lines.append(text)
    full_text = "\n\n".join(lines)

    progress_cb(94, "Writing output…")
    try:
        inputs.output.write_text(full_text, encoding="utf-8")
    except OSError as e:
        raise OCRError(f"Cannot write output: {e}")

    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        output_path=inputs.output,
        pages_count=total,
        message=f"OCR complete — {total_chars:,} characters extracted from {total} pages.",
        extra={"pages_text": pages_text, "total_chars": total_chars},
    )
