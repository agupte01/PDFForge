from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QSpinBox, QSlider, QLineEdit, QListWidget, QListWidgetItem,
    QProgressBar, QMessageBox, QFrame, QSplitter, QStackedWidget,
    QCheckBox, QSizePolicy, QScrollArea
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QColor

from .widgets.drop_zone import FileDropZone
from .widgets.file_list import DraggableFileList
from .widgets.styled_button import AccentButton, GhostButton, DangerButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_batch import (
    BatchInput, BatchTask, run_batch,
    OP_COMPRESS, OP_WATERMARK, OP_PAGE_NUMBERS, OP_ENCRYPT, OP_EXTRACT_TEXT
)
from utils.worker import WorkerManager
from utils.file_handler import get_save_directory
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager

OPERATIONS = [
    (OP_COMPRESS,     "◈  Compress"),
    (OP_WATERMARK,    "◎  Watermark"),
    (OP_PAGE_NUMBERS, "#  Add Page Numbers"),
    (OP_EXTRACT_TEXT, "≡  Extract Text"),
    (OP_ENCRYPT,      "🔒  Encrypt"),
]

STATUS_ICONS = {
    "pending": "⏳",
    "running": "⚙",
    "done":    "✓",
    "error":   "✗",
    "cancelled": "⊘",
}
STATUS_COLORS = {
    "pending": "#94a3b8",
    "running": "#f59e0b",
    "done":    "#10b981",
    "error":   "#ef4444",
    "cancelled": "#94a3b8",
}


