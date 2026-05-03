"""
PDF split operation.

Supports two splitting strategies:

  range  — the user specifies explicit page ranges like "1-3, 5, 7-9".
            Each range produces one output file.

  every_n — the document is divided into chunks of N pages each.
            Useful for splitting a large scanned book into chapters of
            equal size without knowing the exact page numbers.

Output filenames embed the page range (e.g. report_p0001-p0012.pdf) so the
files sort correctly in any file manager and their contents are self-evident.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal, Optional

from pypdf import PdfReader, PdfWriter

from . import OperationResult
from utils.exceptions import SplitError, PDFReadError
from utils.validators import validate_pdf_file, validate_output_dir, validate_page_range


@dataclass
class SplitInput:
    """Parameters for a split operation.

    Only one of `range_str` or `every_n` needs to be set, depending on the
    chosen mode.
    """
    file: Path
    output_dir: Path
    mode: Literal["range", "every_n"]
    range_str: Optional[str] = None   # used when mode == "range"
    every_n: Optional[int] = None     # used when mode == "every_n"


def split_pdf(inputs: SplitInput, progress_cb: Callable) -> OperationResult:
    """Split a PDF into multiple smaller files.

    Returns an OperationResult whose `output_paths` list contains one Path per
    output file, in page order.

    Raises:
        SplitError: on invalid parameters or if a split produces no pages.
        PDFReadError: if the file cannot be opened or is password-protected.
        FileValidationError: if path checks fail.
    """
    validate_pdf_file(inputs.file)
    validate_output_dir(inputs.output_dir)

    try:
        reader = PdfReader(str(inputs.file))
    except Exception as e:
        raise PDFReadError(f"Cannot read '{inputs.file.name}': {e}")

    if reader.is_encrypted:
        raise PDFReadError(f"'{inputs.file.name}' is password-protected. Decrypt it first.")

    total_pages = len(reader.pages)
    if total_pages == 0:
        raise SplitError("PDF has no pages.")

    if inputs.mode == "range":
        if not inputs.range_str:
            raise SplitError("No page range specified.")
        # validate_page_range returns a list of (start, end) tuples (1-indexed, inclusive)
        ranges = validate_page_range(inputs.range_str, total_pages)
        output_paths = _split_by_ranges(reader, ranges, inputs.file, inputs.output_dir, progress_cb)
    else:
        if not inputs.every_n or inputs.every_n < 1:
            raise SplitError("Invalid 'every N pages' value.")
        output_paths = _split_every_n(reader, inputs.every_n, inputs.file, inputs.output_dir, progress_cb)

    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        output_paths=output_paths,
        pages_count=total_pages,
        message=f"Split into {len(output_paths)} files.",
    )


def _split_by_ranges(
    reader: PdfReader,
    ranges: list,
    source: Path,
    out_dir: Path,
    progress_cb: Callable,
) -> list:
    """Write one output file per (start, end) range tuple.

    Range values are 1-indexed and inclusive, matching how users think about
    page numbers. We convert to 0-indexed slices when accessing reader.pages.
    """
    output_paths = []
    total = len(ranges)
    for i, (start, end) in enumerate(ranges):
        writer = PdfWriter()
        for page_num in range(start - 1, end):  # convert from 1-indexed to 0-indexed
            writer.add_page(reader.pages[page_num])
        filename = f"{source.stem}_p{start:04d}-p{end:04d}.pdf"
        out_path = out_dir / filename
        with open(out_path, "wb") as f:
            writer.write(f)
        output_paths.append(out_path)
        progress_cb(int((i + 1) / total * 95), f"Written {filename}")
    return output_paths


def _split_every_n(
    reader: PdfReader,
    n: int,
    source: Path,
    out_dir: Path,
    progress_cb: Callable,
) -> list:
    """Divide the document into sequential chunks of n pages each.

    The last chunk may be smaller than n if the page count is not evenly
    divisible — this is intentional and expected.
    """
    total_pages = len(reader.pages)
    # Build 0-indexed (start, end) pairs covering the whole document
    ranges = []
    for start in range(0, total_pages, n):
        end = min(start + n, total_pages)
        ranges.append((start, end))

    output_paths = []
    for i, (start, end) in enumerate(ranges):
        writer = PdfWriter()
        for page_num in range(start, end):
            writer.add_page(reader.pages[page_num])
        # Use 1-indexed page numbers in the filename for user-facing clarity
        filename = f"{source.stem}_p{start+1:04d}-p{end:04d}.pdf"
        out_path = out_dir / filename
        with open(out_path, "wb") as f:
            writer.write(f)
        output_paths.append(out_path)
        progress_cb(int((i + 1) / len(ranges) * 95), f"Written {filename}")
    return output_paths
