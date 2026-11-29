"""
End-to-end view tests: load a file into each tool view, press its action,
wait for the background worker, and check the output on disk.

Dialogs are replaced by a recorder so nothing blocks; a test fails if the view
reports an error (critical dialog or error label).
"""

import shutil
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader
from reportlab.pdfgen import canvas

pytest.importorskip("pytestqt")

needs_poppler = pytest.mark.skipif(shutil.which("pdftoppm") is None, reason="poppler not installed")


@pytest.fixture
def dialogs(monkeypatch):
    """Record QMessageBox calls instead of showing modal dialogs."""
    from PyQt6.QtWidgets import QMessageBox
    calls = []

    def recorder(kind, answer=QMessageBox.StandardButton.Ok):
        def _f(parent, title, text, *a, **k):
            calls.append((kind, title, text))
            return answer
        return _f

    monkeypatch.setattr(QMessageBox, "information", recorder("info"))
    monkeypatch.setattr(QMessageBox, "warning", recorder("warning"))
    monkeypatch.setattr(QMessageBox, "critical", recorder("critical"))
    monkeypatch.setattr(QMessageBox, "question", recorder("question", QMessageBox.StandardButton.Yes))
    return calls


@pytest.fixture
def pdf(tmp_path) -> Path:
    path = tmp_path / "doc.pdf"
    c = canvas.Canvas(str(path))
    c.setTitle("Doc Title")
    for i in range(4):
        c.drawString(100, 700, f"Page {i + 1} contact alice@example.com")
        c.showPage()
    c.save()
    return path


@pytest.fixture
def make_view(qtbot):
    from ui.widgets.progress_overlay import ProgressOverlay
    from ui.widgets.settings_panel import SettingsPanel
    from PyQt6.QtWidgets import QWidget

    def _make(cls):
        host = QWidget()
        qtbot.addWidget(host)
        overlay = ProgressOverlay(host)
        view = cls(overlay=overlay, settings_panel=SettingsPanel())
        qtbot.addWidget(view)
        view._test_refs = (host, overlay)   # keep Python wrappers alive for the test
        return view
    return _make


def _wait(qtbot, view, timeout=20000):
    qtbot.waitUntil(lambda: not view._worker_mgr.is_running(), timeout=timeout)


def _assert_no_errors(view, dialogs):
    assert not [d for d in dialogs if d[0] == "critical"], dialogs
    lbl = getattr(view, "_error_lbl", None)
    assert lbl is None or not lbl.text(), lbl.text()


def test_merge_view(qtbot, make_view, dialogs, pdf, tmp_path):
    from ui.merge_view import MergeView
    other = tmp_path / "other.pdf"
    shutil.copy(pdf, other)
    v = make_view(MergeView)
    v._on_files_dropped([pdf, other])
    out = tmp_path / "merged.pdf"
    v._out_field.setText(str(out))
    v._on_merge()
    _wait(qtbot, v)
    _assert_no_errors(v, dialogs)
    assert len(PdfReader(str(out)).pages) == 8


def test_split_view_every_n(qtbot, make_view, dialogs, pdf, tmp_path):
    from ui.split_view import SplitView
    v = make_view(SplitView)
    v._on_file_dropped([pdf])
    out_dir = tmp_path / "parts"
    out_dir.mkdir()
    v._out_field.setText(str(out_dir))
    v._tabs.setCurrentIndex(1)
    v._n_spin.setValue(2)
    v._on_split()
    _wait(qtbot, v)
    _assert_no_errors(v, dialogs)
    assert len(list(out_dir.glob("*.pdf"))) == 2


def test_compress_view_uses_auto_output(qtbot, make_view, dialogs, pdf):
    from ui.compress_view import CompressView
    v = make_view(CompressView)
    v._on_file_dropped([pdf])
    assert v._out_field.text().endswith("doc_compressed.pdf")
    v._on_compress()
    _wait(qtbot, v)
    _assert_no_errors(v, dialogs)
    assert Path(v._out_field.text()).exists()


