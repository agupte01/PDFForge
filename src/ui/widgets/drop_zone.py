from pathlib import Path
from typing import Literal

from PyQt6.QtWidgets import QFrame, QVBoxLayout, QLabel, QFileDialog
from PyQt6.QtCore import pyqtSignal, Qt, QMimeData
from PyQt6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent, QMouseEvent, QFont


class FileDropZone(QFrame):
    files_dropped = pyqtSignal(list)  # list[Path]

    def __init__(
        self,
        accepts: Literal["pdf", "image", "any"] = "pdf",
        multiple: bool = True,
        label: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("FileDropZone")
        self._accepts = accepts
        self._multiple = multiple
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(140)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(8)

        icon_lbl = QLabel("📄")
        icon_font = QFont()
        icon_font.setPointSize(28)
        icon_lbl.setFont(icon_font)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._main_label = QLabel(label or self._default_label())
        self._main_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._main_label.setStyleSheet("color: #94a3b8; font-size: 14px; font-weight: 500;")

        sub_label = QLabel("or click to browse")
        sub_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub_label.setStyleSheet("color: #475569; font-size: 12px;")

        layout.addWidget(icon_lbl)
        layout.addWidget(self._main_label)
        layout.addWidget(sub_label)

    def _default_label(self) -> str:
        if self._accepts == "pdf":
            return "Drop PDF file here"
        elif self._accepts == "image":
            return "Drop image files here"
        return "Drop files here"

    def set_label(self, text: str):
        self._main_label.setText(text)

    def _set_drag_active(self, active: bool):
        self.setProperty("drag_active", active)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if self._has_valid_files(event.mimeData()):
            event.acceptProposedAction()
            self._set_drag_active(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent):
        self._set_drag_active(False)

    def dropEvent(self, event: QDropEvent):
        self._set_drag_active(False)
        paths = self._extract_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.files_dropped.emit(paths)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self._open_dialog()

    def _open_dialog(self):
        if self._accepts == "pdf":
            if self._multiple:
                paths, _ = QFileDialog.getOpenFileNames(
                    self, "Select PDF Files", "", "PDF Files (*.pdf)"
                )
            else:
                path, _ = QFileDialog.getOpenFileName(
                    self, "Select PDF File", "", "PDF Files (*.pdf)"
                )
                paths = [path] if path else []
        elif self._accepts == "image":
            paths, _ = QFileDialog.getOpenFileNames(
                self, "Select Images", "",
                "Images (*.png *.jpg *.jpeg *.bmp *.tiff *.tif *.webp)"
            )
        else:
            paths, _ = QFileDialog.getOpenFileNames(self, "Select Files", "")

        result = [Path(p) for p in paths if p]
        if result:
            self.files_dropped.emit(result)

    def _has_valid_files(self, mime: QMimeData) -> bool:
        if not mime.hasUrls():
            return False
        for url in mime.urls():
            if url.isLocalFile():
                return True
        return False

    def _extract_paths(self, mime: QMimeData) -> list:
        paths = []
        for url in mime.urls():
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if self._is_valid(p):
                    paths.append(p)
                    if not self._multiple:
                        break
        return paths

    def _is_valid(self, p: Path) -> bool:
        if self._accepts == "pdf":
            return p.suffix.lower() == ".pdf"
        elif self._accepts == "image":
            return p.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}
        return True
