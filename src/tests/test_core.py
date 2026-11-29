"""
Regression tests for the core PDF operations.

Each test builds its own small PDFs in a temp directory, so the suite needs no
fixture files. Run from the project root:

    python3 -m pytest tests -q
"""

import sys
from pathlib import Path

import pikepdf
import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.exceptions import OperationCancelled, FileValidationError  # noqa: E402


def noop(pct, msg):
    pass


@pytest.fixture
def sample_pdf(tmp_path) -> Path:
    """3-page PDF with text, a large noisy image and docinfo metadata."""
    img_path = tmp_path / "noise.png"
    Image.effect_noise((800, 800), 40).convert("RGB").save(img_path)
    path = tmp_path / "sample.pdf"
    c = canvas.Canvas(str(path))
    c.setTitle("Secret Title")
    c.setAuthor("Jane Doe")
    c.setSubject("Subj")
    c.setKeywords("kw")
    for i in range(3):
        c.drawString(100, 700, f"Page {i + 1}: mail bob@example.com on May 12, 2024. Total 5, 2024.")
        c.drawImage(str(img_path), 50, 50, 400, 400)
        c.showPage()
    c.save()
    return path


def _rendered_text(path: Path, page: int = 0) -> str:
    return PdfReader(str(path)).pages[page].extract_text() or ""


# ── Compress ───────────────────────────────────────────────────────────

def test_compress_actually_recompresses_images(sample_pdf, tmp_path):
    from core.pdf_compress import compress_pdf, CompressInput
    out = tmp_path / "c.pdf"
    compress_pdf(CompressInput(sample_pdf, out, level=1), noop)
    with pikepdf.open(out) as pdf:
        img = next(iter(pdf.pages[0].images.values()))
        assert img.get("/Filter") == pikepdf.Name.DCTDecode
    assert out.stat().st_size < sample_pdf.stat().st_size * 0.6
    assert len(PdfReader(str(out)).pages) == 3


def test_compress_lossless_keeps_images(sample_pdf, tmp_path):
    from core.pdf_compress import compress_pdf, CompressInput
    out = tmp_path / "c5.pdf"
    compress_pdf(CompressInput(sample_pdf, out, level=5), noop)
    with pikepdf.open(out) as pdf:
        img = next(iter(pdf.pages[0].images.values()))
        assert img.get("/Filter") != pikepdf.Name.DCTDecode


def test_compress_propagates_cancellation(sample_pdf, tmp_path):
    from core.pdf_compress import compress_pdf, CompressInput

    def cancel_midway(pct, msg):
        if pct >= 20:
            raise OperationCancelled("cancelled")

    with pytest.raises(OperationCancelled):
        compress_pdf(CompressInput(sample_pdf, tmp_path / "x.pdf", level=2), cancel_midway)


# ── Analyzer ───────────────────────────────────────────────────────────

def test_analyze_user_password_pdf_does_not_crash(sample_pdf, tmp_path):
    from core.pdf_analyzer import analyze_pdf, AnalyzerInput
    enc = tmp_path / "enc.pdf"
    with pikepdf.open(sample_pdf) as pdf:
        pdf.save(enc, encryption=pikepdf.Encryption(owner="o", user="u"))
    result = analyze_pdf(AnalyzerInput(enc), noop)
    assert result.extra["metadata"].is_encrypted
    assert result.extra.get("locked")


def test_analyze_owner_only_pdf_reads_text(sample_pdf, tmp_path):
    from core.pdf_analyzer import analyze_pdf, AnalyzerInput
    enc = tmp_path / "owner.pdf"
    with pikepdf.open(sample_pdf) as pdf:
        pdf.save(enc, encryption=pikepdf.Encryption(owner="o", user=""))
    meta = analyze_pdf(AnalyzerInput(enc), noop).extra["metadata"]
    assert meta.is_encrypted and meta.has_text and meta.page_count == 3


