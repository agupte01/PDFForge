from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QSpinBox, QCheckBox, QLineEdit, QMessageBox, QFrame,
    QScrollArea, QSizePolicy, QColorDialog, QFontComboBox
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from .widgets.drop_zone import FileDropZone
from .widgets.styled_button import AccentButton, GhostButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_page_numbers import PageNumberInput, add_page_numbers
from utils.worker import WorkerManager
from utils.file_handler import get_save_pdf_path, auto_name_output
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager

POSITIONS = [
    ("bottom_center", "↓ Bottom Center"),
    ("bottom_left",   "↙ Bottom Left"),
    ("bottom_right",  "↘ Bottom Right"),
    ("top_center",    "↑ Top Center"),
    ("top_left",      "↖ Top Left"),
    ("top_right",     "↗ Top Right"),
]

FORMATS = [
    ("n",       "1, 2, 3 …"),
    ("Page n",  "Page 1, Page 2 …"),
    ("n / total", "1 / 10, 2 / 10 …"),
]


class PageNumbersView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._current_file: Optional[Path] = None
        self._color_hex = "#000000"
        self._setup_ui()

    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 20)
        layout.setSpacing(14)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        title = QLabel("Add Page Numbers")
        title.setObjectName("ViewTitle")
        sub = QLabel("Overlay page numbers onto every page of your PDF")
        sub.setObjectName("ViewSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        self._drop_zone = FileDropZone("pdf", multiple=False, label="Drop a PDF file here")
        self._drop_zone.files_dropped.connect(self._on_file_dropped)
        self._drop_zone.setFixedHeight(110)
        layout.addWidget(self._drop_zone)

        self._file_lbl = QLabel("")
        self._file_lbl.setStyleSheet("color: #8b5cf6; font-size: 13px; font-weight: 500;")
        self._file_lbl.hide()
        layout.addWidget(self._file_lbl)

        # Two-column layout
        cols = QHBoxLayout()
        cols.setSpacing(16)

        # LEFT: options
        opts_card = QFrame()
        opts_card.setObjectName("Card")
        opts_layout = QVBoxLayout(opts_card)
        opts_layout.setContentsMargins(16, 14, 16, 14)
        opts_layout.setSpacing(10)

        opts_hdr = QLabel("Options")
        opts_hdr.setObjectName("SectionHeader")
        opts_layout.addWidget(opts_hdr)

        # Format
        fmt_row = QHBoxLayout()
        fmt_row.addWidget(QLabel("Format:"), 1)
        self._fmt_combo = QComboBox()
        for _, label in FORMATS:
            self._fmt_combo.addItem(label)
        self._fmt_combo.setFixedWidth(180)
        fmt_row.addWidget(self._fmt_combo)
        opts_layout.addLayout(fmt_row)

        # Start number
        start_row = QHBoxLayout()
        start_row.addWidget(QLabel("Start at:"), 1)
        self._start_spin = QSpinBox()
        self._start_spin.setRange(0, 9999)
        self._start_spin.setValue(1)
        self._start_spin.setFixedWidth(80)
        start_row.addWidget(self._start_spin)
        opts_layout.addLayout(start_row)

        # Font
        font_row = QHBoxLayout()
        font_row.addWidget(QLabel("Font:"), 1)
        self._font_combo = QFontComboBox()
        self._font_combo.setFixedWidth(180)
        font_row.addWidget(self._font_combo)
        opts_layout.addLayout(font_row)

        # Font size
        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("Font size:"), 1)
        self._size_spin = QSpinBox()
        self._size_spin.setRange(6, 72)
        self._size_spin.setValue(10)
        self._size_spin.setSuffix(" pt")
        self._size_spin.setFixedWidth(80)
        size_row.addWidget(self._size_spin)
        opts_layout.addLayout(size_row)

        # Margin
        margin_row = QHBoxLayout()
        margin_row.addWidget(QLabel("Margin:"), 1)
        self._margin_spin = QSpinBox()
        self._margin_spin.setRange(5, 100)
        self._margin_spin.setValue(20)
        self._margin_spin.setSuffix(" pt")
        self._margin_spin.setFixedWidth(80)
        margin_row.addWidget(self._margin_spin)
        opts_layout.addLayout(margin_row)

        # Color
        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Color:"), 1)
        self._color_btn = GhostButton("■  #000000")
        self._color_btn.setFixedWidth(130)
        self._color_btn.clicked.connect(self._pick_color)
        color_row.addWidget(self._color_btn)
        opts_layout.addLayout(color_row)

        # Skip first
        self._skip_first_cb = QCheckBox("Skip first page (cover)")
        opts_layout.addWidget(self._skip_first_cb)

        cols.addWidget(opts_card, 2)

        # RIGHT: position picker
        pos_card = QFrame()
        pos_card.setObjectName("Card")
        pos_card.setFixedWidth(180)
        pos_layout = QVBoxLayout(pos_card)
        pos_layout.setContentsMargins(12, 14, 12, 14)
        pos_layout.setSpacing(8)

        pos_hdr = QLabel("Position")
        pos_hdr.setObjectName("SectionHeader")
        pos_layout.addWidget(pos_hdr)

        self._pos_combo = QComboBox()
        for key, label in POSITIONS:
            self._pos_combo.addItem(label, key)
        pos_layout.addWidget(self._pos_combo)
        pos_layout.addStretch()

        cols.addWidget(pos_card, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(cols)

        # Output
        out_row = QHBoxLayout()
        out_lbl = QLabel("Output:")
        out_lbl.setFixedWidth(60)
        out_lbl.setStyleSheet("color: #94a3b8;")
        self._out_field = QLineEdit()
        self._out_field.setPlaceholderText("Choose output path…")
        browse_btn = GhostButton("Browse")
        browse_btn.setFixedWidth(80)
        browse_btn.clicked.connect(self._browse_output)
        out_row.addWidget(out_lbl)
        out_row.addWidget(self._out_field, 1)
        out_row.addWidget(browse_btn)
        layout.addLayout(out_row)

        self._error_lbl = QLabel("")
        self._error_lbl.setStyleSheet("color: #ef4444; font-size: 12px;")
        layout.addWidget(self._error_lbl)
        layout.addStretch()

        # Bottom bar
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(64)
        bar_layout = QHBoxLayout(bottom_bar)
        bar_layout.setContentsMargins(32, 12, 32, 12)
        self._apply_btn = AccentButton("Add Page Numbers")
        self._apply_btn.setEnabled(False)
        self._apply_btn.clicked.connect(self._on_apply)
        bar_layout.addWidget(self._apply_btn)
        outer.addWidget(bottom_bar)

    def _on_file_dropped(self, paths: list):
        path = paths[0] if paths else None
        if not path:
            return
        try:
            validate_pdf_file(path)
        except FileValidationError as e:
            self._error_lbl.setText(str(e))
            return
        self._current_file = path
        self._drop_zone.set_label(f"✓ {path.name}")
        self._file_lbl.setText(path.name)
        self._file_lbl.show()
        self._error_lbl.clear()
        if not self._out_field.text():
            self._out_field.setText(str(auto_name_output(path, "numbered")))
        self._apply_btn.setEnabled(True)
        self._settings.update_for_file(path)
        ConfigManager.add_recent_file(path)

    def _pick_color(self):
        color = QColorDialog.getColor(QColor(self._color_hex), self, "Choose Color")
        if color.isValid():
            self._color_hex = color.name()
            self._color_btn.setText(f"■  {self._color_hex}")

    def _browse_output(self):
        if not self._current_file:
            return
        path = get_save_pdf_path(self, str(auto_name_output(self._current_file, "numbered")))
        if path:
            self._out_field.setText(str(path))

    def _on_apply(self):
        if not self._current_file:
            return
        out_text = self._out_field.text().strip()
        if not out_text:
            self._error_lbl.setText("Please specify an output path.")
            return

        fmt_key = FORMATS[self._fmt_combo.currentIndex()][0]
        pos_key = self._pos_combo.currentData()

        inputs = PageNumberInput(
            file=self._current_file,
            output=Path(out_text),
            position=pos_key,
            fmt=fmt_key,
            start_number=self._start_spin.value(),
            font_name=self._font_combo.currentFont().family(),
            font_size=self._size_spin.value(),
            margin=self._margin_spin.value(),
            color_hex=self._color_hex,
            skip_first=self._skip_first_cb.isChecked(),
        )
        self._worker_mgr.start(
            add_page_numbers, inputs,
            title="Adding page numbers…",
            on_finished=self._on_finished,
            on_error=self._on_error,
        )

    def _on_finished(self, result):
        if result.success:
            QMessageBox.information(self, "Done", result.message)

    def _on_error(self, msg: str):
        self._error_lbl.setText(msg)
        QMessageBox.critical(self, "Error", msg)
