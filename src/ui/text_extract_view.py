from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QCheckBox,
    QLineEdit, QPlainTextEdit, QMessageBox, QFrame, QScrollArea
)
from PyQt6.QtCore import Qt

from .widgets.drop_zone import FileDropZone
from .widgets.styled_button import AccentButton, GhostButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_text_extract import TextExtractionInput, extract_text, extract_text_preview
from utils.worker import WorkerManager
from utils.file_handler import set_auto_output
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager


def _preview_job(path: Path, progress_cb) -> tuple:
    """Background job for the quick preview; returns (path, text, has_text)."""
    text, has_text = extract_text_preview(path)
    return path, text, has_text


class TextExtractView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._current_file: Optional[Path] = None
        # Separate manager (no overlay) so the preview never blocks the UI and
        # shares the safe thread lifecycle used by every other operation.
        self._preview_mgr = WorkerManager()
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

        title = QLabel("Extract Text")
        title.setObjectName("ViewTitle")
        sub = QLabel("Extract selectable text from PDFs and export to .txt")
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

        # Options
        opts_card = QFrame()
        opts_card.setObjectName("Card")
        opts_layout = QVBoxLayout(opts_card)
        opts_layout.setContentsMargins(14, 12, 14, 12)
        opts_layout.setSpacing(8)

        opts_hdr = QLabel("Options")
        opts_hdr.setObjectName("SectionHeader")
        opts_layout.addWidget(opts_hdr)

        self._headers_cb = QCheckBox("Include page headers in output  (--- Page 1 ---)")
        self._headers_cb.setChecked(True)
        opts_layout.addWidget(self._headers_cb)

        layout.addWidget(opts_card)

        # Preview area
        preview_hdr = QLabel("Preview (first 3 pages)")
        preview_hdr.setObjectName("SectionHeader")
        layout.addWidget(preview_hdr)

        self._preview = QPlainTextEdit()
        self._preview.setReadOnly(True)
        self._preview.setMinimumHeight(200)
        self._preview.setPlaceholderText("Load a PDF to preview extracted text…")
        self._preview.setStyleSheet(
            "font-family: 'Menlo', 'Consolas', monospace; font-size: 12px;"
        )
        layout.addWidget(self._preview, 1)

        self._scan_warn = QLabel("")
        self._scan_warn.setStyleSheet(
            "color: #f59e0b; font-size: 12px; font-weight: 500;"
        )
        self._scan_warn.hide()
        layout.addWidget(self._scan_warn)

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

        # Bottom bar
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(64)
        bar_layout = QHBoxLayout(bottom_bar)
        bar_layout.setContentsMargins(32, 12, 32, 12)
        bar_layout.setSpacing(12)

        self._preview_btn = GhostButton("Preview")
        self._preview_btn.setEnabled(False)
        self._preview_btn.clicked.connect(self._run_preview)

        self._extract_btn = AccentButton("Extract & Save")
        self._extract_btn.setEnabled(False)
        self._extract_btn.clicked.connect(self._on_extract)

        bar_layout.addWidget(self._preview_btn)
        bar_layout.addWidget(self._extract_btn)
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
        self._scan_warn.hide()
        out = path.with_suffix(".txt")
        set_auto_output(self._out_field, str(out))
        self._preview_btn.setEnabled(True)
        self._extract_btn.setEnabled(True)
        self._settings.update_for_file(path)
        ConfigManager.add_recent_file(path)
        self._run_preview()

    def _run_preview(self):
        if not self._current_file:
            return
        self._preview.setPlainText("Extracting preview…")
        if self._preview_mgr.is_running():
            return  # _on_preview_result re-runs it for the newest file
        self._preview_mgr.start(_preview_job, self._current_file, on_finished=self._on_preview_result)

    def _on_preview_result(self, result):
        path, text, has_text = result
        if path != self._current_file:
            self._run_preview()  # a different file was dropped while this ran
            return
        self._on_preview_done(text, has_text)

    def _on_preview_done(self, text: str, has_text: bool):
        self._preview.setPlainText(text if text.strip() else "(No selectable text found)")
        if not has_text:
            self._scan_warn.setText(
                "⚠  This PDF appears to be scanned — no selectable text detected. Try OCR instead."
            )
            self._scan_warn.show()
        else:
            self._scan_warn.hide()

    def _browse_output(self):
        from PyQt6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Text As", self._out_field.text() or "output.txt",
            "Text Files (*.txt)"
        )
        if path:
            self._out_field.setText(path)

    def _on_extract(self):
        if not self._current_file:
            return
        out_text = self._out_field.text().strip()
        if not out_text:
            self._error_lbl.setText("Please specify an output path.")
            return

        inputs = TextExtractionInput(
            file=self._current_file,
            output=Path(out_text),
            include_page_headers=self._headers_cb.isChecked(),
        )
        self._worker_mgr.start(
            extract_text, inputs,
            title="Extracting text…",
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
