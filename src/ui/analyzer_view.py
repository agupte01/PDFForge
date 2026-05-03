from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QCheckBox,
    QLineEdit, QMessageBox, QFrame, QScrollArea, QSizePolicy,
    QGridLayout
)
from PyQt6.QtCore import Qt

from .widgets.drop_zone import FileDropZone
from .widgets.styled_button import AccentButton, GhostButton, DangerButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_analyzer import (
    AnalyzerInput, CleanMetadataInput, PDFMetadata,
    analyze_pdf, clean_metadata
)
from utils.worker import WorkerManager
from utils.file_handler import get_save_pdf_path, auto_name_output, get_file_size_str
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


class AnalyzerView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._current_file: Optional[Path] = None
        self._metadata: Optional[PDFMetadata] = None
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

        title = QLabel("File Analyzer")
        title.setObjectName("ViewTitle")
        sub = QLabel("Inspect metadata, detect content type, and clean sensitive information")
        sub.setObjectName("ViewSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        self._drop_zone = FileDropZone("pdf", multiple=False, label="Drop a PDF file here")
        self._drop_zone.files_dropped.connect(self._on_file_dropped)
        self._drop_zone.setFixedHeight(100)
        layout.addWidget(self._drop_zone)

        self._file_lbl = QLabel("")
        self._file_lbl.setStyleSheet("color: #8b5cf6; font-size: 13px; font-weight: 500;")
        self._file_lbl.hide()
        layout.addWidget(self._file_lbl)

        # Two-column info area
        info_row = QHBoxLayout()
        info_row.setSpacing(16)

        # LEFT: file info
        self._info_card = QFrame()
        self._info_card.setObjectName("Card")
        self._info_layout = QVBoxLayout(self._info_card)
        self._info_layout.setContentsMargins(14, 12, 14, 12)
        self._info_layout.setSpacing(6)
        info_hdr = QLabel("File Information")
        info_hdr.setObjectName("SectionHeader")
        self._info_layout.addWidget(info_hdr)

        self._info_rows: dict[str, QLabel] = {}
        for key in ["Name", "Size", "Pages", "PDF Version", "Encrypted", "Has Text", "Scanned"]:
            row = QHBoxLayout()
            key_lbl = QLabel(key + ":")
            key_lbl.setObjectName("InfoKey")
            key_lbl.setFixedWidth(90)
            val_lbl = QLabel("—")
            val_lbl.setObjectName("InfoValue")
            val_lbl.setWordWrap(True)
            self._info_rows[key] = val_lbl
            row.addWidget(key_lbl)
            row.addWidget(val_lbl, 1)
            self._info_layout.addLayout(row)

        self._info_layout.addStretch()
        info_row.addWidget(self._info_card, 1)

        # RIGHT: metadata
        self._meta_card = QFrame()
        self._meta_card.setObjectName("Card")
        self._meta_layout = QVBoxLayout(self._meta_card)
        self._meta_layout.setContentsMargins(14, 12, 14, 12)
        self._meta_layout.setSpacing(6)
        meta_hdr = QLabel("Metadata")
        meta_hdr.setObjectName("SectionHeader")
        self._meta_layout.addWidget(meta_hdr)

        self._meta_rows: dict[str, QLabel] = {}
        for key in ["Title", "Author", "Subject", "Keywords", "Creator", "Producer", "Created", "Modified"]:
            row = QHBoxLayout()
            key_lbl = QLabel(key + ":")
            key_lbl.setObjectName("InfoKey")
            key_lbl.setFixedWidth(70)
            val_lbl = QLabel("—")
            val_lbl.setObjectName("InfoValue")
            val_lbl.setWordWrap(True)
            val_lbl.setMaximumWidth(220)
            self._meta_rows[key] = val_lbl
            row.addWidget(key_lbl)
            row.addWidget(val_lbl, 1)
            self._meta_layout.addLayout(row)

        self._meta_layout.addStretch()
        info_row.addWidget(self._meta_card, 1)
        layout.addLayout(info_row)

        # Metadata cleaner
        clean_card = QFrame()
        clean_card.setObjectName("Card")
        clean_layout = QVBoxLayout(clean_card)
        clean_layout.setContentsMargins(14, 12, 14, 12)
        clean_layout.setSpacing(10)

        clean_hdr = QLabel("Clean Metadata")
        clean_hdr.setObjectName("SectionHeader")
        clean_layout.addWidget(clean_hdr)

        clean_hint = QLabel("Select fields to remove and save a cleaned copy:")
        clean_hint.setStyleSheet("color: #475569; font-size: 12px;")
        clean_layout.addWidget(clean_hint)

        cb_grid = QGridLayout()
        cb_grid.setHorizontalSpacing(24)
        cb_grid.setVerticalSpacing(6)

        self._cb_title   = QCheckBox("Title")
        self._cb_author  = QCheckBox("Author")
        self._cb_subject = QCheckBox("Subject")
        self._cb_keywords = QCheckBox("Keywords")
        self._cb_creator = QCheckBox("Creator app")
        self._cb_producer = QCheckBox("Producer")
        self._cb_dates   = QCheckBox("Dates")

        for cb in [self._cb_title, self._cb_author, self._cb_subject,
                   self._cb_keywords, self._cb_creator, self._cb_producer, self._cb_dates]:
            cb.setChecked(True)

        cb_grid.addWidget(self._cb_title,    0, 0)
        cb_grid.addWidget(self._cb_author,   0, 1)
        cb_grid.addWidget(self._cb_subject,  0, 2)
        cb_grid.addWidget(self._cb_keywords, 1, 0)
        cb_grid.addWidget(self._cb_creator,  1, 1)
        cb_grid.addWidget(self._cb_producer, 1, 2)
        cb_grid.addWidget(self._cb_dates,    2, 0)
        clean_layout.addLayout(cb_grid)

        out_row = QHBoxLayout()
        out_lbl = QLabel("Output:")
        out_lbl.setFixedWidth(55)
        out_lbl.setStyleSheet("color: #94a3b8;")
        self._clean_out_field = QLineEdit()
        self._clean_out_field.setPlaceholderText("Choose output path…")
        browse_btn = GhostButton("Browse")
        browse_btn.setFixedWidth(75)
        browse_btn.clicked.connect(self._browse_clean_output)
        out_row.addWidget(out_lbl)
        out_row.addWidget(self._clean_out_field, 1)
        out_row.addWidget(browse_btn)
        clean_layout.addLayout(out_row)

        self._clean_btn = DangerButton("Clean & Save")
        self._clean_btn.setEnabled(False)
        self._clean_btn.clicked.connect(self._on_clean)
        clean_layout.addWidget(self._clean_btn)

        layout.addWidget(clean_card)

        self._error_lbl = QLabel("")
        self._error_lbl.setStyleSheet("color: #ef4444; font-size: 12px;")
        layout.addWidget(self._error_lbl)
        layout.addStretch()

        # Bottom bar
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(64)
        bar_layout = QHBoxLayout(bottom_bar)
        bar_layout.setContentsMargins(32, 12, 32, 12)

        self._analyze_btn = AccentButton("Analyze")
        self._analyze_btn.setEnabled(False)
        self._analyze_btn.clicked.connect(self._on_analyze)
        bar_layout.addWidget(self._analyze_btn)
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
        if not self._clean_out_field.text():
            self._clean_out_field.setText(str(auto_name_output(path, "cleaned")))
        self._analyze_btn.setEnabled(True)
        ConfigManager.add_recent_file(path)
        self._on_analyze()

    def _on_analyze(self):
        if not self._current_file:
            return
        inputs = AnalyzerInput(file=self._current_file)
        self._worker_mgr.start(
            analyze_pdf, inputs,
            title="Analyzing PDF…",
            on_finished=self._on_analysis_done,
            on_error=self._on_error,
        )

    def _on_analysis_done(self, result):
        if not result.success:
            return
        meta: PDFMetadata = result.extra.get("metadata")
        if not meta:
            return
        self._metadata = meta

        def bool_str(b): return "Yes" if b else "No"
        def val(s): return s if s else "—"

        self._info_rows["Name"].setText(self._current_file.name)
        self._info_rows["Size"].setText(_fmt_size(meta.file_size))
        self._info_rows["Pages"].setText(str(meta.page_count))
        self._info_rows["PDF Version"].setText(val(meta.pdf_version))
        self._info_rows["Encrypted"].setText(bool_str(meta.is_encrypted))

        self._info_rows["Has Text"].setText(
            "✓ Yes" if meta.has_text else ("✗ No" if not meta.is_encrypted else "—")
        )
        self._info_rows["Scanned"].setText(
            "⚠ Likely" if meta.is_scanned else ("No" if not meta.is_encrypted else "—")
        )

        self._meta_rows["Title"].setText(val(meta.title))
        self._meta_rows["Author"].setText(val(meta.author))
        self._meta_rows["Subject"].setText(val(meta.subject))
        self._meta_rows["Keywords"].setText(val(meta.keywords))
        self._meta_rows["Creator"].setText(val(meta.creator))
        self._meta_rows["Producer"].setText(val(meta.producer))
        self._meta_rows["Created"].setText(val(meta.creation_date[:16] if meta.creation_date else ""))
        self._meta_rows["Modified"].setText(val(meta.mod_date[:16] if meta.mod_date else ""))

        self._clean_btn.setEnabled(True)
        self._settings.update_for_file(self._current_file, {
            "Pages": str(meta.page_count),
            "Has Text": "Yes" if meta.has_text else "No",
        })

    def _browse_clean_output(self):
        if not self._current_file:
            return
        path = get_save_pdf_path(self, str(auto_name_output(self._current_file, "cleaned")))
        if path:
            self._clean_out_field.setText(str(path))

    def _on_clean(self):
        if not self._current_file:
            return
        out_text = self._clean_out_field.text().strip()
        if not out_text:
            self._error_lbl.setText("Please specify an output path.")
            return
        inputs = CleanMetadataInput(
            file=self._current_file,
            output=Path(out_text),
            clear_title=self._cb_title.isChecked(),
            clear_author=self._cb_author.isChecked(),
            clear_subject=self._cb_subject.isChecked(),
            clear_keywords=self._cb_keywords.isChecked(),
            clear_creator=self._cb_creator.isChecked(),
            clear_producer=self._cb_producer.isChecked(),
            clear_dates=self._cb_dates.isChecked(),
        )
        self._worker_mgr.start(
            clean_metadata, inputs,
            title="Cleaning metadata…",
            on_finished=lambda r: QMessageBox.information(self, "Done", r.message) if r.success else None,
            on_error=self._on_error,
        )

    def _on_error(self, msg: str):
        self._error_lbl.setText(msg)
        QMessageBox.critical(self, "Error", msg)
