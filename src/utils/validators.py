"""
File and path validation.

These functions are called at the start of every core operation to catch bad
inputs before any expensive processing begins. Raising early with a clear
message is far more useful than letting pypdf or pikepdf raise a cryptic
internal error mid-way through a large file.

All functions raise FileValidationError, which is a subclass of PDFForgeError,
so the worker catches it and emits it as a user-visible error signal.

The PDF_MAGIC check reads only the first 4 bytes of the file, which is fast
even for very large PDFs. Some tools produce PDFs that begin with a BOM or
whitespace before the %PDF header — if this becomes an issue the read could be
extended to scan the first 1024 bytes.
"""

import os
import re
from pathlib import Path

from .exceptions import FileValidationError

MAX_FILE_SIZE = 500 * 1024 * 1024   # 500 MB — above this, memory pressure becomes a concern
PDF_MAGIC = b"%PDF"
SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}


def validate_pdf_file(path: Path) -> None:
    """Confirm that `path` points to a readable, valid PDF file.

    Checks performed (in order):
      1. File exists on disk.
      2. Extension is .pdf (case-insensitive).
      3. File is not empty.
      4. File does not exceed the size limit.
      5. First 4 bytes are %PDF (magic number check).

    Raises:
        FileValidationError: with a descriptive message on the first failed check.
    """
    if not path.exists():
        raise FileValidationError(f"File not found: {path}")
    if path.suffix.lower() != ".pdf":
        raise FileValidationError(f"Not a PDF file: {path.name}")
    if path.stat().st_size == 0:
        raise FileValidationError(f"File is empty: {path.name}")
    if path.stat().st_size > MAX_FILE_SIZE:
        raise FileValidationError(f"File too large (max 500 MB): {path.name}")
    with open(path, "rb") as f:
        if f.read(4) != PDF_MAGIC:
            raise FileValidationError(f"Invalid PDF (missing %PDF header): {path.name}")


def validate_image_file(path: Path) -> None:
    """Confirm that `path` points to a non-empty image file with a supported extension.

    Raises:
        FileValidationError: if the file is missing, has an unsupported extension,
                             or is empty.
    """
    if not path.exists():
        raise FileValidationError(f"File not found: {path}")
    if path.suffix.lower() not in SUPPORTED_IMAGE_EXTS:
        raise FileValidationError(
            f"Unsupported image format '{path.suffix}': {path.name}"
        )
    if path.stat().st_size == 0:
        raise FileValidationError(f"File is empty: {path.name}")


def validate_page_range(range_str: str, total: int) -> list[tuple[int, int]]:
    """Parse a human-entered page range string into a list of (start, end) tuples.

    Accepts comma- or semicolon-separated segments where each segment is either
    a single page number ("5") or an inclusive range ("3-7"). All values are
    1-indexed and must be within [1, total].

    Examples:
        "1-3, 5, 7-9"  →  [(1,3), (5,5), (7,9)]
        "2"            →  [(2,2)]

    Raises:
        FileValidationError: if the string is empty, contains unrecognisable
                             segments, uses page numbers out of range, or has
                             a start greater than its end.
    """
    if not range_str.strip():
        raise FileValidationError("Page range cannot be empty.")

    results = []
    parts = re.split(r"[,;]", range_str)
    for part in parts:
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise FileValidationError(f"Invalid page range segment: '{part}'")
        start = int(m.group(1))
        end = int(m.group(2)) if m.group(2) else start
        if start < 1 or end < 1:
            raise FileValidationError("Page numbers must be >= 1.")
        if start > end:
            raise FileValidationError(
                f"Range start ({start}) must be <= end ({end})."
            )
        if end > total:
            raise FileValidationError(
                f"Page {end} exceeds document length ({total} pages)."
            )
        results.append((start, end))

    if not results:
        raise FileValidationError("No valid page ranges found.")
    return results


def validate_output_path(path: Path) -> None:
    """Check that the output file's parent directory exists and is writable.

    Does not check whether the file itself exists — overwriting an existing
    output file is intentional behaviour.

    Raises:
        FileValidationError: if the parent directory is missing or not writable.
    """
    if not path.parent.exists():
        raise FileValidationError(
            f"Output directory does not exist: {path.parent}"
        )
    if not os.access(path.parent, os.W_OK):
        raise FileValidationError(
            f"Output directory is not writable: {path.parent}"
        )


def validate_output_dir(directory: Path) -> None:
    """Check that a directory exists and is writable.

    Used by operations that write multiple output files (split, pdf-to-images).

    Raises:
        FileValidationError: if the directory is missing or not writable.
    """
    if not directory.exists():
        raise FileValidationError(f"Directory does not exist: {directory}")
    if not os.access(directory, os.W_OK):
        raise FileValidationError(f"Directory is not writable: {directory}")
