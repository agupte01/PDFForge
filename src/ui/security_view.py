from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTabWidget,
    QLineEdit, QComboBox, QCheckBox, QMessageBox,
    QGridLayout, QScrollArea, QFrame, QSizePolicy
)
from PyQt6.QtCore import Qt

from .widgets.drop_zone import FileDropZone
from .widgets.styled_button import AccentButton, GhostButton, IconButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_security import SecurityInput, process_security
from utils.worker import WorkerManager
from utils.file_handler import get_save_pdf_path, auto_name_output
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager


class PasswordField(QWidget):
    def __init__(self, placeholder: str = "Password", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self._field = QLineEdit()
        self._field.setPlaceholderText(placeholder)
        self._field.setEchoMode(QLineEdit.EchoMode.Password)

        self._toggle = IconButton("👁")
        self._toggle.setFixedSize(32, 36)
        self._toggle.setCheckable(True)
        self._toggle.clicked.connect(self._toggle_visibility)

        layout.addWidget(self._field, 1)
        layout.addWidget(self._toggle)

    def _toggle_visibility(self, checked: bool):
        mode = QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        self._field.setEchoMode(mode)

    def text(self) -> str:
        return self._field.text()


class SecurityView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._current_file: Optional[Path] = None
        self._setup_ui()

    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Scrollable content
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
        title = QLabel("Security")
        title.setObjectName("ViewTitle")
        sub = QLabel("Add or remove password protection and encryption")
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

        # Tabs
        self._tabs = QTabWidget()
        self._tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        # ── Encrypt tab ──────────────────────────────────────────
        enc_w = QWidget()
        enc_l = QVBoxLayout(enc_w)
        enc_l.setContentsMargins(16, 16, 16, 16)
        enc_l.setSpacing(10)

        enc_l.addWidget(QLabel("User Password (required to open):"))
        self._user_pw = PasswordField("Password")
        enc_l.addWidget(self._user_pw)

        enc_l.addWidget(QLabel("Confirm User Password:"))
        self._confirm_pw = PasswordField("Confirm password")
        enc_l.addWidget(self._confirm_pw)

        enc_l.addWidget(QLabel("Owner Password (for permissions, optional):"))
        self._owner_pw = PasswordField("Owner password")
        enc_l.addWidget(self._owner_pw)

        alg_row = QHBoxLayout()
        alg_row.addWidget(QLabel("Encryption algorithm:"))
        self._alg_combo = QComboBox()
        self._alg_combo.addItems(["AES-256 (Recommended)", "AES-128"])
        self._alg_combo.setFixedWidth(220)
        alg_row.addWidget(self._alg_combo)
        alg_row.addStretch()
        enc_l.addLayout(alg_row)

        # Permissions — plain card widget, no QGroupBox (avoids title-clipping bug)
        enc_l.addSpacing(6)
        perms_card = QFrame()
        perms_card.setObjectName("Card")
        perms_card_layout = QVBoxLayout(perms_card)
        perms_card_layout.setContentsMargins(14, 12, 14, 12)
        perms_card_layout.setSpacing(10)

        perms_header = QLabel("Permissions")
        perms_header.setObjectName("SectionHeader")
        perms_card_layout.addWidget(perms_header)

        perms_grid = QGridLayout()
        perms_grid.setHorizontalSpacing(32)
        perms_grid.setVerticalSpacing(8)

        self._cb_print = QCheckBox("Allow printing")
        self._cb_print.setChecked(True)
        self._cb_print_highres = QCheckBox("Allow high-res printing")
        self._cb_print_highres.setChecked(True)
        self._cb_copy = QCheckBox("Allow text copying")
        self._cb_copy.setChecked(True)
        self._cb_modify = QCheckBox("Allow modifications")
        self._cb_modify.setChecked(False)
        self._cb_annot = QCheckBox("Allow annotations")
        self._cb_annot.setChecked(True)
        self._cb_forms = QCheckBox("Allow form filling")
        self._cb_forms.setChecked(True)

        perms_grid.addWidget(self._cb_print,          0, 0)
        perms_grid.addWidget(self._cb_print_highres,  0, 1)
        perms_grid.addWidget(self._cb_copy,           1, 0)
        perms_grid.addWidget(self._cb_modify,         1, 1)
        perms_grid.addWidget(self._cb_annot,          2, 0)
        perms_grid.addWidget(self._cb_forms,          2, 1)

        perms_card_layout.addLayout(perms_grid)
        enc_l.addWidget(perms_card)

        # ── Decrypt tab ──────────────────────────────────────────
        dec_w = QWidget()
        dec_l = QVBoxLayout(dec_w)
        dec_l.setContentsMargins(16, 16, 16, 16)
        dec_l.setSpacing(12)

        dec_l.addWidget(QLabel("Enter PDF Password:"))
        self._decrypt_pw = PasswordField("Password")
        dec_l.addWidget(self._decrypt_pw)

        hint = QLabel(
            "This will remove all password protection and save\n"
            "an unencrypted copy of the PDF."
        )
        hint.setStyleSheet("color: #475569; font-size: 12px; margin-top: 4px;")
        dec_l.addWidget(hint)
        dec_l.addStretch()

        self._tabs.addTab(enc_w, "Encrypt")
        self._tabs.addTab(dec_w, "Decrypt")
        self._tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self._tabs)

        layout.addStretch()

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

        # Fixed bottom bar
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(64)
        bar_layout = QHBoxLayout(bottom_bar)
        bar_layout.setContentsMargins(32, 12, 32, 12)

        self._action_btn = AccentButton("Encrypt PDF")
        self._action_btn.setEnabled(False)
        self._action_btn.clicked.connect(self._on_action)
        bar_layout.addWidget(self._action_btn)

        outer.addWidget(bottom_bar)

    def _on_tab_changed(self, index: int):
        self._action_btn.setText("Encrypt PDF" if index == 0 else "Decrypt PDF")
        if self._current_file:
            suffix = "encrypted" if index == 0 else "decrypted"
            self._out_field.setText(str(auto_name_output(self._current_file, suffix)))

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
        suffix = "encrypted" if self._tabs.currentIndex() == 0 else "decrypted"
        if not self._out_field.text():
            self._out_field.setText(str(auto_name_output(path, suffix)))
        self._action_btn.setEnabled(True)
        self._settings.update_for_file(path)

    def _browse_output(self):
        if not self._current_file:
            return
        suffix = "encrypted" if self._tabs.currentIndex() == 0 else "decrypted"
        path = get_save_pdf_path(self, str(auto_name_output(self._current_file, suffix)))
        if path:
            self._out_field.setText(str(path))

    def _on_action(self):
        if not self._current_file:
            return
        out_text = self._out_field.text().strip()
        if not out_text:
            self._error_lbl.setText("Please specify an output path.")
            return

        mode = "encrypt" if self._tabs.currentIndex() == 0 else "decrypt"

        if mode == "encrypt":
            user_pw = self._user_pw.text()
            confirm = self._confirm_pw.text()
            if not user_pw:
                self._error_lbl.setText("Please enter a user password.")
                return
            if user_pw != confirm:
                self._error_lbl.setText("Passwords do not match.")
                return
            inputs = SecurityInput(
                file=self._current_file,
                output=Path(out_text),
                mode="encrypt",
                user_password=user_pw,
                owner_password=self._owner_pw.text(),
                encryption_level=256 if self._alg_combo.currentIndex() == 0 else 128,
                allow_print=self._cb_print.isChecked(),
                allow_print_highres=self._cb_print_highres.isChecked(),
                allow_copy=self._cb_copy.isChecked(),
                allow_modify=self._cb_modify.isChecked(),
                allow_annotations=self._cb_annot.isChecked(),
                allow_forms=self._cb_forms.isChecked(),
            )
        else:
            inputs = SecurityInput(
                file=self._current_file,
                output=Path(out_text),
                mode="decrypt",
                user_password=self._decrypt_pw.text(),
            )

        title = "Encrypting PDF…" if mode == "encrypt" else "Decrypting PDF…"
        self._worker_mgr.start(
            process_security, inputs,
            title=title,
            on_finished=self._on_finished,
            on_error=self._on_error,
        )

    def _on_finished(self, result):
        if result.success:
            QMessageBox.information(self, "Done", result.message)

    def _on_error(self, msg: str):
        self._error_lbl.setText(msg)
        QMessageBox.critical(self, "Error", msg)
