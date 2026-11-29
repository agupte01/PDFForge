"""
Qt-level regression tests (worker lifecycle, thumbnail grid, output paths).

Runs headless:  QT_QPA_PLATFORM=offscreen python3 -m pytest tests -q
Requires pytest-qt.
"""

import os
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

pytest.importorskip("pytestqt")

from reportlab.pdfgen import canvas  # noqa: E402


def _slow(value, cb):
    for i in range(4):
        time.sleep(0.03)
        cb(i * 25, "working")
    return value


def test_worker_back_to_back_runs_do_not_abort(qtbot):
    """Regression: the manager used to drop a still-running QThread, aborting the app."""
    from utils.worker import WorkerManager
    mgr = WorkerManager()
    results = []
    for i in range(4):
        with qtbot.waitSignal(mgr.start(_slow, i, on_finished=results.append).finished, timeout=5000):
            pass
    qtbot.waitUntil(lambda: not mgr._live, timeout=5000)
    assert results == [0, 1, 2, 3]


def test_worker_cancel_reports_cancellation(qtbot):
    from utils.worker import WorkerManager
    mgr = WorkerManager()
    errors = []
    worker = mgr.start(_slow, 1, on_error=errors.append)
    mgr.cancel()
    qtbot.waitUntil(lambda: bool(errors), timeout=5000)
    assert "cancel" in errors[0].lower()
    assert not mgr.is_running()


@pytest.fixture
def five_page_pdf(tmp_path) -> Path:
    path = tmp_path / "five.pdf"
    c = canvas.Canvas(str(path))
    for i in range(5):
        c.drawString(100, 700, f"Page {i + 1}")
        c.showPage()
    c.save()
    return path


def test_thumbnail_grid_selection_after_delete(qtbot, five_page_pdf):
    """Regression: after deleting, clicks selected the wrong thumbnail / raised IndexError."""
    from ui.widgets.page_thumbnail import ThumbnailGrid
    grid = ThumbnailGrid()
    qtbot.addWidget(grid)
    grid.load_pdf(five_page_pdf, 5)

    grid._on_thumb_selected(0)
    grid.apply_deletion_to_selected()
    assert grid.get_page_order() == [1, 2, 3, 4]

    grid._on_thumb_selected(4)          # original page 5
    assert grid.get_selected() == [4]
    assert grid._widgets[4].is_selected()
    grid.apply_deletion_to_selected()
    assert grid.get_page_order() == [1, 2, 3]

    # reloading while the render thread may still be running must not crash
    grid.load_pdf(five_page_pdf, 5)
    grid.load_pdf(five_page_pdf, 5)
    qtbot.waitUntil(lambda: not grid._live, timeout=15000)


def test_thumbnail_grid_undo_state(qtbot, five_page_pdf):
    from ui.widgets.page_thumbnail import ThumbnailGrid
    grid = ThumbnailGrid()
    qtbot.addWidget(grid)
    grid.load_pdf(five_page_pdf, 5)
    before = grid.get_state()
    grid._on_thumb_selected(2)
    grid.rotate_selected(90)
    grid.apply_deletion_to_selected()
    assert grid.get_page_order() == [0, 1, 3, 4]
    grid.set_state(before)
    assert grid.get_state() == before
    qtbot.waitUntil(lambda: not grid._live, timeout=15000)


def test_set_auto_output_keeps_user_choice(qtbot):
    from PyQt6.QtWidgets import QLineEdit
    from utils.file_handler import set_auto_output
    field = QLineEdit()
    qtbot.addWidget(field)
    set_auto_output(field, "/a/one_out.pdf")
    assert field.text() == "/a/one_out.pdf"
    set_auto_output(field, "/b/two_out.pdf")        # new file: auto value replaced
    assert field.text() == "/b/two_out.pdf"
    field.setText("/custom/mine.pdf")               # user edits
    set_auto_output(field, "/c/three_out.pdf")
    assert field.text() == "/custom/mine.pdf"


def test_main_window_builds_all_views(qtbot):
    from ui.main_window import MainWindow, VIEW_KEYS
    win = MainWindow()
    qtbot.addWidget(win)
    for key in VIEW_KEYS:
        win.switch_view(key)
    assert len(win._views) == 13
