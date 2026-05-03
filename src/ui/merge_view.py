from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox
)
from PyQt6.QtCore import Qt

from .widgets.drop_zone import FileDropZone
from .widgets.file_list import DraggableFileList
from .widgets.styled_button import AccentButton, GhostButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_merge import MergeInput, merge_pdfs
from utils.worker import WorkerManager
from utils.file_handler import get_save_pdf_path, auto_name_output
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager


class MergeView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._output_path: Optional[Path] = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(16)

        # Header
        title = QLabel("Merge PDFs")
        title.setObjectName("ViewTitle")
        sub = QLabel("Combine multiple PDF files into one document")
        sub.setObjectName("ViewSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        # Drop zone (shown when list is empty)
        self._drop_zone = FileDropZone("pdf", multiple=True, label="Drop PDF files here")
        self._drop_zone.files_dropped.connect(self._on_files_dropped)
        layout.addWidget(self._drop_zone)

        # File list (shown after files added)
        self._file_list = DraggableFileList()
        self._file_list.hide()
        self._file_list.order_changed.connect(self._on_order_changed)
        layout.addWidget(self._file_list, 1)

        # Add more button (shown alongside file list)
        self._add_more_btn = GhostButton("+ Add More Files")
        self._add_more_btn.hide()
        self._add_more_btn.clicked.connect(self._add_more)

        # Clear button
        self._clear_btn = GhostButton("Clear All")
        self._clear_btn.hide()
        self._clear_btn.clicked.connect(self._clear)

        btn_row = QHBoxLayout()
        btn_row.addWidget(self._add_more_btn)
        btn_row.addStretch()
        btn_row.addWidget(self._clear_btn)
        layout.addLayout(btn_row)

        # Output row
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

        # Error label
        self._error_lbl = QLabel("")
        self._error_lbl.setStyleSheet("color: #ef4444; font-size: 12px;")
        layout.addWidget(self._error_lbl)

        # Merge button
        self._merge_btn = AccentButton("Merge PDFs")
        self._merge_btn.setEnabled(False)
        self._merge_btn.clicked.connect(self._on_merge)
        layout.addWidget(self._merge_btn)

    def _on_files_dropped(self, paths: list):
        for p in paths:
            try:
                validate_pdf_file(p)
                self._file_list.add_file(p)
                ConfigManager.add_recent_file(p)
            except FileValidationError as e:
                self._show_error(str(e))
                return
        self._update_ui_state()

    def _on_order_changed(self, paths: list):
        self._update_ui_state()

    def _add_more(self):
        drop = FileDropZone("pdf", multiple=True)
        drop.files_dropped.connect(self._on_files_dropped)
        drop._open_dialog()

    def _clear(self):
        self._file_list.clear_all()
        self._update_ui_state()

    def _update_ui_state(self):
        count = self._file_list.count_files()
        has_files = count >= 1

        if has_files:
            self._drop_zone.hide()
            self._file_list.show()
            self._add_more_btn.show()
            self._clear_btn.show()
        else:
            self._drop_zone.show()
            self._file_list.hide()
            self._add_more_btn.hide()
            self._clear_btn.hide()

        can_merge = count >= 2 and bool(self._out_field.text().strip())
        self._merge_btn.setEnabled(can_merge)
        self._error_lbl.clear()

        if count >= 2 and not self._out_field.text().strip():
            files = self._file_list.get_paths()
            if files:
                suggested = auto_name_output(files[0], "merged")
                self._out_field.setText(str(suggested))
                self._merge_btn.setEnabled(True)

        if count == 1:
            self._error_lbl.setText("Add at least one more PDF to merge.")

        # Update settings panel
        files = self._file_list.get_paths()
        if files:
            self._settings.update_for_file(
                files[0],
                {"Files": str(count), "tip": "Drag to reorder files before merging."}
            )

    def _browse_output(self):
        files = self._file_list.get_paths()
        suggested = str(auto_name_output(files[0], "merged")) if files else "merged.pdf"
        path = get_save_pdf_path(self, suggested_name=suggested)
        if path:
            self._out_field.setText(str(path))
            self._update_ui_state()

    def _show_error(self, msg: str):
        self._error_lbl.setText(msg)

    def _on_merge(self):
        files = self._file_list.get_paths()
        out_text = self._out_field.text().strip()
        if not out_text:
            self._show_error("Please specify an output path.")
            return

        output = Path(out_text)
        inputs = MergeInput(files=files, output=output)

        self._worker_mgr.start(
            merge_pdfs, inputs,
            title="Merging PDFs…",
            on_finished=self._on_finished,
            on_error=self._on_error,
        )

    def _on_finished(self, result):
        if result.success:
            self._settings.update_with_result(
                result.message,
                result.file_size_before,
                result.file_size_after,
            )
            QMessageBox.information(self, "Done", result.message)

    def _on_error(self, msg: str):
        self._show_error(msg)
        QMessageBox.critical(self, "Error", msg)
