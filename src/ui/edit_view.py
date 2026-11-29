from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QMessageBox, QLineEdit
)
from PyQt6.QtCore import Qt

from .widgets.drop_zone import FileDropZone
from .widgets.page_thumbnail import ThumbnailGrid
from .widgets.styled_button import AccentButton, GhostButton, IconButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_edit import EditInput, ReorderOp, RotateOp, DeleteOp, apply_edits
from utils.worker import WorkerManager
from utils.file_handler import get_save_pdf_path, auto_name_output, set_auto_output
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager


class EditView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._current_file: Optional[Path] = None
        self._page_count: int = 0
        # Undo/redo hold ThumbnailGrid snapshots: (page_order, rotations).
        # The grid is the single source of truth for the edit; operations are
        # derived from it only when saving.
        self._undo_stack: list = []
        self._redo_stack: list = []
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        # Header row
        hdr_row = QHBoxLayout()
        title = QLabel("Edit Pages")
        title.setObjectName("ViewTitle")
        hdr_row.addWidget(title)
        hdr_row.addStretch()

        # File selector in header
        self._file_indicator = QLabel("No file loaded")
        self._file_indicator.setStyleSheet("color: #475569; font-size: 12px;")
        change_btn = GhostButton("Change File")
        change_btn.setFixedHeight(28)
        change_btn.clicked.connect(self._change_file)
        hdr_row.addWidget(self._file_indicator)
        hdr_row.addWidget(change_btn)
        layout.addLayout(hdr_row)

        # Drop zone (shown when no file)
        self._drop_zone = FileDropZone("pdf", multiple=False, label="Drop a PDF to edit its pages")
        self._drop_zone.files_dropped.connect(self._on_file_dropped)
        layout.addWidget(self._drop_zone)

        # Toolbar
        self._toolbar = QWidget()
        self._toolbar.setObjectName("Toolbar")
        self._toolbar.hide()
        toolbar_layout = QHBoxLayout(self._toolbar)
        toolbar_layout.setContentsMargins(8, 4, 8, 4)
        toolbar_layout.setSpacing(4)

        self._rot_left_btn = IconButton("↺", "Rotate Left 90°")
        self._rot_right_btn = IconButton("↻", "Rotate Right 90°")
        self._delete_btn = IconButton("🗑", "Delete Selected")
        self._undo_btn = IconButton("⟲", "Undo")
        self._redo_btn = IconButton("⟳", "Redo")
        self._sel_all_btn = IconButton("⊠", "Select All")
        self._desel_btn = IconButton("⊟", "Deselect All")

        self._rot_left_btn.clicked.connect(lambda: self._rotate(-90))
        self._rot_right_btn.clicked.connect(lambda: self._rotate(90))
        self._delete_btn.clicked.connect(self._delete_selected)
        self._undo_btn.clicked.connect(self._undo)
        self._redo_btn.clicked.connect(self._redo)
        self._sel_all_btn.clicked.connect(self._select_all)
        self._desel_btn.clicked.connect(self._deselect_all)

        toolbar_layout.addWidget(self._rot_left_btn)
        toolbar_layout.addWidget(self._rot_right_btn)
        toolbar_layout.addWidget(self._delete_btn)
        toolbar_layout.addWidget(self._make_separator())
        toolbar_layout.addWidget(self._undo_btn)
        toolbar_layout.addWidget(self._redo_btn)
        toolbar_layout.addWidget(self._make_separator())
        toolbar_layout.addWidget(self._sel_all_btn)
        toolbar_layout.addWidget(self._desel_btn)

        self._selection_lbl = QLabel("")
        self._selection_lbl.setStyleSheet("color: #8b5cf6; font-size: 12px; margin-left: 8px;")
        toolbar_layout.addWidget(self._selection_lbl)
        toolbar_layout.addStretch()

        layout.addWidget(self._toolbar)

        # Thumbnail grid
        self._thumb_grid = ThumbnailGrid()
        self._thumb_grid.hide()
        self._thumb_grid.selection_changed.connect(self._on_selection_changed)
        layout.addWidget(self._thumb_grid, 1)

        # Bottom row
        bottom_row = QHBoxLayout()

        out_lbl = QLabel("Output:")
        out_lbl.setFixedWidth(55)
        out_lbl.setStyleSheet("color: #94a3b8;")
        self._out_field = QLineEdit()
        self._out_field.setPlaceholderText("Choose output path…")
        browse_btn = GhostButton("Browse")
        browse_btn.setFixedWidth(75)
        browse_btn.clicked.connect(self._browse_output)

        bottom_row.addWidget(out_lbl)
        bottom_row.addWidget(self._out_field, 1)
        bottom_row.addWidget(browse_btn)
        layout.addLayout(bottom_row)

        self._error_lbl = QLabel("")
        self._error_lbl.setStyleSheet("color: #ef4444; font-size: 12px;")
        layout.addWidget(self._error_lbl)

        self._save_btn = AccentButton("Save Edited PDF")
        self._save_btn.setEnabled(False)
        self._save_btn.clicked.connect(self._on_save)
        layout.addWidget(self._save_btn)

    def _make_separator(self) -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setFixedHeight(20)
        sep.setStyleSheet("color: #2d2d5a; margin: 0 4px;")
        return sep

    def _on_file_dropped(self, paths: list):
        if not paths:
            return
        path = paths[0]
        try:
            validate_pdf_file(path)
        except FileValidationError as e:
            self._error_lbl.setText(str(e))
            return
        self._load_file(path)

    def _load_file(self, path: Path):
        self._error_lbl.clear()
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            if reader.is_encrypted and not reader.decrypt(""):
                self._error_lbl.setText(
                    f"'{path.name}' is password-protected. Decrypt it in the Security tool first."
                )
                return
            page_count = len(reader.pages)
        except Exception as e:
            self._error_lbl.setText(f"Cannot read '{path.name}': {e}")
            return
        if page_count == 0:
            self._error_lbl.setText(f"'{path.name}' has no pages.")
            return

        self._current_file = path
        self._page_count = page_count
        ConfigManager.add_recent_file(path)
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._update_history_buttons()

        self._file_indicator.setText(f"{path.name}  ·  {self._page_count} pages")
        self._drop_zone.hide()
        self._toolbar.show()
        self._thumb_grid.show()
        self._thumb_grid.load_pdf(path, self._page_count)
        self._on_selection_changed([])

        set_auto_output(self._out_field, auto_name_output(path, "edited"))

        self._save_btn.setEnabled(True)
        self._settings.update_for_file(path, {"Pages": str(self._page_count)})

    def _change_file(self):
        from PyQt6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, "Select PDF File", "", "PDF Files (*.pdf)")
        if path:
            self._on_file_dropped([Path(path)])

    def _on_selection_changed(self, selected: list):
        count = len(selected)
        if count:
            self._selection_lbl.setText(f"{count} page{'s' if count != 1 else ''} selected")
        else:
            self._selection_lbl.setText("")
        has_sel = count > 0
        self._rot_left_btn.setEnabled(has_sel)
        self._rot_right_btn.setEnabled(has_sel)
        self._delete_btn.setEnabled(has_sel)

    def _push_history(self):
        self._undo_stack.append(self._thumb_grid.get_state())
        self._redo_stack.clear()
        self._update_history_buttons()

    def _update_history_buttons(self):
        self._undo_btn.setEnabled(bool(self._undo_stack))
        self._redo_btn.setEnabled(bool(self._redo_stack))

    def _rotate(self, angle: int):
        if not self._thumb_grid.get_selected():
            return
        self._push_history()
        self._thumb_grid.rotate_selected(angle % 360)

    def _delete_selected(self):
        selected = self._thumb_grid.get_selected()
        if not selected:
            return
        if len(selected) >= len(self._thumb_grid.get_page_order()):
            self._error_lbl.setText("Cannot delete every page — at least one must remain.")
            return
        self._error_lbl.clear()
        self._push_history()
        self._thumb_grid.apply_deletion_to_selected()

    def _undo(self):
        if not self._undo_stack:
            return
        self._redo_stack.append(self._thumb_grid.get_state())
        self._thumb_grid.set_state(self._undo_stack.pop())
        self._update_history_buttons()

    def _redo(self):
        if not self._redo_stack:
            return
        self._undo_stack.append(self._thumb_grid.get_state())
        self._thumb_grid.set_state(self._redo_stack.pop())
        self._update_history_buttons()

    def _select_all(self):
        self._thumb_grid.select_all()

    def _deselect_all(self):
        self._thumb_grid.deselect_all()

    def _browse_output(self):
        if not self._current_file:
            return
        path = get_save_pdf_path(self, str(auto_name_output(self._current_file, "edited")))
        if path:
            self._out_field.setText(str(path))

    def _on_save(self):
        if not self._current_file:
            return
        out_text = self._out_field.text().strip()
        if not out_text:
            self._error_lbl.setText("Please specify an output path.")
            return

        page_order, rotations = self._thumb_grid.get_state()
        # Deleted pages are simply absent from page_order.
        all_ops = [ReorderOp(new_order=page_order)]
        all_ops += [RotateOp(pages=[idx], angle=a) for idx, a in rotations.items() if a and idx in page_order]

        inputs = EditInput(
            file=self._current_file,
            output=Path(out_text),
            operations=all_ops,
        )
        self._worker_mgr.start(
            apply_edits, inputs,
            title="Saving edited PDF…",
            on_finished=self._on_finished,
            on_error=self._on_error,
        )

    def _on_finished(self, result):
        if result.success:
            QMessageBox.information(self, "Done", result.message)

    def _on_error(self, msg: str):
        self._error_lbl.setText(msg)
        QMessageBox.critical(self, "Error", msg)