def test_clean_metadata_removes_xmp_and_docinfo(sample_pdf, tmp_path):
    from core.pdf_analyzer import clean_metadata, CleanMetadataInput
    src = tmp_path / "meta.pdf"
    with pikepdf.open(sample_pdf) as pdf:
        with pdf.open_metadata(set_pikepdf_as_editor=False) as m:
            m["dc:title"] = "XMP Title"
            m["pdf:Producer"] = "SecretProducer"
        pdf.save(src)
    out = tmp_path / "clean.pdf"
    clean_metadata(CleanMetadataInput(src, out, clear_producer=True, clear_dates=True), noop)
    with pikepdf.open(out) as pdf:
        xmp = pdf.open_metadata()
        assert "dc:title" not in xmp
        assert "pdf:Producer" not in xmp
        assert "xmp:MetadataDate" not in xmp
        for key in ("/Title", "/Author", "/Producer", "/CreationDate", "/ModDate"):
            assert key not in pdf.docinfo


# ── Security ───────────────────────────────────────────────────────────

def test_encrypt_disallow_modify_blocks_all_modification(sample_pdf, tmp_path):
    from core.pdf_security import process_security, SecurityInput
    out = tmp_path / "s.pdf"
    process_security(SecurityInput(sample_pdf, out, "encrypt", user_password="u", allow_modify=False), noop)
    with pikepdf.open(out, password="u") as pdf:
        assert pdf.allow.modify_other is False
        assert pdf.allow.modify_assembly is False


def test_encrypt_decrypt_roundtrip(sample_pdf, tmp_path):
    from core.pdf_security import process_security, SecurityInput
    from utils.exceptions import SecurityError
    enc, dec = tmp_path / "e.pdf", tmp_path / "d.pdf"
    process_security(SecurityInput(sample_pdf, enc, "encrypt", user_password="pw"), noop)
    with pytest.raises(SecurityError):
        process_security(SecurityInput(enc, dec, "decrypt", user_password="wrong"), noop)
    process_security(SecurityInput(enc, dec, "decrypt", user_password="pw"), noop)
    assert not PdfReader(str(dec)).is_encrypted


# ── Overlays on offset / rotated pages ─────────────────────────────────

@pytest.fixture
def offset_pdf(sample_pdf, tmp_path) -> Path:
    """Pages whose media box does not start at (0, 0), plus one rotated page."""
    w = PdfWriter()
    w.append(str(sample_pdf))
    for page in w.pages:
        page.mediabox.lower_left = (100, 100)
        page.mediabox.upper_right = (500, 600)
    w.pages[1].rotate(90)
    path = tmp_path / "offset.pdf"
    w.write(str(path))
    return path


def _text_in_box(path: Path, needle: str, page_idx: int) -> bool:
    """True if `needle` is drawn inside the page's visible box."""
    page = PdfReader(str(path)).pages[page_idx]
    box = page.cropbox
    hits = []

    def visitor(text, cm, tm, font_dict, font_size):
        if needle in text:
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            hits.append((x, y))

    page.extract_text(visitor_text=visitor)
    return any(
        float(box.left) <= x <= float(box.right) and float(box.bottom) <= y <= float(box.top)
        for x, y in hits
    )


def test_page_numbers_land_inside_offset_page(offset_pdf, tmp_path):
    from core.pdf_page_numbers import add_page_numbers, PageNumberInput
    out = tmp_path / "n.pdf"
    add_page_numbers(PageNumberInput(offset_pdf, out, fmt="Page n"), noop)
    assert _text_in_box(out, "Page 1", 0)
    assert _text_in_box(out, "Page 2", 1)


def test_watermark_lands_inside_offset_page(offset_pdf, tmp_path):
    from core.pdf_watermark import add_watermark, WatermarkInput
    out = tmp_path / "w.pdf"
    add_watermark(WatermarkInput(offset_pdf, out, "text", text="DRAFTMARK"), noop)
    assert _text_in_box(out, "DRAFTMARK", 0)


