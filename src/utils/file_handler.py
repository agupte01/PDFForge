"""
File I/O helpers and dialog wrappers.

This module sits at the boundary between core (no Qt) and UI (Qt everywhere).
It contains two kinds of functions:

  Filesystem utilities — temp directory management, size formatting, output
                         name generation. These have no Qt imports and can be
                         called freely from core or UI code.

  Dialog wrappers — thin wrappers around QFileDialog that return typed Path
                    objects instead of raw strings. Views call these rather
                    than instantiating QFileDialog directly so the dialog
                    configuration is consistent across the whole app.

The temp directory is created lazily on first use and registered with atexit
for cleanup, so it is always removed when the process exits cleanly. Each
operation that needs scratch space calls make_operation_temp_dir() to get its
own UUID-named subdirectory, avoiding conflicts between concurrent operations.
"""

import atexit
import shutil
import tempfile
from pathlib import Path
from typing import Optional
from uuid import uuid4

_app_temp_dir: Optional[Path] = None


def get_app_temp_dir() -> Path:
    """Return the shared application temp directory, creating it if necessary.

    The directory is registered with atexit so it is deleted when the app
    exits cleanly. Operations that need intermediate scratch files should use
    make_operation_temp_dir() for isolation.
    """
    global _app_temp_dir
    if _app_temp_dir is None:
        _app_temp_dir = Path(tempfile.mkdtemp(prefix="pdfforge_"))
        atexit.register(cleanup_on_exit)
    return _app_temp_dir


def make_operation_temp_dir() -> Path:
    """Create and return a fresh subdirectory inside the app temp dir.

    Each call produces a unique directory so multiple operations running
    in sequence (e.g. in batch mode) don't clobber each other's scratch files.
    """
    op_dir = get_app_temp_dir() / f"op_{uuid4().hex[:8]}"
    op_dir.mkdir(parents=True, exist_ok=True)
    return op_dir


def cleanup_on_exit() -> None:
    """Remove the entire app temp directory tree on process exit.

    Registered with atexit by get_app_temp_dir(). Uses ignore_errors=True
    so a partially-deleted tree (e.g. from a crash mid-operation) doesn't
    prevent the cleanup from completing.
    """
    global _app_temp_dir
    if _app_temp_dir and _app_temp_dir.exists():
        shutil.rmtree(_app_temp_dir, ignore_errors=True)


def get_file_size_str(path: Path) -> str:
    """Return a human-readable file size string for `path` (e.g. "2.3 MB")."""
    size = path.stat().st_size
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def auto_name_output(input_path: Path, suffix: str) -> Path:
    """Generate an output path alongside the input with a descriptive suffix.

    For example, auto_name_output(Path("report.pdf"), "merged") returns
    Path("report_merged.pdf") in the same directory.
    """
    stem = input_path.stem
    return input_path.parent / f"{stem}_{suffix}{input_path.suffix}"


def set_auto_output(field, suggested) -> None:
    """Fill an output-path QLineEdit with a suggestion for the newly loaded file.

    The field is overwritten only if it is empty or still holds the previous
    automatic suggestion — a path the user typed or browsed to is kept. This
    prevents the output of file B silently being named after file A.
    """
    suggested = str(suggested)
    current = field.text().strip()
    if not current or current == field.property("auto_output"):
        field.setText(suggested)
    field.setProperty("auto_output", suggested)


def get_open_pdf_paths(parent=None, multiple: bool = False) -> list[Path]:
    """Show a file open dialog filtered to PDF files.

    Returns a list of selected paths, or an empty list if the user cancelled.
    When multiple is False, the list contains at most one entry.
    """
    from PyQt6.QtWidgets import QFileDialog
    if multiple:
        paths, _ = QFileDialog.getOpenFileNames(
            parent, "Select PDF Files", "", "PDF Files (*.pdf)"
        )
    else:
        path, _ = QFileDialog.getOpenFileName(
            parent, "Select PDF File", "", "PDF Files (*.pdf)"
        )
        paths = [path] if path else []
    return [Path(p) for p in paths if p]


def get_save_pdf_path(parent=None, suggested_name: str = "output.pdf") -> Optional[Path]:
    """Show a save dialog for a PDF file.

    Returns the chosen Path, or None if the user cancelled.
    """
    from PyQt6.QtWidgets import QFileDialog
    path, _ = QFileDialog.getSaveFileName(
        parent, "Save PDF As", suggested_name, "PDF Files (*.pdf)"
    )
    return Path(path) if path else None


def get_open_image_paths(parent=None) -> list[Path]:
    """Show a file open dialog filtered to common image formats.

    Returns a list of selected paths (may be empty if cancelled).
    """
    from PyQt6.QtWidgets import QFileDialog
    paths, _ = QFileDialog.getOpenFileNames(
        parent,
        "Select Image Files",
        "",
        "Images (*.png *.jpg *.jpeg *.bmp *.tiff *.tif *.webp)",
    )
    return [Path(p) for p in paths if p]


def get_save_directory(parent=None) -> Optional[Path]:
    """Show a directory picker dialog.

    Returns the chosen directory as a Path, or None if cancelled.
    """
    from PyQt6.QtWidgets import QFileDialog
    path = QFileDialog.getExistingDirectory(parent, "Select Output Directory")
    return Path(path) if path else None
