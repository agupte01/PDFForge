from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QScrollArea, QGridLayout,
    QSizePolicy, QFrame, QApplication
)
from PyQt6.QtCore import pyqtSignal, Qt, QSize, QObject, QThread, QMimeData, QPoint
from PyQt6.QtGui import QPixmap, QFont, QDrag, QMouseEvent, QPainter, QColor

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
            mods = QApplication.keyboardModifiers()
            self.selected.emit(self.page_index)
        elif event.button() == Qt.MouseButton.RightButton:
            self.right_clicked.emit(self.page_index, event.globalPosition().toPoint())


class ThumbnailGenerationWorker(QObject):
    page_ready = pyqtSignal(int, QPixmap)
    finished = pyqtSignal()
    error = pyqtSignal(str)

    def __init__(self, pdf_path: Path, password: str = ""):
        super().__init__()
        self._path = pdf_path
        self._password = password

    def run(self):
        try:
            from pdf2image import convert_from_path
            images = convert_from_path(str(self._path), dpi=72, fmt="jpeg")
            for i, img in enumerate(images):
                if QThread.currentThread().isInterruptionRequested():
                    break
                data = img.tobytes("raw", "RGB")
                from PyQt6.QtGui import QImage
                qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format.Format_RGB888)
                pixmap = QPixmap.fromImage(qimg)
                self.page_ready.emit(i, pixmap)
            self.finished.emit()
        except ImportError:
            self._fallback_thumbnails()
        except Exception as e:
            self.error.emit(str(e))

    def _fallback_thumbnails(self):
        try:
            import fitz  # pymupdf
            doc = fitz.open(str(self._path))
            for i in range(len(doc)):
                if QThread.currentThread().isInterruptionRequested():
                    break
                page = doc[i]
                mat = fitz.Matrix(72 / 72, 72 / 72)
                clip = page.rect
                pix = page.get_pixmap(matrix=mat, alpha=False)
                from PyQt6.QtGui import QImage
                qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
                pixmap = QPixmap.fromImage(qimg)
                self.page_ready.emit(i, pixmap)
            doc.close()
            self.finished.emit()
        except Exception as e:
            self.error.emit(f"Cannot generate thumbnails: {e}")


class ThumbnailGrid(QScrollArea):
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
        self.setWidget(self._container)

        self._thumbnails: list[Optional[PageThumbnailWidget]] = []
        self._page_order: list[int] = []
        self._selected: set[int] = set()
        self._thread: Optional[QThread] = None
        self._worker: Optional[ThumbnailGenerationWorker] = None
        self._cols = 4

    def load_pdf(self, path: Path, page_count: int, password: str = ""):
        self._stop_worker()
        self._clear_grid()
        self._page_order = list(range(page_count))
        self._thumbnails = [None] * page_count
        self._selected.clear()

        # Create placeholder thumbnails
        for i in range(page_count):
            thumb = PageThumbnailWidget(i)
            thumb.selected.connect(self._on_thumb_selected)
            self._thumbnails[i] = thumb
            row, col = divmod(i, self._cols)
            self._grid.addWidget(thumb, row, col)

        # Start generating real thumbnails
        self._worker = ThumbnailGenerationWorker(path, password)
        self._thread = QThread()
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.page_ready.connect(self._on_page_ready)
        self._worker.finished.connect(self._thread.quit)
        self._worker.error.connect(self._thread.quit)
        self._worker.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _on_page_ready(self, index: int, pixmap: QPixmap):
        if 0 <= index < len(self._thumbnails) and self._thumbnails[index]:
            self._thumbnails[index].set_pixmap(pixmap)

    def _on_thumb_selected(self, page_idx: int):
        mods = QApplication.keyboardModifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            if page_idx in self._selected:
                self._selected.discard(page_idx)
                self._thumbnails[page_idx].set_selected(False)
            else:
                self._selected.add(page_idx)
                self._thumbnails[page_idx].set_selected(True)
        elif mods & Qt.KeyboardModifier.ShiftModifier and self._selected:
            last = max(self._selected)
            start, end = min(last, page_idx), max(last, page_idx)
            for i in range(start, end + 1):
                self._selected.add(i)
                if self._thumbnails[i]:
                    self._thumbnails[i].set_selected(True)
        else:
            self._clear_selection()
            self._selected.add(page_idx)
            self._thumbnails[page_idx].set_selected(True)
        self.selection_changed.emit(self.get_selected())
        self.page_selected.emit(page_idx)

    def _clear_selection(self):
        for idx in self._selected:
            if 0 <= idx < len(self._thumbnails) and self._thumbnails[idx]:
                self._thumbnails[idx].set_selected(False)
        self._selected.clear()

    def select_all(self):
        for i, thumb in enumerate(self._thumbnails):
            if thumb:
                thumb.set_selected(True)
                self._selected.add(i)
        self.selection_changed.emit(self.get_selected())

    def deselect_all(self):
        self._clear_selection()
        self.selection_changed.emit([])

    def get_selected(self) -> list:
        return sorted(self._selected)

    def get_page_order(self) -> list:
        return list(self._page_order)

    def apply_rotation_to_selected(self, angle: int) -> list:
        return [idx for idx in self._selected]

    def apply_deletion_to_selected(self):
        to_delete = sorted(self._selected, reverse=True)
        for idx in to_delete:
            if 0 <= idx < len(self._thumbnails) and self._thumbnails[idx]:
                widget = self._thumbnails[idx]
                self._grid.removeWidget(widget)
                widget.deleteLater()
                self._thumbnails[idx] = None
        self._page_order = [p for p in self._page_order if p not in self._selected]
        self._selected.clear()
        self._rebuild_grid()
        self.selection_changed.emit([])

    def _rebuild_grid(self):
        # Remove all from grid
        for thumb in self._thumbnails:
            if thumb:
                self._grid.removeWidget(thumb)
        # Re-add in order
        self._thumbnails = [t for t in self._thumbnails if t is not None]
        for i, thumb in enumerate(self._thumbnails):
            thumb.page_index = self._page_order[i] if i < len(self._page_order) else i
            thumb.set_page_number(i + 1)
            row, col = divmod(i, self._cols)
            self._grid.addWidget(thumb, row, col)

    def _clear_grid(self):
        self._stop_worker()
        for thumb in self._thumbnails:
            if thumb:
                thumb.deleteLater()
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._thumbnails.clear()
        self._page_order.clear()

    def _stop_worker(self):
        if self._thread and self._thread.isRunning():
            self._thread.requestInterruption()
            self._thread.quit()
            self._thread.wait(2000)
