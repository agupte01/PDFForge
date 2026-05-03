"""
PDF ↔ image conversion.

Two directions are supported and dispatched through a single `convert_pdf`
entry point based on `ConvertInput.mode`:

  pdf_to_images — rasterises each PDF page to a separate image file.
                  Uses pdf2image (which wraps the poppler library) for accurate
                  rendering. Supports PNG, JPEG, and TIFF output.

  images_to_pdf — packs a list of image files into a single PDF, one image per
                  page. Uses reportlab's canvas for PDF generation and Pillow for
                  image loading. Aspect ratio is always preserved — images are
                  letterboxed within the target page size rather than stretched.

The page_size "Auto" option sizes each page to match the image's natural pixel
dimensions converted to points at 96 DPI (the conventional screen resolution),
which is handy when preserving the original image dimensions matters more than
having a standard paper size.
"""

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal, Optional

from PIL import Image
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from . import OperationResult
from utils.exceptions import ConvertError, DependencyError
from utils.validators import validate_pdf_file, validate_image_file, validate_output_dir, validate_output_path

PAGE_SIZES = {"A4": A4, "Letter": LETTER}


@dataclass
class ConvertInput:
    """Parameters for either conversion direction.

    For pdf_to_images: set `file`, `output_dir`, `format`, and `dpi`.
    For images_to_pdf: set `files`, `output`, and `page_size`.
    The unused fields for each mode are simply ignored.
    """
    mode: Literal["pdf_to_images", "images_to_pdf"]
    file: Optional[Path] = None               # source PDF for pdf_to_images
    files: list = field(default_factory=list) # source images for images_to_pdf
    output_dir: Optional[Path] = None         # destination for pdf_to_images
    output: Optional[Path] = None             # destination for images_to_pdf
    format: str = "PNG"                       # PNG | JPEG | TIFF
    dpi: int = 150                            # render resolution for pdf_to_images
    page_size: str = "A4"                     # A4 | Letter | Auto


def convert_pdf(inputs: ConvertInput, progress_cb: Callable) -> OperationResult:
    """Dispatch to the appropriate conversion function based on mode."""
    if inputs.mode == "pdf_to_images":
        return _pdf_to_images(inputs, progress_cb)
    else:
        return _images_to_pdf(inputs, progress_cb)


def _pdf_to_images(inputs: ConvertInput, progress_cb: Callable) -> OperationResult:
    """Rasterise each page of a PDF to an image file.

    Output filenames follow the pattern '<stem>_page_0001.png' so they sort
    correctly and can be easily reassembled later.

    Raises:
        DependencyError: if pdf2image or poppler is not available.
        ConvertError: if rendering fails or produces no output.
    """
    validate_pdf_file(inputs.file)
    validate_output_dir(inputs.output_dir)

    progress_cb(5, "Converting pages to images...")

    try:
        from pdf2image import convert_from_path
    except ImportError:
        raise DependencyError(
            "pdf2image is not installed. Run: pip install pdf2image\n"
            "Also requires poppler: brew install poppler (macOS) or apt install poppler-utils (Linux)"
        )

    try:
        images = convert_from_path(str(inputs.file), dpi=inputs.dpi)
    except Exception as e:
        raise ConvertError(f"Failed to convert PDF: {e}")

    if not images:
        raise ConvertError("No pages were converted.")

    output_paths = []
    fmt = inputs.format.upper()
    # Normalise the format string for Pillow's save() method
    pil_format = "JPEG" if fmt == "JPG" else fmt
    ext = "jpg" if fmt == "JPEG" else fmt.lower()

    for i, img in enumerate(images):
        out_name = f"{inputs.file.stem}_page_{i + 1:04d}.{ext}"
        out_path = inputs.output_dir / out_name
        img.save(str(out_path), pil_format)
        output_paths.append(out_path)
        progress_cb(int((i + 1) / len(images) * 95), f"Page {i + 1}/{len(images)}")

    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        output_paths=output_paths,
        pages_count=len(images),
        message=f"Exported {len(images)} pages as {fmt} images.",
    )


def _images_to_pdf(inputs: ConvertInput, progress_cb: Callable) -> OperationResult:
    """Pack multiple images into a single PDF, one per page.

    Each image is scaled to fill its target page while preserving aspect ratio.
    When the image is wider than the page it is scaled to the page width; when
    it is taller it is scaled to the page height. The shorter dimension is then
    centred with equal margins on both sides.

    Raises:
        ConvertError: if no images are provided or if PDF creation fails.
    """
    if not inputs.files:
        raise ConvertError("No image files provided.")
    validate_output_path(inputs.output)

    for path in inputs.files:
        validate_image_file(Path(path))

    page_size = PAGE_SIZES.get(inputs.page_size, A4)
    progress_cb(5, "Creating PDF...")

    try:
        c = None
        for i, img_path in enumerate(inputs.files):
            img_path = Path(img_path)
            img = Image.open(str(img_path))
            img_w, img_h = img.size

            if inputs.page_size == "Auto":
                # Convert pixels to PDF points. 1 pt = 1/72 inch; at 96 DPI,
                # 1 pixel ≈ 0.75 pt.
                w_pt = img_w * 72 / 96
                h_pt = img_h * 72 / 96
            else:
                w_pt, h_pt = page_size

            # Create the canvas on the first image; update page size on subsequent ones.
            if c is None:
                c = canvas.Canvas(str(inputs.output), pagesize=(w_pt, h_pt))
            else:
                c.setPageSize((w_pt, h_pt))

            # Determine how to fit the image inside the page while preserving aspect ratio.
            img_aspect = img_w / img_h
            page_aspect = w_pt / h_pt
            if img_aspect > page_aspect:
                # Image is wider than the page — constrain by width
                draw_w = w_pt
                draw_h = w_pt / img_aspect
                x_offset = 0
                y_offset = (h_pt - draw_h) / 2
            else:
                # Image is taller than the page — constrain by height
                draw_h = h_pt
                draw_w = h_pt * img_aspect
                x_offset = (w_pt - draw_w) / 2
                y_offset = 0

            c.drawImage(ImageReader(str(img_path)), x_offset, y_offset, draw_w, draw_h)
            c.showPage()
            progress_cb(int((i + 1) / len(inputs.files) * 95), f"Image {i + 1}/{len(inputs.files)}")

        if c:
            c.save()
        else:
            raise ConvertError("No images were processed.")

    except ConvertError:
        raise
    except Exception as e:
        raise ConvertError(f"Failed to create PDF: {e}")

    size = inputs.output.stat().st_size
    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        output_path=inputs.output,
        pages_count=len(inputs.files),
        file_size_after=size,
        message=f"Created PDF from {len(inputs.files)} images.",
    )
