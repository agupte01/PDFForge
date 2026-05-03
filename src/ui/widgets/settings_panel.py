from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QScrollArea, QWidget, QVBoxLayout, QLabel, QFrame, QHBoxLayout
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from utils.file_handler import get_file_size_str


class SectionHeader(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text.upper(), parent)
        self.setObjectName("SectionHeader")


class InfoRow(QWidget):
    def __init__(self, key: str, value: str = "", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(8)

        self._key = QLabel(key)
        self._key.setObjectName("InfoKey")
        self._key.setFixedWidth(80)

        self._val = QLabel(value)
        self._val.setObjectName("InfoValue")
        self._val.setWordWrap(True)
        self._val.setSizePolicy(
            self._val.sizePolicy().horizontalPolicy(),
            self._val.sizePolicy().verticalPolicy()
        )

        layout.addWidget(self._key)
        layout.addWidget(self._val, 1)

    def set_value(self, value: str):
        self._val.setText(value)


class SettingsPanel(QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SettingsPanel")
        self.setFixedWidth(220)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._inner = QWidget()
        self._layout = QVBoxLayout(self._inner)
        self._layout.setContentsMargins(12, 16, 12, 16)
        self._layout.setSpacing(8)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.setWidget(self._inner)

        self._show_welcome()

    def _clear(self):
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _show_welcome(self):
        self._clear()
        lbl = QLabel("Select a tool\nfrom the sidebar\nto get started.")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("color: #475569; font-size: 12px; margin-top: 24px;")
        self._layout.addWidget(lbl)
        self._layout.addStretch()

    def update_for_file(self, path: Optional[Path], extra_info: dict = None):
        self._clear()

        if path and path.exists():
            self._layout.addWidget(SectionHeader("File Info"))

            self._row_name = InfoRow("Name", path.name)
            self._row_size = InfoRow("Size", get_file_size_str(path))
            self._row_type = InfoRow("Type", path.suffix.upper().lstrip("."))

            self._layout.addWidget(self._row_name)
            self._layout.addWidget(self._row_size)
            self._layout.addWidget(self._row_type)

            if extra_info:
                for key, val in extra_info.items():
                    self._layout.addWidget(InfoRow(key, str(val)))

            self._add_divider()

        if extra_info and "tip" in extra_info:
            tip_lbl = QLabel(extra_info["tip"])
            tip_lbl.setWordWrap(True)
            tip_lbl.setStyleSheet("color: #475569; font-size: 11px; font-style: italic;")
            self._layout.addWidget(tip_lbl)

        self._layout.addStretch()

    def update_with_result(self, message: str, size_before: int = 0, size_after: int = 0):
        if size_before > 0 and size_after > 0:
            self._add_divider()
            self._layout.addWidget(SectionHeader("Result"))
            savings = max(0, int((1 - size_after / size_before) * 100))
            self._layout.addWidget(InfoRow("Before", _fmt(size_before)))
            self._layout.addWidget(InfoRow("After", _fmt(size_after)))
            if savings > 0:
                self._layout.addWidget(InfoRow("Saved", f"{savings}%"))

    def _add_divider(self):
        div = QFrame()
        div.setFrameShape(QFrame.Shape.HLine)
        div.setStyleSheet("color: #2d2d5a; margin: 4px 0;")
        self._layout.addWidget(div)


def _fmt(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"
