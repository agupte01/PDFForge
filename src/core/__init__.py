"""
core — the processing heart of PDFForge.

Every module in this package is intentionally kept free of any PyQt6 imports.
That constraint means the core logic is independently testable with a plain
pytest session, and it can never accidentally block the UI thread by touching
Qt objects from the wrong thread.

All public functions follow the same calling convention:

    result = some_operation(inputs: SomeInput, progress_cb: Callable) -> OperationResult

The caller passes a progress callback that accepts (percentage: int, message: str).
The function reports its own progress incrementally through that callback, which
the worker thread then forwards to the UI via Qt signals.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class OperationResult:
    """Universal return type for every core operation.

    Having a single structured return type makes it straightforward for views
    to display consistent feedback regardless of which tool produced the result.
    The `extra` dict is a flexible escape hatch for operation-specific data
    (e.g. the list of RegexMatch objects from pattern extraction, or per-page
    OCR text) without needing to subclass for every tool.
    """

    success: bool

    # Output location(s). Tools that produce a single file populate output_path;
    # tools that produce multiple files (split, pdf-to-images) populate output_paths.
    output_path: Optional[Path] = None
    output_paths: Optional[list] = None

    pages_count: int = 0
    file_size_before: int = 0  # bytes
    file_size_after: int = 0   # bytes

    # Human-readable summary shown in the UI after the operation completes.
    message: str = ""

    # Set on failure — shown directly to the user, so keep it concise.
    error: Optional[str] = None

    # Full traceback string, available in the detailed error dialog.
    traceback_str: Optional[str] = None

    # Operation-specific extras: OCR page texts, extracted regex matches,
    # metadata objects, batch task summaries, etc.
    extra: dict = field(default_factory=dict)
