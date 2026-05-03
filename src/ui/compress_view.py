from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSlider, QMessageBox
)
from PyQt6.QtCore import Qt

from .widgets.drop_zone import FileDropZone
from .widgets.styled_button import AccentButton, GhostButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_compress import CompressInput, compress_pdf, LEVEL_NAMES
from utils.worker import WorkerManager
from utils.file_handler import get_save_pdf_path, auto_name_output, get_file_size_str
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager


class CompressView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._current_file: Optional[Path] = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(16)

        title = QLabel("Compress PDF")
        title.setObjectName("ViewTitle")
        sub = QLabel("Reduce PDF file size by recompressing images and streams")
        sub.setObjectName("ViewSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        self._drop_zone = FileDropZone("pdf", multiple=False, label="Drop a PDF file here")
        self._drop_zone.files_dropped.connect(self._on_file_dropped)
        layout.addWidget(self._drop_zone)

        self._file_lbl = QLabel("")
        self._file_lbl.setStyleSheet("color: #8b5cf6; font-size: 13px; font-weight: 500;")
        self._file_lbl.hide()
        layout.addWidget(self._file_lbl)

        # Quality slider
        slider_card = QWidget()
        slider_card.setObjectName("Card")
        slider_layout = QVBoxLayout(slider_card)
        slider_layout.setContentsMargins(20, 16, 20, 16)
        slider_layout.setSpacing(10)

        lbl_row = QHBoxLayout()
        lbl_row.addWidget(QLabel("Compression Level"))
        self._level_lbl = QLabel(LEVEL_NAMES[3])
        self._level_lbl.setStyleSheet("color: #8b5cf6; font-weight: 600;")
        lbl_row.addStretch()
        lbl_row.addWidget(self._level_lbl)
        slider_layout.addLayout(lbl_row)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setMinimum(1)
        self._slider.setMaximum(5)
        self._slider.setValue(3)
        self._slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._slider.setTickInterval(1)
        self._slider.valueChanged.connect(self._on_slider_changed)
        slider_layout.addWidget(self._slider)

        # Tick labels
        tick_row = QHBoxLayout()
        for lbl in ["Smallest", "", "Balanced", "", "Best Quality"]:
            l = QLabel(lbl)
            l.setStyleSheet("color: #475569; font-size: 10px;")
            l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tick_row.addWidget(l, 1)
        slider_layout.addLayout(tick_row)

        layout.addWidget(slider_card)

        # Size display
        size_row = QHBoxLayout()
        size_row.setSpacing(16)
        before_card = self._make_size_card("Original Size", "—")
        self._before_lbl = before_card[1]
        after_card = self._make_size_card("Estimated After", "—")
        self._after_lbl = after_card[1]
        size_row.addWidget(before_card[0], 1)
        size_row.addWidget(after_card[0], 1)
        layout.addLayout(size_row)

        layout.addStretch()

        # Output
        out_row = QHBoxLayout()
        out_lbl = QLabel("Output:")
        out_lbl.setFixedWidth(60)
        out_lbl.setStyleSheet("color: #94a3b8;")

        from PyQt6.QtWidgets import QLineEdit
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

        self._compress_btn = AccentButton("Compress PDF")
        self._compress_btn.setEnabled(False)
        self._compress_btn.clicked.connect(self._on_compress)
        layout.addWidget(self._compress_btn)

    def _make_size_card(self, title: str, value: str):
        card = QWidget()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 12, 16, 12)
        card_layout.setSpacing(4)

        title_lbl = QLabel(title)
        title_lbl.setStyleSheet("color: #475569; font-size: 11px; text-transform: uppercase;")

        val_lbl = QLabel(value)
        val_lbl.setStyleSheet("color: #f1f5f9; font-size: 20px; font-weight: 700;")

        card_layout.addWidget(title_lbl)
        card_layout.addWidget(val_lbl)
        return card, val_lbl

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
        self._drop_zone.set_label(f"✓ {path.name}")
        self._file_lbl.setText(path.name)
        self._file_lbl.show()
        self._before_lbl.setText(get_file_size_str(path))
        self._update_estimated_size()

        if not self._out_field.text():
            self._out_field.setText(str(auto_name_output(path, "compressed")))

        self._compress_btn.setEnabled(True)
        self._settings.update_for_file(path)

    def _on_slider_changed(self, value: int):
        self._level_lbl.setText(LEVEL_NAMES[value])
        self._update_estimated_size()

    def _update_estimated_size(self):
        if not self._current_file:
            return
        original = self._current_file.stat().st_size
        level = self._slider.value()
        # Rough estimates based on level
        ratios = {1: 0.3, 2: 0.5, 3: 0.65, 4: 0.80, 5: 0.95}
        estimated = int(original * ratios[level])
        self._after_lbl.setText(get_file_size_str(Path("/dev/null").__class__(b"\x00" * estimated) if False else self._make_fake(estimated)))

    def _make_fake(self, size: int) -> str:
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024:
                return f"~{size:.0f} {unit}"
            size /= 1024
        return f"~{size:.1f} GB"

    def _browse_output(self):
        if not self._current_file:
            return
        path = get_save_pdf_path(self, str(auto_name_output(self._current_file, "compressed")))
        if path:
            self._out_field.setText(str(path))

    def _on_compress(self):
        if not self._current_file:
            return
        out_text = self._out_field.text().strip()
        if not out_text:
            self._error_lbl.setText("Please specify an output path.")
            return

        inputs = CompressInput(
            file=self._current_file,
            output=Path(out_text),
            level=self._slider.value(),
        )
        self._worker_mgr.start(
            compress_pdf, inputs,
            title="Compressing PDF…",
            on_finished=self._on_finished,
            on_error=self._on_error,
        )

    def _on_finished(self, result):
        if result.success:
            self._after_lbl.setText(get_file_size_str(result.output_path))
            self._settings.update_with_result(
                result.message,
                result.file_size_before,
                result.file_size_after,
            )
            QMessageBox.information(self, "Done", result.message)

    def _on_error(self, msg: str):
        self._error_lbl.setText(msg)
        QMessageBox.critical(self, "Error", msg)

    def _update_after_lbl(self, text: str):
        self._after_lbl.setText(text)
