from pathlib import Path

from PyQt6.QtWidgets import (
    QListWidget, QListWidgetItem, QWidget, QHBoxLayout,
    QLabel, QSizePolicy, QAbstractItemView
)
from PyQt6.QtCore import pyqtSignal, Qt, QSize
from PyQt6.QtGui import QFont

from .styled_button import IconButton
from utils.file_handler import get_file_size_str


class FileListItem(QWidget):
    remove_clicked = pyqtSignal(Path)

    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self.path = path

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(10)

        icon = QLabel("📄")
        icon_font = QFont()
        icon_font.setPointSize(14)
        icon.setFont(icon_font)
        icon.setFixedWidth(24)

        info_layout = QHBoxLayout()
        info_layout.setSpacing(8)

        name_lbl = QLabel(path.name)
        name_lbl.setStyleSheet("color: #f1f5f9; font-size: 13px;")
        name_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        name_lbl.setToolTip(str(path))

        size_lbl = QLabel(get_file_size_str(path) if path.exists() else "")
        size_lbl.setStyleSheet("color: #475569; font-size: 11px;")
        size_lbl.setFixedWidth(60)

        remove_btn = IconButton("✕", "Remove")
        remove_btn.setFixedSize(24, 24)
        remove_btn.clicked.connect(lambda: self.remove_clicked.emit(self.path))

        layout.addWidget(icon)
        layout.addWidget(name_lbl, 1)
        layout.addWidget(size_lbl)
        layout.addWidget(remove_btn)


class DraggableFileList(QListWidget):
    order_changed = pyqtSignal(list)   # list[Path]
    file_added = pyqtSignal(Path)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DraggableFileList")
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSpacing(2)
        self.setMinimumHeight(120)
        self._paths: list[Path] = []

    def add_files(self, paths: list):
        for path in paths:
            self.add_file(Path(path))

    def add_file(self, path: Path):
        if path in self._paths:
            return  # no duplicates
        self._paths.append(path)

        item_widget = FileListItem(path)
        item_widget.remove_clicked.connect(self._remove_file)

        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, path)
        item.setSizeHint(QSize(0, 44))

        self.addItem(item)
        self.setItemWidget(item, item_widget)
        self.file_added.emit(path)

    def _remove_file(self, path: Path):
        for i in range(self.count()):
            item = self.item(i)
            if item and item.data(Qt.ItemDataRole.UserRole) == path:
                self.takeItem(i)
                if path in self._paths:
                    self._paths.remove(path)
                break
        self.order_changed.emit(self.get_paths())

    def remove_selected(self):
        for item in self.selectedItems():
            path = item.data(Qt.ItemDataRole.UserRole)
            self.takeItem(self.row(item))
            if path in self._paths:
                self._paths.remove(path)
        self.order_changed.emit(self.get_paths())

    def clear_all(self):
        self.clear()
        self._paths.clear()

    def get_paths(self) -> list:
        paths = []
        for i in range(self.count()):
            item = self.item(i)
            if item:
                paths.append(item.data(Qt.ItemDataRole.UserRole))
        return paths

    def dropEvent(self, event):
        super().dropEvent(event)
        self.order_changed.emit(self.get_paths())

    def count_files(self) -> int:
        return self.count()
