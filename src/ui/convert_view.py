from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTabWidget,
    QComboBox, QSpinBox, QLineEdit, QMessageBox
)
from PyQt6.QtCore import Qt

from .widgets.drop_zone import FileDropZone
from .widgets.file_list import DraggableFileList
from .widgets.styled_button import AccentButton, GhostButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_convert import ConvertInput, convert_pdf
from utils.worker import WorkerManager
from utils.file_handler import get_save_directory, get_save_pdf_path, auto_name_output, set_auto_output
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager


class ConvertView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._pdf_file: Optional[Path] = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(16)

        title = QLabel("Convert")
        title.setObjectName("ViewTitle")
        sub = QLabel("Convert between PDF and image formats")
        sub.setObjectName("ViewSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        self._tabs = QTabWidget()

        # ── PDF → Images tab ──────────────────────────────────
        p2i = QWidget()
        p2i_layout = QVBoxLayout(p2i)
        p2i_layout.setContentsMargins(16, 16, 16, 16)
        p2i_layout.setSpacing(12)

        self._pdf_drop = FileDropZone("pdf", multiple=False, label="Drop a PDF file here")
        self._pdf_drop.files_dropped.connect(self._on_pdf_dropped)
        p2i_layout.addWidget(self._pdf_drop)

        self._pdf_lbl = QLabel("")
        self._pdf_lbl.setStyleSheet("color: #8b5cf6; font-size: 13px; font-weight: 500;")
        self._pdf_lbl.hide()
        p2i_layout.addWidget(self._pdf_lbl)

        opts_row = QHBoxLayout()
        opts_row.setSpacing(16)

        fmt_group = QVBoxLayout()
        fmt_group.addWidget(QLabel("Format:"))
        self._fmt_combo = QComboBox()
        self._fmt_combo.addItems(["PNG", "JPEG", "TIFF"])
        fmt_group.addWidget(self._fmt_combo)
        opts_row.addLayout(fmt_group)

        dpi_group = QVBoxLayout()
        dpi_group.addWidget(QLabel("DPI:"))
        self._dpi_spin = QSpinBox()
        self._dpi_spin.setRange(72, 600)
        self._dpi_spin.setValue(150)
        self._dpi_spin.setSuffix(" dpi")
        dpi_group.addWidget(self._dpi_spin)
        opts_row.addLayout(dpi_group)

        out_dir_group = QVBoxLayout()
        out_dir_group.addWidget(QLabel("Output folder:"))
        dir_row = QHBoxLayout()
        self._pdf_out_dir = QLineEdit()
        self._pdf_out_dir.setPlaceholderText("Same as input…")
        browse_dir_btn = GhostButton("Browse")
        browse_dir_btn.setFixedWidth(70)
        browse_dir_btn.clicked.connect(self._browse_p2i_dir)
        dir_row.addWidget(self._pdf_out_dir, 1)
        dir_row.addWidget(browse_dir_btn)
        out_dir_group.addLayout(dir_row)
        opts_row.addLayout(out_dir_group, 2)

        p2i_layout.addLayout(opts_row)
        p2i_layout.addStretch()

        self._p2i_error = QLabel("")
        self._p2i_error.setStyleSheet("color: #ef4444; font-size: 12px;")
        p2i_layout.addWidget(self._p2i_error)

        self._p2i_btn = AccentButton("Convert to Images")
        self._p2i_btn.setEnabled(False)
        self._p2i_btn.clicked.connect(self._on_convert_p2i)
        p2i_layout.addWidget(self._p2i_btn)

        # ── Images → PDF tab ──────────────────────────────────
        i2p = QWidget()
        i2p_layout = QVBoxLayout(i2p)
        i2p_layout.setContentsMargins(16, 16, 16, 16)
        i2p_layout.setSpacing(12)

        self._img_drop = FileDropZone("image", multiple=True, label="Drop image files here")
        self._img_drop.files_dropped.connect(self._on_images_dropped)
        i2p_layout.addWidget(self._img_drop)

        self._img_list = DraggableFileList()
        self._img_list.hide()
        i2p_layout.addWidget(self._img_list, 1)

        i2p_opts = QHBoxLayout()
        i2p_opts.setSpacing(16)

        sz_grp = QVBoxLayout()
        sz_grp.addWidget(QLabel("Page size:"))
        self._page_size_combo = QComboBox()
        self._page_size_combo.addItems(["A4", "Letter", "Auto"])
        sz_grp.addWidget(self._page_size_combo)
        i2p_opts.addLayout(sz_grp)

        out_grp = QVBoxLayout()
        out_grp.addWidget(QLabel("Output file:"))
        out_r = QHBoxLayout()
        self._img_out_field = QLineEdit()
        self._img_out_field.setPlaceholderText("output.pdf")
        browse_out_btn = GhostButton("Browse")
        browse_out_btn.setFixedWidth(70)
        browse_out_btn.clicked.connect(self._browse_i2p_out)
        out_r.addWidget(self._img_out_field, 1)
        out_r.addWidget(browse_out_btn)
        out_grp.addLayout(out_r)
        i2p_opts.addLayout(out_grp, 2)

        i2p_layout.addLayout(i2p_opts)

        self._i2p_error = QLabel("")
        self._i2p_error.setStyleSheet("color: #ef4444; font-size: 12px;")
        i2p_layout.addWidget(self._i2p_error)

        self._i2p_btn = AccentButton("Convert to PDF")
        self._i2p_btn.setEnabled(False)
        self._i2p_btn.clicked.connect(self._on_convert_i2p)
        i2p_layout.addWidget(self._i2p_btn)

        self._tabs.addTab(p2i, "PDF → Images")
        self._tabs.addTab(i2p, "Images → PDF")
        layout.addWidget(self._tabs, 1)

    def _on_pdf_dropped(self, paths: list):
        if not paths:
            return
        path = paths[0]
        try:
            validate_pdf_file(path)
        except FileValidationError as e:
            self._p2i_error.setText(str(e))
            return
        self._pdf_file = path
        ConfigManager.add_recent_file(path)
        self._pdf_drop.set_label(f"✓ {path.name}")
        self._pdf_lbl.setText(path.name)
        self._pdf_lbl.show()
        self._p2i_error.clear()
        set_auto_output(self._pdf_out_dir, str(path.parent))
        self._p2i_btn.setEnabled(True)
        self._settings.update_for_file(path)

    def _on_images_dropped(self, paths: list):
        for p in paths:
            self._img_list.add_file(p)
        if self._img_list.count_files() > 0:
            self._img_drop.hide()
            self._img_list.show()
            self._i2p_btn.setEnabled(True)
        files = self._img_list.get_paths()
        if files:
            # Suggest an absolute path next to the first image; a bare filename
            # would be resolved against the process CWD (often "/" for .app launches).
            set_auto_output(self._img_out_field, Path(files[0]).parent / "images_to_pdf.pdf")

    def _browse_p2i_dir(self):
        path = get_save_directory(self)
        if path:
            self._pdf_out_dir.setText(str(path))

    def _browse_i2p_out(self):
        path = get_save_pdf_path(self, "images.pdf")
        if path:
            self._img_out_field.setText(str(path))

    def _on_convert_p2i(self):
        if not self._pdf_file:
            return
        out_dir = self._pdf_out_dir.text().strip() or str(self._pdf_file.parent)
        inputs = ConvertInput(
            mode="pdf_to_images",
            file=self._pdf_file,
            output_dir=Path(out_dir),
            format=self._fmt_combo.currentText(),
            dpi=self._dpi_spin.value(),
        )
        self._worker_mgr.start(
            convert_pdf, inputs,
            title="Converting PDF to images…",
            on_finished=self._on_finished,
            on_error=lambda msg: self._on_error(msg, self._p2i_error),
        )

    def _on_convert_i2p(self):
        files = self._img_list.get_paths()
        if not files:
            return
        out_text = self._img_out_field.text().strip()
        if not out_text:
            self._i2p_error.setText("Please specify an output file.")
            return
        inputs = ConvertInput(
            mode="images_to_pdf",
            files=files,
            output=Path(out_text),
            page_size=self._page_size_combo.currentText(),
        )
        self._worker_mgr.start(
            convert_pdf, inputs,
            title="Converting images to PDF…",
            on_finished=self._on_finished,
            on_error=lambda msg: self._on_error(msg, self._i2p_error),
        )

    def _on_finished(self, result):
        if result.success:
            QMessageBox.information(self, "Done", result.message)

    def _on_error(self, msg: str, error_lbl: QLabel):
        error_lbl.setText(msg)
        QMessageBox.critical(self, "Error", msg)