def test_watermark_missing_image_fails_fast(sample_pdf, tmp_path):
    from core.pdf_watermark import add_watermark, WatermarkInput
    from utils.exceptions import WatermarkError
    with pytest.raises(WatermarkError):
        add_watermark(WatermarkInput(sample_pdf, tmp_path / "w.pdf", "image",
                                     image_path=tmp_path / "nope.png"), noop)


# ── Regex ──────────────────────────────────────────────────────────────

def test_regex_dates_require_month_names(sample_pdf):
    from core.pdf_regex_extract import extract_patterns, RegexExtractionInput
    matches = extract_patterns(RegexExtractionInput(sample_pdf, ["Dates", "Emails"]), noop).extra["matches"]
    dates = {m.value for m in matches if m.pattern_name == "Dates"}
    assert "May 12, 2024" in dates
    assert not any("Total" in d for d in dates)
    assert any(m.value == "bob@example.com" for m in matches)


# ── Edit / split / merge ───────────────────────────────────────────────

def test_edit_reorder_rotate_delete(sample_pdf, tmp_path):
    from core.pdf_edit import apply_edits, EditInput, ReorderOp, RotateOp
    out = tmp_path / "e.pdf"
    ops = [ReorderOp([2, 0]), RotateOp([0], 90)]   # page 2 (index 1) deleted by omission
    r = apply_edits(EditInput(sample_pdf, out, ops), noop)
    reader = PdfReader(str(out))
    assert len(reader.pages) == 2
    assert "Page 3" in reader.pages[0].extract_text()
    assert reader.pages[1].rotation == 90
    assert "1 deleted" in r.message


def test_split_and_merge_roundtrip(sample_pdf, tmp_path):
    from core.pdf_split import split_pdf, SplitInput
    from core.pdf_merge import merge_pdfs, MergeInput
    parts = split_pdf(SplitInput(sample_pdf, tmp_path, "every_n", every_n=1), noop).output_paths
    assert len(parts) == 3
    merged = tmp_path / "m.pdf"
    merge_pdfs(MergeInput(list(reversed(parts)), merged), noop)
    assert "Page 3" in _rendered_text(merged, 0)


def test_page_range_validation():
    from utils.validators import validate_page_range
    assert validate_page_range("1-3, 5", 5) == [(1, 3), (5, 5)]
    with pytest.raises(FileValidationError):
        validate_page_range("4-2", 5)
    with pytest.raises(FileValidationError):
        validate_page_range("1-9", 5)


# ── Batch ──────────────────────────────────────────────────────────────

def test_batch_cancel_stops_whole_batch(sample_pdf, tmp_path):
    from core.pdf_batch import run_batch, BatchInput, BatchTask
    calls = {"n": 0}

    def cb(pct, msg):
        calls["n"] += 1
        if calls["n"] == 3:  # inside the first task
            raise OperationCancelled("cancelled")

    tasks = [BatchTask(sample_pdf, "compress", {"level": 3}, tmp_path) for _ in range(3)]
    with pytest.raises(OperationCancelled):
        run_batch(BatchInput(tasks), cb)
    assert tasks[0].status == "cancelled"
    assert all(t.status == "pending" for t in tasks[1:])


def test_batch_same_stem_outputs_do_not_collide(sample_pdf, tmp_path):
    from core.pdf_batch import run_batch, BatchInput, BatchTask
    other_dir = tmp_path / "other"
    other_dir.mkdir()
    twin = other_dir / sample_pdf.name
    twin.write_bytes(sample_pdf.read_bytes())
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    tasks = [BatchTask(p, "extract_text", {}, out_dir) for p in (sample_pdf, twin)]
    r = run_batch(BatchInput(tasks), noop)
    outs = {res.output_path for res in r.extra["task_results"]}
    assert len(outs) == 2
