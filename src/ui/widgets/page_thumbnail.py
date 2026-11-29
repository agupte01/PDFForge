from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QScrollArea, QGridLayout,
    QSizePolicy, QFrame, QApplication
)
from PyQt6.QtCore import pyqtSignal, Qt, QSize, QObject, QThread, QMimeData, QPoint
from PyQt6.QtGui import QPixmap, QImage, QFont, QDrag, QMouseEvent, QPainter, QColor, QTransform

THUMB_W = 110
THUMB_H = 140


class PageThumbnailWidget(QWidget):
    selected = pyqtSignal(int)
    right_clicked = pyqtSignal(int, object)

    def __init__(self, page_index: int, parent=None):
        super().__init__(parent)
        self.page_index = page_index
        self._selected = False
        self.setObjectName("PageThumbnail")
        self.setFixedSize(THUMB_W + 8, THUMB_H + 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("selected", False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._img_label = QLabel()
        self._img_label.setFixedSize(THUMB_W, THUMB_H)
        self._img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._img_label.setStyleSheet("background: #2d2d5a; border-radius: 4px;")
        self._img_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self._page_label = QLabel(f"{page_index + 1}")
        font = QFont()
        font.setPointSize(9)
        self._page_label.setFont(font)
        self._page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._page_label.setStyleSheet("color: #94a3b8;")
        self._page_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        layout.addWidget(self._img_label, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._page_label)

    def set_pixmap(self, pixmap: QPixmap):
        scaled = pixmap.scaled(
            THUMB_W, THUMB_H,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._img_label.setPixmap(scaled)

    def set_selected(self, selected: bool):
        self._selected = selected
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)
        if selected:
            self._img_label.setStyleSheet(
                "background: #2d2d5a; border-radius: 4px; border: 2px solid #7c3aed;"
            )
        else:
            self._img_label.setStyleSheet("background: #2d2d5a; border-radius: 4px;")

    def is_selected(self) -> bool:
        return self._selected

    def set_page_number(self, num: int):
        self._page_label.setText(str(num))

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(self.page_index)
        elif event.button() == Qt.MouseButton.RightButton:
            self.right_clicked.emit(self.page_index, event.globalPosition().toPoint())


class ThumbnailGenerationWorker(QObject):
    """Renders page thumbnails off the GUI thread.

    Emits QImage (not QPixmap): QPixmap may only be created on the GUI thread.
    Pages are rendered in small chunks so memory stays bounded on long
    documents and cancellation takes effect between chunks.
    """
    page_ready = pyqtSignal(int, int, QImage)   # (generation, page_index, image)
    finished = pyqtSignal()
    error = pyqtSignal(str)

    CHUNK = 8

    def __init__(self, pdf_path: Path, page_count: int, generation: int, password: str = ""):
        super().__init__()
        self._path = pdf_path
        self._count = page_count
        self._gen = generation
        self._password = password

    def _cancelled(self) -> bool:
        return QThread.currentThread().isInterruptionRequested()

    def run(self):
        try:
            from pdf2image import convert_from_path
        except ImportError:
            self._fallback_thumbnails()
            return
        try:
            for first in range(1, self._count + 1, self.CHUNK):
                if self._cancelled():
                    break
                last = min(first + self.CHUNK - 1, self._count)
                images = convert_from_path(
                    str(self._path), dpi=50, fmt="jpeg",
                    first_page=first, last_page=last,
                    userpw=self._password or None,
                )
                for offset, img in enumerate(images):
                    if self._cancelled():
                        break
                    self.page_ready.emit(self._gen, first - 1 + offset, _pil_to_qimage(img))
        except Exception as e:
            self.error.emit(str(e))
        finally:
            self.finished.emit()

    def _fallback_thumbnails(self):
        try:
            import fitz  # pymupdf
            doc = fitz.open(str(self._path))
            for i in range(len(doc)):
                if self._cancelled():
                    break
                pix = doc[i].get_pixmap(matrix=fitz.Matrix(0.7, 0.7), alpha=False)
                qimg = QImage(pix.samples, pix.width, pix.height, pix.stride,
                              QImage.Format.Format_RGB888).copy()
                self.page_ready.emit(self._gen, i, qimg)
            doc.close()
        except Exception as e:
            self.error.emit(f"Cannot generate thumbnails: {e}")
        finally:
            self.finished.emit()


def _pil_to_qimage(img) -> QImage:
    """Convert a PIL image to a QImage that owns its pixel buffer."""
    img = img.convert("RGB")
    data = img.tobytes("raw", "RGB")
    # .copy() detaches from `data`, which is freed when this function returns.
    return QImage(data, img.width, img.height, img.width * 3, QImage.Format.Format_RGB888).copy()


class ThumbnailGrid(QScrollArea):
    """Grid of page thumbnails with selection, deletion, rotation preview and undo state.

    Pages are always identified by their ORIGINAL 0-based index in the source
    PDF. `_page_order` lists the original indices still visible, in display
    order; deleting a page removes it from the order but keeps its widget
    (hidden), so undo can restore it without re-rendering.
    """
    page_selected = pyqtSignal(int)
    reorder_requested = pyqtSignal(int, int)
    selection_changed = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._container = QWidget()
        self._grid = QGridLayout(self._container)
        self._grid.setContentsMargins(12, 12, 12, 12)
        self._grid.setSpacing(8)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.setWidget(self._container)

        self._widgets: dict = {}        # original index -> PageThumbnailWidget
        self._base: dict = {}           # original index -> unrotated QPixmap
        self._rotation: dict = {}       # original index -> degrees (0/90/180/270)
        self._page_order: list = []
        self._selected: set = set()
        self._anchor: Optional[int] = None
        self._cols = 4
        self._generation = 0
        self._live: list = []           # (thread, worker) pairs kept alive until finished

    # ── Loading ────────────────────────────────────────────────

    def load_pdf(self, path: Path, page_count: int, password: str = ""):
        self._stop_worker()
        self._clear_grid()
        self._generation += 1
        self._page_order = list(range(page_count))

        for i in range(page_count):
            thumb = PageThumbnailWidget(i)
            thumb.selected.connect(self._on_thumb_selected)
            self._widgets[i] = thumb
        self._relayout()

        if page_count == 0:
            return
        worker = ThumbnailGenerationWorker(path, page_count, self._generation, password)
        thread = QThread()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.page_ready.connect(self._on_page_ready)
        worker.finished.connect(thread.quit)
        thread.finished.connect(lambda t=thread: self._release(t))
        self._live.append((thread, worker))
        thread.start()

    def _release(self, thread: QThread):
        self._live = [(t, w) for (t, w) in self._live if t is not thread]
        thread.deleteLater()

    def _stop_worker(self):
        # Ask running workers to stop; they are released when their thread
        # actually exits, so we never block the GUI or destroy a live QThread.
        for thread, _ in self._live:
            thread.requestInterruption()

    def _on_page_ready(self, generation: int, index: int, image: QImage):
        if generation != self._generation or index not in self._widgets:
            return  # result from a previously loaded file
        self._base[index] = QPixmap.fromImage(image)
        self._apply_pixmap(index)

    def _apply_pixmap(self, index: int):
        pix = self._base.get(index)
        if pix is None:
            return
        angle = self._rotation.get(index, 0)
        if angle:
            pix = pix.transformed(QTransform().rotate(angle))
        self._widgets[index].set_pixmap(pix)

    # ── Selection ──────────────────────────────────────────────

    def _on_thumb_selected(self, page_idx: int):
        mods = QApplication.keyboardModifiers()
        ctrl = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier
        if mods & ctrl:
            if page_idx in self._selected:
                self._selected.discard(page_idx)
            else:
                self._selected.add(page_idx)
            self._anchor = page_idx
        elif mods & Qt.KeyboardModifier.ShiftModifier and self._anchor in self._page_order:
            a = self._page_order.index(self._anchor)
            b = self._page_order.index(page_idx)
            lo, hi = min(a, b), max(a, b)
            self._selected.update(self._page_order[lo:hi + 1])
        else:
            self._selected = {page_idx}
            self._anchor = page_idx
        self._sync_selection()
        self.page_selected.emit(page_idx)

    def _sync_selection(self):
        for idx, thumb in self._widgets.items():
            thumb.set_selected(idx in self._selected)
        self.selection_changed.emit(self.get_selected())

    def select_all(self):
        self._selected = set(self._page_order)
        self._sync_selection()

    def deselect_all(self):
        self._selected.clear()
        self._sync_selection()

    def get_selected(self) -> list:
        """Selected pages as original indices, in display order."""
        return [p for p in self._page_order if p in self._selected]

    def get_page_order(self) -> list:
        return list(self._page_order)

    # ── Editing ────────────────────────────────────────────────

    def rotate_selected(self, angle: int) -> list:
        """Rotate the selected thumbnails by `angle` degrees and return the affected pages."""
        pages = self.get_selected()
        for idx in pages:
            self._rotation[idx] = (self._rotation.get(idx, 0) + angle) % 360
            self._apply_pixmap(idx)
        return pages

    def apply_rotation_to_selected(self, angle: int) -> list:
        return self.rotate_selected(angle)

    def apply_deletion_to_selected(self):
        self._page_order = [p for p in self._page_order if p not in self._selected]
        self._selected.clear()
        self._relayout()
        self.selection_changed.emit([])

    def get_state(self) -> tuple:
        """Snapshot of (page_order, rotations) for undo/redo."""
        return list(self._page_order), dict(self._rotation)

    def set_state(self, state: tuple):
        order, rotation = state
        self._page_order = list(order)
        self._rotation = dict(rotation)
        self._selected &= set(self._page_order)
        for idx in self._widgets:
            self._apply_pixmap(idx)
        self._relayout()
        self.selection_changed.emit(self.get_selected())

    def _relayout(self):
        while self._grid.count():
            self._grid.takeAt(0)
        visible = set(self._page_order)
        for idx, thumb in self._widgets.items():
            thumb.setVisible(idx in visible)
        for pos, idx in enumerate(self._page_order):
            thumb = self._widgets[idx]
            thumb.set_page_number(pos + 1)
            row, col = divmod(pos, self._cols)
            self._grid.addWidget(thumb, row, col)
        self._sync_selection_widgets()

    def _sync_selection_widgets(self):
        for idx, thumb in self._widgets.items():
            if thumb.is_selected() != (idx in self._selected):
                thumb.set_selected(idx in self._selected)

    def _clear_grid(self):
        while self._grid.count():
            self._grid.takeAt(0)
        for thumb in self._widgets.values():
            thumb.deleteLater()
        self._widgets.clear()
        self._base.clear()
        self._rotation.clear()
        self._page_order.clear()
        self._selected.clear()
        self._anchor = None
