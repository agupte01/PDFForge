"""
Page number stamping.

Generates a lightweight PDF overlay for each page using reportlab's canvas,
then merges it into the existing page content with pypdf's merge_page(). This
preserves all original content while adding the number on top.

Position is looked up in the POSITIONS table, which maps a symbolic name to
(x_fraction, y_fraction, alignment). The margin parameter controls how far the
number sits from the nearest page edge — the y coordinate is pushed inward from
the top or bottom accordingly.

Three label formats are supported:
  "n"        — bare page number (1, 2, 3, …)
  "Page n"   — prefixed (Page 1, Page 2, …)
  "n / total" — fraction (1 / 12, 2 / 12, …)

The `start_number` field lets users begin numbering from an arbitrary value,
which is useful when this PDF is one section of a larger document.
"""

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from pypdf import PdfReader, PdfWriter, Transformation
from reportlab.lib.colors import HexColor
from reportlab.pdfgen import canvas

from . import OperationResult
from utils.exceptions import PageNumberError, PDFReadError
from utils.validators import validate_pdf_file, validate_output_path

# Maps a position name to (x_fraction, y_fraction, text_alignment).
# x and y fractions are in [0, 1] relative to page width and height.
POSITIONS = {
    "bottom_center": (0.5,  0.0,  "center"),
    "bottom_left":   (0.0,  0.0,  "left"),
    "bottom_right":  (1.0,  0.0,  "right"),
    "top_center":    (0.5,  1.0,  "center"),
    "top_left":      (0.0,  1.0,  "left"),
    "top_right":     (1.0,  1.0,  "right"),
}


@dataclass
class PageNumberInput:
    """Configuration for a page numbering pass."""
    file: Path
    output: Path
    position: str = "bottom_center"
    fmt: str = "n"              # "n" | "Page n" | "n / total"
    start_number: int = 1       # the number assigned to the first stamped page
    font_name: str = "Helvetica"
    font_size: int = 10
    margin: int = 20            # points from the nearest edge
    color_hex: str = "#000000"
    skip_first: bool = False    # useful for title pages or cover sheets


def add_page_numbers(inputs: PageNumberInput, progress_cb: Callable) -> OperationResult:
    """Stamp page numbers onto every page (or all but the first) of a PDF.

    Each page gets its own overlay rendered to the correct page dimensions,
    so mixed-size documents are handled correctly.

    Raises:
        PageNumberError: if writing the output file fails.
        PDFReadError: if the source file is unreadable or encrypted.
        FileValidationError: if path checks fail.
    """
    validate_pdf_file(inputs.file)
    validate_output_path(inputs.output)

    progress_cb(5, "Opening PDF…")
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

    xf, yf, align = POSITIONS.get(inputs.position, (0.5, 0.0, "center"))

    for i, page in enumerate(writer.pages):
        if inputs.skip_first and i == 0:
            # Pass the cover page through without any overlay
            progress_cb(int((i + 1) / total * 90), "Skipping page 1")
            continue

        page_num = inputs.start_number + i
        # Bake any /Rotate into the content so "bottom" means the bottom the
        # reader sees, then place the label inside the visible (crop) box,
        # whose origin is not necessarily (0, 0).
        page.transfer_rotation_to_content()
        x0, y0, w, h = _visible_box(page)

        label = _format_label(inputs.fmt, page_num, total, inputs.start_number)
        overlay = _make_overlay(label, w, h, xf, yf, align, inputs)

        overlay_reader = PdfReader(overlay)
        page.merge_transformed_page(overlay_reader.pages[0], Transformation().translate(x0, y0))
        progress_cb(int((i + 1) / total * 90), f"Page {i + 1}/{total}")

    progress_cb(94, "Writing output…")
    try:
        with open(inputs.output, "wb") as f:
            writer.write(f)
    except OSError as e:
        raise PageNumberError(f"Cannot write output: {e}")

    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        output_path=inputs.output,
        pages_count=total,
        file_size_after=inputs.output.stat().st_size,
        message=f"Added page numbers to {total} pages.",
    )


def _visible_box(page) -> tuple:
    """Return (x0, y0, width, height) of the page's visible area (its crop box)."""
    box = page.cropbox
    return float(box.left), float(box.bottom), float(box.width), float(box.height)


def _format_label(fmt: str, page_num: int, total: int, start: int) -> str:
    """Build the page number label string for a given format template.

    The total in "n / total" format accounts for the start offset so it
    always reflects the last printed number rather than the raw page count.
    """
    actual_total = total + start - 1
    if fmt == "n":
        return str(page_num)
    elif fmt == "Page n":
        return f"Page {page_num}"
    elif fmt == "n / total":
        return f"{page_num} / {actual_total}"
    return str(page_num)


def _make_overlay(
    label: str, w: float, h: float,
    xf: float, yf: float, align: str,
    inputs: PageNumberInput,
) -> io.BytesIO:
    """Render a single-page PDF overlay containing just the page number label.

    The y coordinate is offset inward from the page edge by `inputs.margin`
    points. For bottom positions (yf == 0.0) the offset is added; for top
    positions it is subtracted along with the font size to keep the baseline
    clear of the edge.
    """
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(w, h))

    try:
        c.setFont(inputs.font_name, inputs.font_size)
    except Exception:
        c.setFont("Helvetica", inputs.font_size)  # fall back if font not registered

    try:
        color = HexColor(inputs.color_hex)
    except Exception:
        color = HexColor("#000000")
    c.setFillColor(color)

    m = inputs.margin
    x = w * xf
    # Push text inward from the edge by the margin; for top positions also
    # account for the font ascender height.
    y = (h * yf) + (m if yf == 0.0 else -m - inputs.font_size)

    if align == "center":
        c.drawCentredString(x, y, label)
    elif align == "left":
        c.drawString(m, y, label)
    else:
        c.drawRightString(w - m, y, label)

    c.save()
    buf.seek(0)
    return buf
