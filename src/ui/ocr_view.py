from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QSpinBox, QCheckBox, QLineEdit, QPlainTextEdit,
    QMessageBox, QFrame, QScrollArea
)
from PyQt6.QtCore import Qt

from .widgets.drop_zone import FileDropZone
from .widgets.styled_button import AccentButton, GhostButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_ocr import OCRInput, run_ocr, check_ocr_available, LANGUAGES
from utils.worker import WorkerManager
from utils.file_handler import set_auto_output
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager


class OCRView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._current_file: Optional[Path] = None
        self._ocr_available, self._ocr_hint = check_ocr_available()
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

        title = QLabel("OCR — Scan to Text")
        title.setObjectName("ViewTitle")
        sub = QLabel("Extract text from scanned PDFs using local Tesseract OCR (fully offline)")
        sub.setObjectName("ViewSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        # Warning banner if OCR not available
        if not self._ocr_available:
            warn_card = QFrame()
            warn_card.setStyleSheet(
                "background: #2d1a00; border: 1px solid #f59e0b; border-radius: 8px; padding: 4px;"
            )
            warn_layout = QVBoxLayout(warn_card)
            warn_layout.setContentsMargins(14, 12, 14, 12)
            warn_layout.setSpacing(6)

            warn_title = QLabel("⚠  OCR Dependencies Missing")
            warn_title.setStyleSheet("color: #f59e0b; font-weight: 700; font-size: 13px;")
            warn_layout.addWidget(warn_title)

            for line in self._ocr_hint.split("\n"):
                lbl = QLabel(line)
                lbl.setStyleSheet(
                    "color: #fbbf24; font-size: 12px; font-family: 'Menlo', monospace;"
                )
                lbl.setWordWrap(True)
                warn_layout.addWidget(lbl)

            layout.addWidget(warn_card)

        self._drop_zone = FileDropZone("pdf", multiple=False, label="Drop a PDF file here")
        self._drop_zone.files_dropped.connect(self._on_file_dropped)
        self._drop_zone.setFixedHeight(110)
        layout.addWidget(self._drop_zone)

        self._file_lbl = QLabel("")
        self._file_lbl.setStyleSheet("color: #8b5cf6; font-size: 13px; font-weight: 500;")
        self._file_lbl.hide()
        layout.addWidget(self._file_lbl)

        # Settings
        opts_card = QFrame()
        opts_card.setObjectName("Card")
        opts_layout = QVBoxLayout(opts_card)
        opts_layout.setContentsMargins(14, 12, 14, 12)
        opts_layout.setSpacing(10)

        opts_hdr = QLabel("OCR Settings")
        opts_hdr.setObjectName("SectionHeader")
        opts_layout.addWidget(opts_hdr)

        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel("Language:"), 1)
        self._lang_combo = QComboBox()
        for name in LANGUAGES:
            self._lang_combo.addItem(name, LANGUAGES[name])
        self._lang_combo.setFixedWidth(220)
        lang_row.addWidget(self._lang_combo)
        opts_layout.addLayout(lang_row)

        dpi_row = QHBoxLayout()
        dpi_row.addWidget(QLabel("Render DPI:"), 1)
        self._dpi_spin = QSpinBox()
        self._dpi_spin.setRange(150, 600)
        self._dpi_spin.setValue(300)
        self._dpi_spin.setSuffix(" dpi")
        self._dpi_spin.setFixedWidth(100)
        self._dpi_spin.setToolTip("Higher DPI = better accuracy but slower")
        dpi_row.addWidget(self._dpi_spin)
        opts_layout.addLayout(dpi_row)

        self._headers_cb = QCheckBox("Include page headers in output")
        self._headers_cb.setChecked(True)
        opts_layout.addWidget(self._headers_cb)

        layout.addWidget(opts_card)

        # Preview area
        preview_hdr = QLabel("OCR Output Preview")
        preview_hdr.setObjectName("SectionHeader")
        layout.addWidget(preview_hdr)

        self._preview = QPlainTextEdit()
        self._preview.setReadOnly(True)
        self._preview.setMinimumHeight(180)
        self._preview.setPlaceholderText("OCR output will appear here after processing…")
        self._preview.setStyleSheet(
            "font-family: 'Menlo', 'Consolas', monospace; font-size: 12px;"
        )
        layout.addWidget(self._preview, 1)

        # Output
        out_row = QHBoxLayout()
        out_lbl = QLabel("Output:")
        out_lbl.setFixedWidth(60)
        out_lbl.setStyleSheet("color: #94a3b8;")
        self._out_field = QLineEdit()
        self._out_field.setPlaceholderText("output.txt")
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

        self._run_btn = AccentButton("Run OCR")
        self._run_btn.setEnabled(False)
        if not self._ocr_available:
            self._run_btn.setToolTip("Install OCR dependencies first (see above)")
        self._run_btn.clicked.connect(self._on_run)
        bar_layout.addWidget(self._run_btn)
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
        set_auto_output(self._out_field, str(path.with_suffix(".txt")))
        self._run_btn.setEnabled(self._ocr_available)
        self._settings.update_for_file(path)
        ConfigManager.add_recent_file(path)

    def _browse_output(self):
        from PyQt6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Save OCR Text As",
            self._out_field.text() or "output.txt",
            "Text Files (*.txt)"
        )
        if path:
            self._out_field.setText(path)

    def _on_run(self):
        if not self._current_file:
            return
        out_text = self._out_field.text().strip()
        if not out_text:
            self._error_lbl.setText("Please specify an output path.")
            return

        inputs = OCRInput(
            file=self._current_file,
            output=Path(out_text),
            language=self._lang_combo.currentData(),
            dpi=self._dpi_spin.value(),
            include_page_headers=self._headers_cb.isChecked(),
        )
        self._worker_mgr.start(
            run_ocr, inputs,
            title="Running OCR…",
            cancellable=True,
            on_finished=self._on_finished,
            on_error=self._on_error,
        )

    def _on_finished(self, result):
        if result.success:
            pages_text = result.extra.get("pages_text", [])
            if pages_text:
                self._preview.setPlainText("\n\n".join(pages_text[:3]))
            QMessageBox.information(self, "Done", result.message)

    def _on_error(self, msg: str):
        self._error_lbl.setText(msg)
        QMessageBox.critical(self, "Error", msg)
