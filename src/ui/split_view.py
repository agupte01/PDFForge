from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QTabWidget, QSpinBox, QMessageBox, QSizePolicy
)
from PyQt6.QtCore import Qt

from .widgets.drop_zone import FileDropZone
from .widgets.styled_button import AccentButton, GhostButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_split import SplitInput, split_pdf
from utils.worker import WorkerManager
from utils.file_handler import get_save_directory
from utils.validators import validate_pdf_file, validate_page_range
from utils.exceptions import FileValidationError
from utils.config import ConfigManager


class SplitView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._current_file: Optional[Path] = None
        self._page_count: int = 0
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(16)

        title = QLabel("Split PDF")
        title.setObjectName("ViewTitle")
        sub = QLabel("Divide a PDF into multiple files by page range or interval")
        sub.setObjectName("ViewSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        # Drop zone
        self._drop_zone = FileDropZone("pdf", multiple=False, label="Drop a PDF file here")
        self._drop_zone.files_dropped.connect(self._on_file_dropped)
        layout.addWidget(self._drop_zone)

        # Selected file label
        self._file_lbl = QLabel("")
        self._file_lbl.setStyleSheet("color: #8b5cf6; font-size: 13px; font-weight: 500;")
        self._file_lbl.hide()
        layout.addWidget(self._file_lbl)

        # Mode tabs
        self._tabs = QTabWidget()

        # Range tab
        range_widget = QWidget()
        range_layout = QVBoxLayout(range_widget)
        range_layout.setContentsMargins(16, 16, 16, 16)
        range_layout.setSpacing(10)

        range_layout.addWidget(QLabel("Enter page ranges (e.g. 1-3, 5, 7-9):"))

        self._range_input = QLineEdit()
        self._range_input.setPlaceholderText("e.g.  1-5, 8, 12-15")
        self._range_input.textChanged.connect(self._validate_range)
        range_layout.addWidget(self._range_input)

        self._range_hint = QLabel("")
        self._range_hint.setStyleSheet("font-size: 11px;")
        range_layout.addWidget(self._range_hint)
        range_layout.addStretch()

        # Every N tab
        every_n_widget = QWidget()
        every_n_layout = QVBoxLayout(every_n_widget)
        every_n_layout.setContentsMargins(16, 16, 16, 16)
        every_n_layout.setSpacing(10)

        row = QHBoxLayout()
        row.addWidget(QLabel("Split every"))
        self._n_spin = QSpinBox()
        self._n_spin.setMinimum(1)
        self._n_spin.setMaximum(9999)
        self._n_spin.setValue(1)
        self._n_spin.setFixedWidth(80)
        row.addWidget(self._n_spin)
        row.addWidget(QLabel("pages"))
        row.addStretch()
        every_n_layout.addLayout(row)

        self._n_hint = QLabel("")
        self._n_hint.setStyleSheet("color: #475569; font-size: 11px;")
        every_n_layout.addWidget(self._n_hint)
        every_n_layout.addStretch()

        self._tabs.addTab(range_widget, "By Range")
        self._tabs.addTab(every_n_widget, "Every N Pages")
        layout.addWidget(self._tabs)

        # Output dir
        out_row = QHBoxLayout()
        out_lbl = QLabel("Output folder:")
        out_lbl.setFixedWidth(90)
        out_lbl.setStyleSheet("color: #94a3b8;")

        self._out_field = QLineEdit()
        self._out_field.setPlaceholderText("Choose output directory…")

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

        self._split_btn = AccentButton("Split PDF")
        self._split_btn.setEnabled(False)
        self._split_btn.clicked.connect(self._on_split)
        layout.addWidget(self._split_btn)

    def _on_file_dropped(self, paths: list):
        if not paths:
            return
        path = paths[0]
        try:
            validate_pdf_file(path)
        except FileValidationError as e:
            self._error_lbl.setText(str(e))
            return

        self._current_file = path
        ConfigManager.add_recent_file(path)
        self._error_lbl.clear()

        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            self._page_count = len(reader.pages)
        except Exception:
            self._page_count = 0

        self._drop_zone.set_label(f"✓ {path.name}")
        self._file_lbl.setText(f"{path.name}  ·  {self._page_count} pages")
        self._file_lbl.show()

        if not self._out_field.text():
            self._out_field.setText(str(path.parent))

        self._n_hint.setText(
            f"This will create {max(1, (self._page_count + self._n_spin.value() - 1) // self._n_spin.value())} files."
            if self._page_count else ""
        )
        self._split_btn.setEnabled(True)
        self._settings.update_for_file(path, {"Pages": str(self._page_count)})

    def _validate_range(self, text: str):
        if not text.strip() or not self._page_count:
            self._range_hint.setText("")
            return
        try:
            ranges = validate_page_range(text, self._page_count)
            self._range_hint.setText(f"✓ {len(ranges)} split(s)")
            self._range_hint.setStyleSheet("color: #10b981; font-size: 11px;")
        except FileValidationError as e:
            self._range_hint.setText(f"✗ {e}")
            self._range_hint.setStyleSheet("color: #ef4444; font-size: 11px;")

    def _browse_output(self):
        path = get_save_directory(self)
        if path:
            self._out_field.setText(str(path))

    def _on_split(self):
        if not self._current_file:
            return
        out_text = self._out_field.text().strip()
        if not out_text:
            self._error_lbl.setText("Please specify an output directory.")
            return

        out_dir = Path(out_text)
        mode = "range" if self._tabs.currentIndex() == 0 else "every_n"

        inputs = SplitInput(
            file=self._current_file,
            output_dir=out_dir,
            mode=mode,
            range_str=self._range_input.text() if mode == "range" else None,
            every_n=self._n_spin.value() if mode == "every_n" else None,
        )

        self._worker_mgr.start(
            split_pdf, inputs,
            title="Splitting PDF…",
            on_finished=self._on_finished,
            on_error=self._on_error,
        )

    def _on_finished(self, result):
        if result.success:
            QMessageBox.information(self, "Done", result.message)

    def _on_error(self, msg: str):
        self._error_lbl.setText(msg)
        QMessageBox.critical(self, "Error", msg)
