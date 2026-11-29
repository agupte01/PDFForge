"""
PDF page editing — reorder, rotate, and delete pages.

Rather than applying operations one at a time to intermediate files, all edits
are collected into a list of operation objects and applied in a single pass
over the original document. This approach avoids accumulating rounding errors
from repeated encode/decode cycles and keeps peak memory usage bounded.

Operation application order matters:

  1. ReorderOp — establishes the new page sequence.
  2. RotateOp  — marks pages for rotation. Cumulative rotations are handled
                 correctly (two 90° rotations become 180°, etc.).
  3. DeleteOp  — excludes pages from the final output.

The operations are applied in list order, so the caller can queue multiple
operations and the last one of each type wins in cases of conflict.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Union

from pypdf import PdfReader, PdfWriter

from . import OperationResult
from utils.exceptions import EditError, PDFReadError
from utils.validators import validate_pdf_file, validate_output_path


@dataclass
class ReorderOp:
    """Request a new page order.

    `new_order` is a list of 0-based page indices from the original document.
    For example, [2, 0, 1] moves the third page to the front.
    """
    new_order: list


@dataclass
class RotateOp:
    """Rotate one or more pages by a fixed angle.

    `pages` is a list of 0-based page indices.
    `angle` must be 90, 180, or 270 (clockwise).
    Multiple RotateOps on the same page are accumulated, so rotating a page
    by 90° twice produces a net 180° rotation.
    """
    pages: list
    angle: int


@dataclass
class DeleteOp:
    """Remove one or more pages from the output.

    `pages` is a list of 0-based page indices from the *original* document,
    evaluated after any reordering has been applied.
    """
    pages: list


@dataclass
class EditInput:
    """All the page edits to apply to a single PDF."""
    file: Path
    output: Path
    operations: list = field(default_factory=list)


def apply_edits(inputs: EditInput, progress_cb: Callable) -> OperationResult:
    """Apply a sequence of page operations and write the result to disk.

    The function processes all operations in one pass so the source file is
    opened only once. Pages not covered by any operation are preserved as-is.

    Raises:
        EditError: if no pages remain after deletions, or if writing fails.
        PDFReadError: if the source file cannot be opened or is encrypted.
        FileValidationError: if path checks fail.
    """
    validate_pdf_file(inputs.file)
    validate_output_path(inputs.output)

    progress_cb(5, "Opening PDF...")
    try:
        reader = PdfReader(str(inputs.file))
    except Exception as e:
        raise PDFReadError(f"Cannot read '{inputs.file.name}': {e}")

    if reader.is_encrypted:
        raise PDFReadError("PDF is password-protected. Decrypt it first.")

    total_pages = len(reader.pages)
    if total_pages == 0:
        raise EditError("PDF has no pages.")

    # Start with the natural page order and empty modification maps
    page_order = list(range(total_pages))
    rotation_map: dict = {}  # {page_idx: cumulative_rotation_degrees}
    delete_set: set = set()

    # Process each operation in sequence. Later operations of the same type
    # override earlier ones (last ReorderOp wins; rotations accumulate).
    for op in inputs.operations:
        if isinstance(op, ReorderOp):
            page_order = [int(i) for i in op.new_order]
        elif isinstance(op, RotateOp):
            for idx in op.pages:
                # Add angles modulo 360 so we never store values >= 360
                rotation_map[idx] = (rotation_map.get(idx, 0) + op.angle) % 360
        elif isinstance(op, DeleteOp):
            delete_set.update(op.pages)

    # Remove deleted pages from the reordered sequence
    final_pages = [i for i in page_order if i not in delete_set]
    if not final_pages:
        raise EditError("No pages remaining after applying deletions.")

    writer = PdfWriter()
    progress_cb(15, "Applying edits...")
    for i, page_idx in enumerate(final_pages):
        page = reader.pages[page_idx]
        rot = rotation_map.get(page_idx, 0)
        if rot:
            page.rotate(rot)
        writer.add_page(page)
        pct = 15 + int((i + 1) / len(final_pages) * 75)
        progress_cb(pct, f"Processing page {i + 1}/{len(final_pages)}")

    progress_cb(92, "Writing output PDF...")
    try:
        with open(inputs.output, "wb") as f:
            writer.write(f)
    except OSError as e:
        raise EditError(f"Cannot write output: {e}")

    size = inputs.output.stat().st_size
    progress_cb(100, "Done")
    deleted = max(0, total_pages - len(final_pages))
    return OperationResult(
        success=True,
        output_path=inputs.output,
        pages_count=len(final_pages),
        file_size_after=size,
        message=f"Saved {len(final_pages)} pages" + (f" ({deleted} deleted)" if deleted else ""),
    )
