"""
PDF watermarking — text and image overlays.

Watermarks are generated as single-page PDF buffers using reportlab's canvas,
then merged into each document page using pypdf's `merge_page()`. Because the
watermark is rendered into the PDF coordinate space (points, not pixels), it
scales correctly with the page dimensions regardless of page size.

Position is specified symbolically via POSITION_MAP, which maps a key like
"top_right" to (x_fraction, y_fraction, rotation_angle). The "diagonal" key
rotates the text 45° for the classic draft/confidential look.

For image watermarks, opacity is applied by directly manipulating the alpha
channel before rendering so the result is compatible with any PDF viewer
without relying on PDF transparency groups.
"""

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal, Optional

from PIL import Image
from pypdf import PdfReader, PdfWriter, Transformation
from reportlab.lib.colors import Color
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from . import OperationResult
from utils.exceptions import WatermarkError, PDFReadError
from utils.validators import validate_pdf_file, validate_output_path

# Each entry maps a position name to (x_fraction, y_fraction, rotation_degrees).
# Fractions are in page-relative coordinates where (0,0) is bottom-left and
# (1,1) is top-right, following reportlab's coordinate system.
POSITION_MAP = {
    "top_left":      (0.15, 0.85, 0),
    "top_center":    (0.50, 0.85, 0),
    "top_right":     (0.85, 0.85, 0),
    "middle_left":   (0.15, 0.50, 0),
    "center":        (0.50, 0.50, 0),
    "middle_right":  (0.85, 0.50, 0),
    "bottom_left":   (0.15, 0.15, 0),
    "bottom_center": (0.50, 0.15, 0),
    "bottom_right":  (0.85, 0.15, 0),
    "diagonal":      (0.50, 0.50, 45),
}


@dataclass
class WatermarkInput:
    """Parameters for a watermark operation.

    For text mode, set `text`, `font_name`, `font_size`, `color_hex`, `opacity`,
    and `position`. For image mode, set `image_path`, `image_scale`, and
    `image_opacity`. The `mode` field selects which set of parameters is used.
    """
    file: Path
    output: Path
    mode: Literal["text", "image"]
    text: str = ""
    font_name: str = "Helvetica"
    font_size: int = 48
    color_hex: str = "#808080"
    opacity: float = 0.3
    position: str = "center"
    image_path: Optional[Path] = None
    image_scale: float = 0.4   # fraction of page width
    image_opacity: float = 0.3


def add_watermark(inputs: WatermarkInput, progress_cb: Callable) -> OperationResult:
    """Overlay a watermark on every page of the PDF.

    A fresh watermark buffer is generated per page to accommodate documents
    with mixed page dimensions (e.g. portrait and landscape in the same file).

    Raises:
        WatermarkError: if the image file is missing or writing fails.
        PDFReadError: if the source file is unreadable or encrypted.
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

    total = len(reader.pages)
    # Clone so each page belongs to the writer before it is modified
    # (pypdf 7 drops support for editing reader-owned pages).
    writer = PdfWriter(clone_from=reader)

    if inputs.mode != "text" and (not inputs.image_path or not Path(inputs.image_path).exists()):
        raise WatermarkError("Watermark image not found.")

    for i, page in enumerate(writer.pages):
        # Normalise rotation and use the visible (crop) box, whose origin may
        # be offset from (0, 0) — otherwise the mark can land off-page.
        page.transfer_rotation_to_content()
        box = page.cropbox
        x0, y0 = float(box.left), float(box.bottom)
        w, h = float(box.width), float(box.height)

        if inputs.mode == "text":
            wm_buf = _create_text_watermark(
                inputs.text, inputs.font_name, inputs.font_size,
                inputs.color_hex, inputs.opacity, inputs.position, w, h
            )
        else:
            wm_buf = _create_image_watermark(
                inputs.image_path, inputs.image_opacity,
                inputs.image_scale, inputs.position, w, h
            )

        # Merge the watermark layer into the existing page content
        wm_reader = PdfReader(wm_buf)
        page.merge_transformed_page(wm_reader.pages[0], Transformation().translate(x0, y0))
        progress_cb(int((i + 1) / total * 90), f"Page {i + 1}/{total}")

    progress_cb(94, "Writing output...")
    try:
        with open(inputs.output, "wb") as f:
            writer.write(f)
    except OSError as e:
        raise WatermarkError(f"Cannot write output: {e}")

    size = inputs.output.stat().st_size
    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        output_path=inputs.output,
        pages_count=total,
        file_size_after=size,
        message=f"Watermark applied to {total} pages.",
    )


def _hex_to_rgb(hex_color: str) -> tuple:
    """Convert a '#rrggbb' string to a (r, g, b) float tuple in [0, 1]."""
    hex_color = hex_color.lstrip("#")
    return tuple(int(hex_color[i:i+2], 16) / 255 for i in (0, 2, 4))


def _create_text_watermark(
    text: str, font_name: str, font_size: int,
    color_hex: str, opacity: float, position: str,
    page_w: float, page_h: float,
) -> io.BytesIO:
    """Render a single-page PDF buffer containing only the text watermark.

    The canvas coordinate origin is bottom-left, so position fractions are
    multiplied by the page dimensions to get absolute point coordinates.
    If the requested font is not available in reportlab's registry, we fall
    back to Helvetica silently rather than crashing.
    """
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(page_w, page_h))
    r, g, b = _hex_to_rgb(color_hex)
    c.setFillColor(Color(r, g, b, alpha=opacity))

    try:
        c.setFont(font_name, font_size)
    except Exception:
        c.setFont("Helvetica", font_size)  # safe fallback

    xf, yf, angle = POSITION_MAP.get(position, (0.5, 0.5, 0))
    x, y = page_w * xf, page_h * yf

    c.saveState()
    c.translate(x, y)
    c.rotate(angle)
    c.drawCentredString(0, 0, text)
    c.restoreState()
    c.save()
    buf.seek(0)
    return buf


def _create_image_watermark(
    image_path: Path, opacity: float, scale: float,
    position: str, page_w: float, page_h: float,
) -> io.BytesIO:
    """Render a single-page PDF buffer containing only the image watermark.

    Opacity is applied by scaling the alpha channel of the source image before
    it is handed to reportlab. This avoids relying on PDF transparency group
    support, which varies across viewers.
    """
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(page_w, page_h))

    img = Image.open(str(image_path)).convert("RGBA")

    # Scale the alpha channel by the requested opacity factor
    r, g, b, a = img.split()
    a = a.point(lambda x: int(x * opacity))
    img = Image.merge("RGBA", (r, g, b, a))

    # Target width is `scale` fraction of page width; height preserves aspect ratio
    wm_w = page_w * scale
    wm_h = img.height * (wm_w / img.width)

    xf, yf, angle = POSITION_MAP.get(position, (0.5, 0.5, 0))
    x = page_w * xf - wm_w / 2
    y = page_h * yf - wm_h / 2

    # Write the modified image to a temporary in-memory buffer so reportlab can read it
    tmp_buf = io.BytesIO()
    img.save(tmp_buf, "PNG")
    tmp_buf.seek(0)

    c.saveState()
    c.translate(x + wm_w / 2, y + wm_h / 2)
    c.rotate(angle)
    c.drawImage(ImageReader(tmp_buf), -wm_w / 2, -wm_h / 2, wm_w, wm_h, mask="auto")
    c.restoreState()
    c.save()
    buf.seek(0)
    return buf
