from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTabWidget,
    QLineEdit, QFontComboBox, QSpinBox, QSlider, QButtonGroup,
    QRadioButton, QGridLayout, QGroupBox, QColorDialog, QMessageBox,
    QScrollArea, QSizePolicy, QFrame
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from .widgets.drop_zone import FileDropZone
from .widgets.styled_button import AccentButton, GhostButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_watermark import WatermarkInput, add_watermark
from utils.worker import WorkerManager
from utils.file_handler import get_save_pdf_path, get_open_image_paths, auto_name_output
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager

POSITIONS = [
    ("top_left",      "↖"),
    ("top_center",    "↑"),
    ("top_right",     "↗"),
    ("middle_left",   "←"),
    ("center",        "·"),
    ("middle_right",  "→"),
    ("bottom_left",   "↙"),
    ("bottom_center", "↓"),
    ("bottom_right",  "↘"),
]


class WatermarkView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._current_file: Optional[Path] = None
        self._color_hex = "#808080"
        self._image_path: Optional[Path] = None
        self._setup_ui()

    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Scrollable content area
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

        # Header
        title = QLabel("Add Watermark")
        title.setObjectName("ViewTitle")
        sub = QLabel("Overlay text or image watermarks on your PDF")
        sub.setObjectName("ViewSubtitle")
        layout.addWidget(title)
        layout.addWidget(sub)

        # Drop zone
        self._drop_zone = FileDropZone("pdf", multiple=False, label="Drop a PDF file here")
        self._drop_zone.files_dropped.connect(self._on_file_dropped)
        self._drop_zone.setFixedHeight(110)
        layout.addWidget(self._drop_zone)

        self._file_lbl = QLabel("")
        self._file_lbl.setStyleSheet("color: #8b5cf6; font-size: 13px; font-weight: 500;")
        self._file_lbl.hide()
        layout.addWidget(self._file_lbl)

        # ── Two-column layout: options (left) + position (right) ──
        cols = QHBoxLayout()
        cols.setSpacing(16)

        # ── LEFT: watermark tabs ──
        self._tabs = QTabWidget()
        self._tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        # Text tab
        text_w = QWidget()
        text_l = QVBoxLayout(text_w)
        text_l.setContentsMargins(14, 14, 14, 14)
        text_l.setSpacing(10)

        text_l.addWidget(QLabel("Watermark text:"))
        self._text_input = QLineEdit()
        self._text_input.setPlaceholderText("e.g. CONFIDENTIAL")
        text_l.addWidget(self._text_input)

        # Font row
        font_row = QHBoxLayout()
        font_row.setSpacing(10)

        font_col = QVBoxLayout()
        font_col.setSpacing(4)
        font_col.addWidget(QLabel("Font:"))
        self._font_combo = QFontComboBox()
        self._font_combo.setMaxVisibleItems(8)
        font_col.addWidget(self._font_combo)
        font_row.addLayout(font_col, 3)

        size_col = QVBoxLayout()
        size_col.setSpacing(4)
        size_col.addWidget(QLabel("Size:"))
        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(8, 200)
        self._font_size_spin.setValue(48)
        size_col.addWidget(self._font_size_spin)
        font_row.addLayout(size_col, 1)

        text_l.addLayout(font_row)

        # Color row
        color_row = QHBoxLayout()
        color_row.setSpacing(10)
        color_lbl = QLabel("Color:")
        color_lbl.setFixedWidth(44)
        self._color_btn = GhostButton("■  #808080")
        self._color_btn.setFixedWidth(130)
        self._color_btn.clicked.connect(self._pick_color)
        color_row.addWidget(color_lbl)
        color_row.addWidget(self._color_btn)
        color_row.addStretch()
        text_l.addLayout(color_row)

        # Opacity
        op_row = QHBoxLayout()
        op_row.addWidget(QLabel("Opacity:"))
        self._text_opacity_lbl = QLabel("30%")
        self._text_opacity_lbl.setStyleSheet("color: #8b5cf6; font-weight: 600; min-width: 36px;")
        op_row.addWidget(self._text_opacity_lbl)
        text_l.addLayout(op_row)
        self._text_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._text_opacity_slider.setRange(5, 100)
        self._text_opacity_slider.setValue(30)
        self._text_opacity_slider.valueChanged.connect(
            lambda v: self._text_opacity_lbl.setText(f"{v}%")
        )
        text_l.addWidget(self._text_opacity_slider)

        # Image tab
        img_w = QWidget()
        img_l = QVBoxLayout(img_w)
        img_l.setContentsMargins(14, 14, 14, 14)
        img_l.setSpacing(10)

        img_l.addWidget(QLabel("Image file:"))
        img_pick_row = QHBoxLayout()
        self._img_path_field = QLineEdit()
        self._img_path_field.setPlaceholderText("No image selected…")
        self._img_path_field.setReadOnly(True)
        browse_img_btn = GhostButton("Browse")
        browse_img_btn.setFixedWidth(75)
        browse_img_btn.clicked.connect(self._browse_image)
        img_pick_row.addWidget(self._img_path_field, 1)
        img_pick_row.addWidget(browse_img_btn)
        img_l.addLayout(img_pick_row)

        scale_row = QHBoxLayout()
        scale_row.addWidget(QLabel("Scale:"))
        self._img_scale_lbl = QLabel("40%")
        self._img_scale_lbl.setStyleSheet("color: #8b5cf6; font-weight: 600; min-width: 36px;")
        scale_row.addWidget(self._img_scale_lbl)
        img_l.addLayout(scale_row)
        self._img_scale_slider = QSlider(Qt.Orientation.Horizontal)
        self._img_scale_slider.setRange(10, 100)
        self._img_scale_slider.setValue(40)
        self._img_scale_slider.valueChanged.connect(
            lambda v: self._img_scale_lbl.setText(f"{v}%")
        )
        img_l.addWidget(self._img_scale_slider)

        op2_row = QHBoxLayout()
        op2_row.addWidget(QLabel("Opacity:"))
        self._img_opacity_lbl = QLabel("30%")
        self._img_opacity_lbl.setStyleSheet("color: #8b5cf6; font-weight: 600; min-width: 36px;")
        op2_row.addWidget(self._img_opacity_lbl)
        img_l.addLayout(op2_row)
        self._img_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._img_opacity_slider.setRange(5, 100)
        self._img_opacity_slider.setValue(30)
        self._img_opacity_slider.valueChanged.connect(
            lambda v: self._img_opacity_lbl.setText(f"{v}%")
        )
        img_l.addWidget(self._img_opacity_slider)
        img_l.addStretch()

        self._tabs.addTab(text_w, "Text")
        self._tabs.addTab(img_w, "Image")
        cols.addWidget(self._tabs, 3)

        # ── RIGHT: position picker ──
        pos_frame = QFrame()
        pos_frame.setObjectName("Card")
        pos_frame.setFixedWidth(180)
        pos_frame.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        pos_layout = QVBoxLayout(pos_frame)
        pos_layout.setContentsMargins(12, 12, 12, 12)
        pos_layout.setSpacing(8)

        pos_title = QLabel("Position")
        pos_title.setObjectName("SectionHeader")
        pos_layout.addWidget(pos_title)

        grid = QGridLayout()
        grid.setSpacing(6)
        self._pos_group = QButtonGroup(self)

        for i, (key, symbol) in enumerate(POSITIONS):
            btn = QRadioButton(symbol)
            btn.setProperty("pos_key", key)
            btn.setStyleSheet("font-size: 16px;")
            if key == "center":
                btn.setChecked(True)
            grid.addWidget(btn, i // 3, i % 3)
            self._pos_group.addButton(btn)

        pos_layout.addLayout(grid)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #2d2d5a;")
        pos_layout.addWidget(sep)

        diag_btn = QRadioButton("⤡  Diagonal")
        diag_btn.setProperty("pos_key", "diagonal")
        self._pos_group.addButton(diag_btn)
        pos_layout.addWidget(diag_btn)
        pos_layout.addStretch()

        cols.addWidget(pos_frame, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(cols)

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

        self._error_lbl = QLabel("")
        self._error_lbl.setStyleSheet("color: #ef4444; font-size: 12px;")
        layout.addWidget(self._error_lbl)

        layout.addStretch()

        # Fixed bottom bar for the action button
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(64)
        bottom_bar.setStyleSheet("background: transparent;")
        bar_layout = QHBoxLayout(bottom_bar)
        bar_layout.setContentsMargins(32, 12, 32, 12)

        self._apply_btn = AccentButton("Apply Watermark")
        self._apply_btn.setEnabled(False)
        self._apply_btn.clicked.connect(self._on_apply)
        bar_layout.addWidget(self._apply_btn)

        outer.addWidget(bottom_bar)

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
        self._drop_zone.set_label(f"✓ {path.name}")
        self._file_lbl.setText(path.name)
        self._file_lbl.show()
        self._error_lbl.clear()
        if not self._out_field.text():
            self._out_field.setText(str(auto_name_output(path, "watermarked")))
        self._apply_btn.setEnabled(True)
        self._settings.update_for_file(path)

    def _pick_color(self):
        color = QColorDialog.getColor(QColor(self._color_hex), self, "Choose Color")
        if color.isValid():
            self._color_hex = color.name()
            self._color_btn.setText(f"■  {self._color_hex}")
            text_color = "#000" if color.lightness() > 128 else "#fff"
            self._color_btn.setStyleSheet(
                f"#GhostButton {{ background-color: {self._color_hex}40; "
                f"color: {text_color}; border-color: {self._color_hex}; }}"
            )

    def _browse_image(self):
        paths = get_open_image_paths(self)
        if paths:
            self._image_path = paths[0]
            self._img_path_field.setText(str(self._image_path))

    def _browse_output(self):
        if not self._current_file:
            return
        path = get_save_pdf_path(self, str(auto_name_output(self._current_file, "watermarked")))
        if path:
            self._out_field.setText(str(path))

    def _get_position(self) -> str:
        checked = self._pos_group.checkedButton()
        return checked.property("pos_key") if checked else "center"

    def _on_apply(self):
        if not self._current_file:
            return
        out_text = self._out_field.text().strip()
        if not out_text:
            self._error_lbl.setText("Please specify an output path.")
            return

        mode = "text" if self._tabs.currentIndex() == 0 else "image"
        if mode == "text" and not self._text_input.text().strip():
            self._error_lbl.setText("Please enter watermark text.")
            return
        if mode == "image" and not self._image_path:
            self._error_lbl.setText("Please select an image file.")
            return

        inputs = WatermarkInput(
            file=self._current_file,
            output=Path(out_text),
            mode=mode,
            text=self._text_input.text(),
            font_name=self._font_combo.currentFont().family(),
            font_size=self._font_size_spin.value(),
            color_hex=self._color_hex,
            opacity=self._text_opacity_slider.value() / 100,
            position=self._get_position(),
            image_path=self._image_path,
            image_scale=self._img_scale_slider.value() / 100,
            image_opacity=self._img_opacity_slider.value() / 100,
        )
        self._worker_mgr.start(
            add_watermark, inputs,
            title="Applying watermark…",
            on_finished=self._on_finished,
            on_error=self._on_error,
        )

    def _on_finished(self, result):
        if result.success:
            QMessageBox.information(self, "Done", result.message)

    def _on_error(self, msg: str):
        self._error_lbl.setText(msg)
        QMessageBox.critical(self, "Error", msg)