class BatchView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._tasks: list[BatchTask] = []
        self._setup_ui()

    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Header bar
        header = QWidget()
        header.setFixedHeight(60)
        header.setStyleSheet("background: transparent;")
        hdr_layout = QHBoxLayout(header)
        hdr_layout.setContentsMargins(32, 12, 32, 8)
        title = QLabel("Batch Processing")
        title.setObjectName("ViewTitle")
        sub = QLabel("Process multiple PDFs at once with a single operation")
        sub.setObjectName("ViewSubtitle")
        hdr_layout.addWidget(title)
        hdr_layout.addSpacing(16)
        hdr_layout.addWidget(sub, 1)
        outer.addWidget(header)

        # Main splitter
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setContentsMargins(16, 0, 16, 0)

        # ── LEFT PANE ──────────────────────────────────────────
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(8, 8, 8, 8)
        left_layout.setSpacing(10)

        self._drop_zone = FileDropZone("pdf", multiple=True, label="Drop PDF files here")
        self._drop_zone.files_dropped.connect(self._on_files_dropped)
        self._drop_zone.setFixedHeight(90)
        left_layout.addWidget(self._drop_zone)

        self._file_list = DraggableFileList()
        self._file_list.hide()
        # Removing or reordering files must update the queue, otherwise
        # removed files would still be processed.
        self._file_list.order_changed.connect(self._on_file_list_changed)
        left_layout.addWidget(self._file_list, 1)

        list_btns = QHBoxLayout()
        self._add_more_btn = GhostButton("+ Add More")
        self._add_more_btn.hide()
        self._add_more_btn.clicked.connect(self._add_more)
        self._clear_list_btn = GhostButton("Clear")
        self._clear_list_btn.hide()
        self._clear_list_btn.clicked.connect(self._clear_files)
        list_btns.addWidget(self._add_more_btn)
        list_btns.addStretch()
        list_btns.addWidget(self._clear_list_btn)
        left_layout.addLayout(list_btns)

        # Operation selector
        op_card = QFrame()
        op_card.setObjectName("Card")
        op_layout = QVBoxLayout(op_card)
        op_layout.setContentsMargins(12, 10, 12, 10)
        op_layout.setSpacing(10)

        op_hdr = QLabel("Operation")
        op_hdr.setObjectName("SectionHeader")
        op_layout.addWidget(op_hdr)

        self._op_combo = QComboBox()
        for key, label in OPERATIONS:
            self._op_combo.addItem(label, key)
        self._op_combo.currentIndexChanged.connect(self._on_op_changed)
        op_layout.addWidget(self._op_combo)

        # Stacked settings per operation
        self._settings_stack = QStackedWidget()

        # Compress settings
        compress_w = QWidget()
        cl = QVBoxLayout(compress_w)
        cl.setContentsMargins(0, 4, 0, 0)
        cl.setSpacing(6)
        level_row = QHBoxLayout()
        level_row.addWidget(QLabel("Quality level:"))
        self._compress_level = QSlider(Qt.Orientation.Horizontal)
        self._compress_level.setRange(1, 5)
        self._compress_level.setValue(3)
        self._compress_level_lbl = QLabel("3")
        self._compress_level_lbl.setStyleSheet("color:#8b5cf6;font-weight:600;min-width:16px;")
        self._compress_level.valueChanged.connect(
            lambda v: self._compress_level_lbl.setText(str(v))
        )
        level_row.addWidget(self._compress_level)
        level_row.addWidget(self._compress_level_lbl)
        cl.addLayout(level_row)
        self._settings_stack.addWidget(compress_w)

        # Watermark settings
        watermark_w = QWidget()
        wl = QVBoxLayout(watermark_w)
        wl.setContentsMargins(0, 4, 0, 0)
        wl.setSpacing(6)
        wl.addWidget(QLabel("Watermark text:"))
        self._wm_text = QLineEdit()
        self._wm_text.setPlaceholderText("e.g. CONFIDENTIAL")
        wl.addWidget(self._wm_text)
        pos_row = QHBoxLayout()
        pos_row.addWidget(QLabel("Position:"))
        self._wm_pos = QComboBox()
        self._wm_pos.addItems(["center", "bottom_center", "top_center", "diagonal"])
        pos_row.addWidget(self._wm_pos)
        wl.addLayout(pos_row)
        self._settings_stack.addWidget(watermark_w)

        # Page numbers settings
        pagenum_w = QWidget()
        pl = QVBoxLayout(pagenum_w)
        pl.setContentsMargins(0, 4, 0, 0)
        pl.setSpacing(6)
        fmt_row = QHBoxLayout()
        fmt_row.addWidget(QLabel("Format:"))
        self._pn_fmt = QComboBox()
        self._pn_fmt.addItems(["n", "Page n", "n / total"])
        fmt_row.addWidget(self._pn_fmt)
        pl.addLayout(fmt_row)
        start_row = QHBoxLayout()
        start_row.addWidget(QLabel("Start at:"))
        self._pn_start = QSpinBox()
        self._pn_start.setRange(1, 9999)
        self._pn_start.setValue(1)
        start_row.addWidget(self._pn_start)
        start_row.addStretch()
        pl.addLayout(start_row)
        self._settings_stack.addWidget(pagenum_w)

        # Extract text settings (no options needed)
        extract_w = QWidget()
        el = QVBoxLayout(extract_w)
        el.setContentsMargins(0, 4, 0, 0)
        info = QLabel("Extracts text from each PDF\nand saves a .txt file alongside it.")
        info.setStyleSheet("color:#475569;font-size:12px;")
        el.addWidget(info)
        self._settings_stack.addWidget(extract_w)

        # Encrypt settings
        encrypt_w = QWidget()
        encl = QVBoxLayout(encrypt_w)
        encl.setContentsMargins(0, 4, 0, 0)
        encl.setSpacing(6)
        encl.addWidget(QLabel("User password:"))
        self._enc_user_pw = QLineEdit()
        self._enc_user_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self._enc_user_pw.setPlaceholderText("Password for all files")
        encl.addWidget(self._enc_user_pw)
        self._settings_stack.addWidget(encrypt_w)

        op_layout.addWidget(self._settings_stack)
        left_layout.addWidget(op_card)

        # Output dir
        out_card = QFrame()
        out_card.setObjectName("Card")
        out_layout = QVBoxLayout(out_card)
        out_layout.setContentsMargins(12, 10, 12, 10)
        out_layout.setSpacing(6)

        out_hdr = QLabel("Output Directory")
        out_hdr.setObjectName("SectionHeader")
        out_layout.addWidget(out_hdr)

        out_row = QHBoxLayout()
        self._out_dir_field = QLineEdit()
        self._out_dir_field.setPlaceholderText("Same folder as each input file")
        self._out_dir_field.editingFinished.connect(self._rebuild_queue)
        browse_btn = GhostButton("Browse")
        browse_btn.setFixedWidth(75)
        browse_btn.clicked.connect(self._browse_out_dir)
        out_row.addWidget(self._out_dir_field, 1)
        out_row.addWidget(browse_btn)
        out_layout.addLayout(out_row)

        left_layout.addWidget(out_card)

        self._left_error = QLabel("")
        self._left_error.setStyleSheet("color:#ef4444;font-size:12px;")
        left_layout.addWidget(self._left_error)

        splitter.addWidget(left)

        # ── RIGHT PANE ─────────────────────────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 8, 8, 8)
        right_layout.setSpacing(10)

        queue_hdr = QHBoxLayout()
        queue_title = QLabel("Task Queue")
        queue_title.setObjectName("SectionHeader")
        queue_hdr.addWidget(queue_title)
        queue_hdr.addStretch()
        self._task_count_lbl = QLabel("0 tasks")
        self._task_count_lbl.setStyleSheet("color:#475569;font-size:12px;")
        queue_hdr.addWidget(self._task_count_lbl)
        right_layout.addLayout(queue_hdr)

        self._task_list = QListWidget()
        self._task_list.setStyleSheet(
            "QListWidget { font-size: 12px; } "
            "QListWidget::item { padding: 6px 8px; border-bottom: 1px solid #2d2d5a; }"
        )
        right_layout.addWidget(self._task_list, 1)

        self._overall_lbl = QLabel("Ready")
        self._overall_lbl.setStyleSheet("color:#94a3b8;font-size:12px;")
        right_layout.addWidget(self._overall_lbl)

        self._overall_bar = QProgressBar()
        self._overall_bar.setRange(0, 100)
        self._overall_bar.setValue(0)
        self._overall_bar.setTextVisible(False)
        self._overall_bar.setFixedHeight(6)
        right_layout.addWidget(self._overall_bar)

        splitter.addWidget(right)
        splitter.setSizes([420, 320])
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)

        outer.addWidget(splitter, 1)

        # Bottom bar
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(64)
        bar_layout = QHBoxLayout(bottom_bar)
        bar_layout.setContentsMargins(32, 12, 32, 12)
        bar_layout.setSpacing(12)

        self._clear_queue_btn = GhostButton("Clear Queue")
        self._clear_queue_btn.clicked.connect(self._clear_queue)

        self._run_btn = AccentButton("▶  Run Batch")
        self._run_btn.setEnabled(False)
        self._run_btn.clicked.connect(self._on_run)

        bar_layout.addWidget(self._clear_queue_btn)
        bar_layout.addStretch()
        bar_layout.addWidget(self._run_btn)
        outer.addWidget(bottom_bar)

    # ── File management ────────────────────────────────────────

    def _on_files_dropped(self, paths: list):
        added = 0
        for path in paths:
            try:
                validate_pdf_file(path)
                self._file_list.add_file(path)
                ConfigManager.add_recent_file(path)
                added += 1
            except FileValidationError:
                pass
        if added:
            self._drop_zone.hide()
            self._file_list.show()
            self._add_more_btn.show()
            self._clear_list_btn.show()
            self._rebuild_queue()

    def _on_file_list_changed(self, paths: list):
        if not paths:
            self._clear_files()
        else:
            self._rebuild_queue()

    def _add_more(self):
        self._drop_zone._open_dialog()

    def _clear_files(self):
        self._file_list.clear_all()
        self._file_list.hide()
        self._add_more_btn.hide()
        self._clear_list_btn.hide()
        self._drop_zone.show()
        self._rebuild_queue()

    def _on_op_changed(self, idx: int):
        self._settings_stack.setCurrentIndex(idx)
        self._rebuild_queue()

    def _rebuild_queue(self):
        files = self._file_list.get_paths()
        op_key = self._op_combo.currentData()
        out_dir_text = self._out_dir_field.text().strip()

        self._task_list.clear()
        self._tasks = []

        for path in files:
            out_dir = Path(out_dir_text) if out_dir_text else path.parent
            settings = self._get_settings_dict(op_key)
            task = BatchTask(file=path, operation=op_key, settings=settings, output_dir=out_dir)
            self._tasks.append(task)

            item = QListWidgetItem(f"{STATUS_ICONS['pending']}  {path.name}")
            item.setForeground(QColor(STATUS_COLORS["pending"]))
            item.setSizeHint(QSize(0, 36))
            self._task_list.addItem(item)

        count = len(self._tasks)
        self._task_count_lbl.setText(f"{count} task{'s' if count != 1 else ''}")
        self._run_btn.setEnabled(count > 0)
        self._overall_bar.setValue(0)
        self._overall_lbl.setText("Ready" if count else "Add files to begin")

    def _get_settings_dict(self, op_key: str) -> dict:
        if op_key == OP_COMPRESS:
            return {"level": self._compress_level.value()}
        elif op_key == OP_WATERMARK:
            return {
                "mode": "text",
                "text": self._wm_text.text() or "WATERMARK",
                "position": self._wm_pos.currentText(),
                "opacity": 0.3,
                "font_size": 48,
            }
        elif op_key == OP_PAGE_NUMBERS:
            return {
                "fmt": self._pn_fmt.currentText(),
                "position": "bottom_center",
                "start_number": self._pn_start.value(),
            }
        elif op_key == OP_EXTRACT_TEXT:
            return {}
        elif op_key == OP_ENCRYPT:
            return {
                "user_password": self._enc_user_pw.text(),
                "owner_password": "",
            }
        return {}

    def _browse_out_dir(self):
        path = get_save_directory(self)
        if path:
            self._out_dir_field.setText(str(path))
            self._rebuild_queue()

    def _clear_queue(self):
        self._tasks.clear()
        self._task_list.clear()
        self._task_count_lbl.setText("0 tasks")
        self._overall_bar.setValue(0)
        self._overall_lbl.setText("Queue cleared")
        self._run_btn.setEnabled(False)

    # ── Run ────────────────────────────────────────────────────

    def _on_run(self):
        if not self._tasks:
            return

        # Validate encrypt passwords
        op_key = self._op_combo.currentData()
        if op_key == OP_ENCRYPT and not self._enc_user_pw.text():
            self._left_error.setText("Please enter a password for encryption.")
            return
        self._left_error.clear()

        out_dir_text = self._out_dir_field.text().strip()
        if out_dir_text and not Path(out_dir_text).is_dir():
            self._left_error.setText(f"Output directory does not exist: {out_dir_text}")
            return

        # Refresh settings and output dir in tasks before running (the user may
        # have changed them since the queue was built).
        for task in self._tasks:
            task.status = "pending"
            task.error_msg = ""
            task.settings = self._get_settings_dict(task.operation)
            task.output_dir = Path(out_dir_text) if out_dir_text else task.file.parent

        self._update_task_icons()
        self._run_btn.setEnabled(False)

        inputs = BatchInput(tasks=self._tasks, stop_on_error=False)
        self._worker_mgr.start(
            run_batch, inputs,
            title="Running batch…",
            cancellable=True,
            on_progress=self._on_progress,
            on_finished=self._on_finished,
            on_error=self._on_error,
        )

    def _on_progress(self, pct: int, msg: str):
        self._overall_bar.setValue(pct)
        self._overall_lbl.setText(msg)
        self._update_task_icons()

    def _update_task_icons(self):
        for i, task in enumerate(self._tasks):
            item = self._task_list.item(i)
            if item:
                icon = STATUS_ICONS.get(task.status, "⏳")
                suffix = f"  — {task.error_msg}" if task.status == "error" and task.error_msg else ""
                item.setText(f"{icon}  {task.file.name}{suffix}")
                item.setForeground(QColor(STATUS_COLORS.get(task.status, "#94a3b8")))

    def _on_finished(self, result):
        self._update_task_icons()
        self._overall_bar.setValue(100)
        completed = result.extra.get("completed", 0)
        failed = result.extra.get("failed", 0)
        total = completed + failed
        self._overall_lbl.setText(f"Done — {completed}/{total} succeeded")
        self._run_btn.setEnabled(True)

        if failed:
            QMessageBox.warning(
                self, "Batch Complete",
                f"{completed} succeeded, {failed} failed.\n\n"
                "Failed tasks are shown in red in the queue."
            )
        else:
            QMessageBox.information(self, "Done", result.message)

    def _on_error(self, msg: str):
        self._update_task_icons()
        self._run_btn.setEnabled(True)
        if "cancelled" in msg.lower():
            done = sum(1 for t in self._tasks if t.status == "done")
            self._overall_lbl.setText(f"Cancelled — {done} task(s) finished before stopping")
            return
        self._left_error.setText(msg)
        QMessageBox.critical(self, "Error", msg)
