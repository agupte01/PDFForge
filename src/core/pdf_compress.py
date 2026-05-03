"""
PDF compression operation.

Uses pikepdf's stream rewriting capabilities to reduce file size without
re-encoding the document structure. For levels 1–4 it additionally
recompresses embedded images using Pillow at a quality level matched to the
chosen preset. Level 5 skips image recompression entirely and only applies
lossless stream optimisation — useful when visual quality must be preserved.

Compression levels map to the following named presets (borrowing Ghostscript's
conventional terminology):

    1  Screen     — JPEG quality 25, smallest possible output
    2  Ebook      — JPEG quality 45, readable on screen
    3  Standard   — JPEG quality 65, good general-purpose balance (default)
    4  Prepress   — JPEG quality 82, near-original quality
    5  Lossless   — no image recompression, stream optimisation only
"""

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pikepdf
from PIL import Image

from . import OperationResult
from utils.exceptions import CompressError
from utils.validators import validate_pdf_file, validate_output_path

# Mapping from integer compression level to JPEG quality percentage
QUALITY_MAP = {1: 25, 2: 45, 3: 65, 4: 82, 5: 95}
LEVEL_NAMES = {1: "Screen", 2: "Ebook", 3: "Standard", 4: "Prepress", 5: "Lossless"}


@dataclass
class CompressInput:
    """Parameters for a compression run.

    `level` is clamped to [1, 5] inside the function, so callers do not need
    to guard against out-of-range values themselves.
    """
    file: Path
    output: Path
    level: int = 3  # 1 = smallest / most aggressive, 5 = best quality / lossless


def compress_pdf(inputs: CompressInput, progress_cb: Callable) -> OperationResult:
    """Compress a PDF and report the size reduction as a percentage.

    The function always writes an output file even if no size reduction was
    achieved — some already-optimised PDFs may not shrink further, and that is
    not treated as an error.

    Raises:
        CompressError: if the PDF is encrypted or any pikepdf call fails.
        FileValidationError: if path validation fails.
    """
    validate_pdf_file(inputs.file)
    validate_output_path(inputs.output)

    size_before = inputs.file.stat().st_size
    level = max(1, min(5, inputs.level))  # clamp defensively

    progress_cb(5, "Opening PDF...")
    try:
        with pikepdf.open(str(inputs.file)) as pdf:
            if level < 5:
                progress_cb(20, "Recompressing images...")
                _recompress_images(pdf, QUALITY_MAP[level], progress_cb)

            progress_cb(82, "Writing compressed PDF...")
            pdf.save(
                str(inputs.output),
                compress_streams=True,
                object_stream_mode=pikepdf.ObjectStreamMode.generate,
                recompress_flate=True,
            )
    except pikepdf.PasswordError:
        raise CompressError("PDF is password-protected. Decrypt it first.")
    except Exception as e:
        raise CompressError(f"Compression failed: {e}")

    size_after = inputs.output.stat().st_size
    # Clamp to 0 — if the file grew slightly we report 0% savings rather than a
    # confusing negative percentage.
    savings_pct = max(0, int((1 - size_after / size_before) * 100))
    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        output_path=inputs.output,
        file_size_before=size_before,
        file_size_after=size_after,
        message=f"Reduced by {savings_pct}% ({_fmt(size_before)} → {_fmt(size_after)})",
    )


def _recompress_images(pdf: pikepdf.Pdf, quality: int, progress_cb: Callable) -> None:
    """Iterate over every image in every page and re-encode as JPEG at `quality`.

    Images that can't be decoded (e.g. soft masks, indexed colour spaces)
    are silently skipped — the rest of the document is still processed.
    Progress is reported per page across the 20–80% range, leaving room
    below and above for the open/write steps.
    """
    total_pages = len(pdf.pages)
    for page_num, page in enumerate(pdf.pages):
        try:
            images = page.images
            for name in list(images.keys()):
                raw = images[name]
                try:
                    pil_img = raw.as_pil_image()
                    buf = io.BytesIO()
                    # Convert to RGB before JPEG encoding — JPEG doesn't support alpha.
                    pil_img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True)
                    buf.seek(0)
                    raw.write(buf.read(), filter=pikepdf.Name("/DCTDecode"))
                except Exception:
                    # This image can't be recompressed; leave it as-is and move on.
                    pass
        except Exception:
            pass  # Page has no processable images
        pct = 20 + int((page_num + 1) / total_pages * 60)
        progress_cb(pct, f"Page {page_num + 1}/{total_pages}")


def _fmt(size: int) -> str:
    """Format a byte count as a human-readable string (e.g. '2.3 MB')."""
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"