@needs_poppler
def test_convert_view_both_directions(qtbot, make_view, dialogs, pdf, tmp_path):
    from ui.convert_view import ConvertView
    v = make_view(ConvertView)
    out_dir = tmp_path / "imgs"
    out_dir.mkdir()
    v._on_pdf_dropped([pdf])
    v._pdf_out_dir.setText(str(out_dir))
    v._dpi_spin.setValue(40)
    v._on_convert_p2i()
    _wait(qtbot, v)
    images = sorted(out_dir.iterdir())
    assert len(images) == 4

    v._on_images_dropped(images[:2])
    assert Path(v._img_out_field.text()).is_absolute()
    v._on_convert_i2p()
    _wait(qtbot, v)
    assert not [d for d in dialogs if d[0] == "critical"], dialogs
    assert len(PdfReader(v._img_out_field.text()).pages) == 2


def test_watermark_view(qtbot, make_view, dialogs, pdf):
    from ui.watermark_view import WatermarkView
    v = make_view(WatermarkView)
    v._on_file_dropped([pdf])
    v._text_input.setText("SAMPLEMARK")
    v._on_apply()
    _wait(qtbot, v)
    _assert_no_errors(v, dialogs)
    assert "SAMPLEMARK" in PdfReader(v._out_field.text()).pages[0].extract_text()


def test_page_numbers_view(qtbot, make_view, dialogs, pdf):
    from ui.page_numbers_view import PageNumbersView
    v = make_view(PageNumbersView)
    v._on_file_dropped([pdf])
    v._on_apply()
    _wait(qtbot, v)
    _assert_no_errors(v, dialogs)
    assert len(PdfReader(v._out_field.text()).pages) == 4


def test_security_view_encrypt_then_decrypt(qtbot, make_view, dialogs, pdf):
    from ui.security_view import SecurityView
    v = make_view(SecurityView)
    v._on_file_dropped([pdf])
    v._user_pw._field.setText("pw123")
    v._confirm_pw._field.setText("pw123")
    v._on_action()
    _wait(qtbot, v)
    _assert_no_errors(v, dialogs)
    encrypted = Path(v._out_field.text())
    assert PdfReader(str(encrypted)).is_encrypted

    v._tabs.setCurrentIndex(1)
    v._on_file_dropped([encrypted])
    v._decrypt_pw._field.setText("pw123")
    v._on_action()
    _wait(qtbot, v)
    _assert_no_errors(v, dialogs)
    assert not PdfReader(v._out_field.text()).is_encrypted


def test_security_view_rejects_mismatched_passwords(qtbot, make_view, dialogs, pdf):
    from ui.security_view import SecurityView
    v = make_view(SecurityView)
    v._on_file_dropped([pdf])
    v._user_pw._field.setText("a")
    v._confirm_pw._field.setText("b")
    v._on_action()
    assert "match" in v._error_lbl.text()
    assert not v._worker_mgr.is_running()


def test_text_extract_view_preview_and_save(qtbot, make_view, dialogs, pdf, tmp_path):
    from ui.text_extract_view import TextExtractView
    v = make_view(TextExtractView)
    v._on_file_dropped([pdf])
    qtbot.waitUntil(lambda: "alice@example.com" in v._preview.toPlainText(), timeout=10000)
    # dropping again while a preview may be running must not crash
    v._on_file_dropped([pdf])
    v._on_file_dropped([pdf])
    out = tmp_path / "out.txt"
    v._out_field.setText(str(out))
    v._on_extract()
    _wait(qtbot, v)
    _assert_no_errors(v, dialogs)
    assert "Page 3" in out.read_text(encoding="utf-8")
    qtbot.waitUntil(lambda: not v._preview_mgr.is_running(), timeout=10000)


