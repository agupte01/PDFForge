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

from . import OperationResult
from utils.exceptions import CompressError, PDFForgeError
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
    except PDFForgeError:
        raise  # includes OperationCancelled — never re-wrap it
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
    """Re-encode every eligible image XObject as JPEG at `quality`.

    `page.images` yields raw pikepdf stream objects, which must be wrapped in
    pikepdf.PdfImage to be decoded. The re-encoded stream only replaces the
    original when it is actually smaller.

    Skipped (left untouched): stencil masks, 1-bit images, images with a
    /Decode array, images already JPEG-encoded at the same or lower size, and
    anything PIL cannot decode. Each image object is processed once even if
    it is shared across many pages. Progress spans the 20–80% range.
    """
    seen: set = set()
    total_pages = len(pdf.pages) or 1
    for page_num, page in enumerate(pdf.pages):
        try:
            images = _page_images(page)
            names = list(images.keys())
        except Exception:
            names = []
        for name in names:
            try:
                raw = images[name]
                key = raw.objgen
                if key != (0, 0):
                    if key in seen:
                        continue
                    seen.add(key)
                _recompress_one(raw, quality)
            except Exception:
                # This image can't be recompressed; leave it as-is and move on.
                pass
        pct = 20 + int((page_num + 1) / total_pages * 60)
        progress_cb(pct, f"Page {page_num + 1}/{total_pages}")


def _page_images(page):
    """Images on a page, including ones nested in form XObjects when supported.

    pikepdf >= 10 provides get_images() and deprecates the `images` property.
    """
    getter = getattr(page, "get_images", None)
    return getter() if getter is not None else page.images


def _recompress_one(raw: pikepdf.Object, quality: int) -> None:
    """Replace a single image stream with a smaller JPEG encoding if possible."""
    if raw.get("/ImageMask", False) or int(raw.get("/BitsPerComponent", 8)) < 8:
        return
    if "/Decode" in raw:
        return
    pil_img = pikepdf.PdfImage(raw).as_pil_image()
    if pil_img.mode in ("L", "LA"):
        out_mode, colorspace = "L", pikepdf.Name.DeviceGray
    else:
        out_mode, colorspace = "RGB", pikepdf.Name.DeviceRGB
    if pil_img.mode == "CMYK":
        # PDF CMYK JPEGs are commonly stored inverted; converting to RGB avoids
        # viewer-dependent colour inversions.
        pil_img = pil_img.convert("RGB")
    buf = io.BytesIO()
    pil_img.convert(out_mode).save(buf, "JPEG", quality=quality, optimize=True)
    data = buf.getvalue()

    original_len = int(raw.get("/Length", 0)) or len(raw.read_raw_bytes())
    if len(data) >= original_len:
        return  # recompression would not help — keep the original

    raw.write(data, filter=pikepdf.Name.DCTDecode)
    raw.ColorSpace = colorspace
    raw.BitsPerComponent = 8
    if "/DecodeParms" in raw:
        del raw["/DecodeParms"]


def _fmt(size: int) -> str:
    """Format a byte count as a human-readable string (e.g. '2.3 MB')."""
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"
