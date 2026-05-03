"""
PDF merge operation.

Takes an ordered list of PDF paths and concatenates their pages into a single
output file. The page order follows the order of the input list, so the caller
is responsible for sorting before passing the inputs (the UI's drag-to-reorder
list handles this).

Encrypted PDFs are rejected up front with a clear message rather than letting
pypdf raise an internal error mid-way through the merge.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from pypdf import PdfReader, PdfWriter

from . import OperationResult
from utils.exceptions import MergeError, PDFReadError
from utils.validators import validate_pdf_file, validate_output_path


@dataclass
class MergeInput:
    """All the information needed to perform a merge.

    `files` is treated as an ordered sequence — the resulting PDF will contain
    the pages of each file in exactly this order.
    """
    files: list   # list[Path | str]
    output: Path


def merge_pdfs(inputs: MergeInput, progress_cb: Callable) -> OperationResult:
    """Merge two or more PDFs into a single file.

    Progress is reported per input file as pages are appended to the writer.
    The final 12% of the range is reserved for the write step, which can take
    a noticeable amount of time for large documents.

    Raises:
        MergeError: if fewer than two files are given, or if writing fails.
        PDFReadError: if any file cannot be opened or is password-protected.
        FileValidationError: if any path fails the pre-flight checks.
    """
    if len(inputs.files) < 2:
        raise MergeError("At least 2 PDF files are required to merge.")

    # Validate every input up front so we don't fail halfway through
    # after already loading several large files into memory.
    for path in inputs.files:
        validate_pdf_file(Path(path))
    validate_output_path(inputs.output)

    writer = PdfWriter()
    total = len(inputs.files)

    for i, path in enumerate(inputs.files):
        path = Path(path)
        try:
            reader = PdfReader(str(path))
        except Exception as e:
            raise PDFReadError(f"Cannot read '{path.name}': {e}")

        if reader.is_encrypted:
            raise PDFReadError(f"'{path.name}' is password-protected. Please decrypt it first.")

        for page in reader.pages:
            writer.add_page(page)

        # Reserve the top 12% of the progress bar for the write step below.
        progress_cb(int((i + 1) / total * 88), f"Added {path.name}")

    progress_cb(92, "Writing merged PDF...")
    try:
        with open(inputs.output, "wb") as f:
            writer.write(f)
    except OSError as e:
        raise MergeError(f"Cannot write output: {e}")

    size = inputs.output.stat().st_size
    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        output_path=inputs.output,
        pages_count=len(writer.pages),
        file_size_after=size,
        message=f"Merged {total} files → {inputs.output.name}",
    )