def test_regex_view(qtbot, make_view, dialogs, pdf):
    from ui.regex_extract_view import RegexExtractView
    v = make_view(RegexExtractView)
    v._on_file_dropped([pdf])
    v._on_scan()
    _wait(qtbot, v)
    _assert_no_errors(v, dialogs)
    assert any(m.value == "alice@example.com" for m in v._matches)


def test_analyzer_view_analyze_and_clean(qtbot, make_view, dialogs, pdf):
    from ui.analyzer_view import AnalyzerView
    v = make_view(AnalyzerView)
    v._on_file_dropped([pdf])          # analysis starts automatically
    _wait(qtbot, v)
    assert v._meta_rows["Title"].text() == "Doc Title"
    v._on_clean()
    _wait(qtbot, v)
    _assert_no_errors(v, dialogs)
    assert not (PdfReader(v._clean_out_field.text()).metadata or {}).get("/Title")


@needs_poppler
def test_edit_view_delete_rotate_save(qtbot, make_view, dialogs, pdf, tmp_path):
    from ui.edit_view import EditView
    v = make_view(EditView)
    v._on_file_dropped([pdf])
    grid = v._thumb_grid
    grid._on_thumb_selected(1)
    v._delete_selected()
    grid._on_thumb_selected(3)
    v._rotate(90)
    v._undo()
    v._redo()
    out = tmp_path / "edited.pdf"
    v._out_field.setText(str(out))
    v._on_save()
    _wait(qtbot, v)
    _assert_no_errors(v, dialogs)
    reader = PdfReader(str(out))
    assert len(reader.pages) == 3
    assert reader.pages[2].rotation == 90
    qtbot.waitUntil(lambda: not grid._live, timeout=15000)


def test_edit_view_rejects_locked_pdf(qtbot, make_view, dialogs, pdf, tmp_path):
    import pikepdf
    from ui.edit_view import EditView
    locked = tmp_path / "locked.pdf"
    with pikepdf.open(pdf) as p:
        p.save(locked, encryption=pikepdf.Encryption(owner="o", user="u"))
    v = make_view(EditView)
    v._on_file_dropped([locked])
    assert "password" in v._error_lbl.text().lower()
    assert v._current_file is None


def test_batch_view_runs_and_respects_removed_files(qtbot, make_view, dialogs, pdf, tmp_path):
    from ui.batch_view import BatchView
    second = tmp_path / "second.pdf"
    shutil.copy(pdf, second)
    out_dir = tmp_path / "batch_out"
    out_dir.mkdir()
    v = make_view(BatchView)
    v._on_files_dropped([pdf, second])
    v._file_list._remove_file(second)           # removed files must not be processed
    v._op_combo.setCurrentIndex(3)               # Extract Text
    v._out_dir_field.setText(str(out_dir))       # typed, never "Browse"d
    v._on_run()
    _wait(qtbot, v)
    assert sorted(p.name for p in out_dir.iterdir()) == ["doc.txt"]
    assert any(d[0] == "info" for d in dialogs)


@pytest.mark.skipif(shutil.which("tesseract") is None or shutil.which("pdftoppm") is None,
                    reason="tesseract/poppler not installed")
def test_ocr_view(qtbot, make_view, dialogs, tmp_path):
    from ui.ocr_view import OCRView
    src = tmp_path / "scan.pdf"
    img = tmp_path / "t.png"
    Image.new("RGB", (100, 100), "white").save(img)
    c = canvas.Canvas(str(src))
    c.setFont("Helvetica-Bold", 40)
    c.drawString(72, 700, "OCR TEST")
    c.save()
    v = make_view(OCRView)
    if not v._ocr_available:
        pytest.skip("OCR python deps missing")
    v._on_file_dropped([src])
    v._on_run()
    _wait(qtbot, v, timeout=60000)
    _assert_no_errors(v, dialogs)
    assert "OCR" in Path(v._out_field.text()).read_text(encoding="utf-8").upper()
