import json
from pathlib import Path
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QCheckBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QMessageBox,
    QFrame, QScrollArea, QAbstractItemView, QMenu
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction

from .widgets.drop_zone import FileDropZone
from .widgets.styled_button import AccentButton, GhostButton
from .widgets.progress_overlay import ProgressOverlay
from .widgets.settings_panel import SettingsPanel
from core.pdf_regex_extract import (
    RegexExtractionInput, extract_patterns, export_to_json,
    export_to_csv, PATTERN_REGISTRY, RegexMatch
)
from utils.worker import WorkerManager
from utils.validators import validate_pdf_file
from utils.exceptions import FileValidationError
from utils.config import ConfigManager


class RegexExtractView(QWidget):
    def __init__(self, overlay: ProgressOverlay, settings_panel: SettingsPanel, parent=None):
        super().__init__(parent)
        self._overlay = overlay
        self._settings = settings_panel
        self._worker_mgr = WorkerManager(overlay)
        self._current_file: Optional[Path] = None
        self._matches: list[RegexMatch] = []
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 0)
        layout.setSpacing(14)

        title = QLabel("Pattern Extraction")
        title.setObjectName("ViewTitle")
        sub = QLabel("Scan PDFs for emails, phones, dates, URLs, and more using regex patterns")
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

        # Pattern checkboxes
        patterns_card = QFrame()
        patterns_card.setObjectName("Card")
        patterns_layout = QVBoxLayout(patterns_card)
        patterns_layout.setContentsMargins(14, 12, 14, 12)
        patterns_layout.setSpacing(6)

        patterns_hdr = QLabel("Patterns to Find")
        patterns_hdr.setObjectName("SectionHeader")
        patterns_layout.addWidget(patterns_hdr)

        grid_row = QHBoxLayout()
        grid_row.setSpacing(20)
        col1 = QVBoxLayout()
        col2 = QVBoxLayout()

        self._pattern_cbs: dict[str, QCheckBox] = {}
        names = list(PATTERN_REGISTRY.keys())
        half = (len(names) + 1) // 2
        for i, name in enumerate(names):
            cb = QCheckBox(name)
            cb.setChecked(True)
            self._pattern_cbs[name] = cb
            if i < half:
                col1.addWidget(cb)
            else:
                col2.addWidget(cb)

        grid_row.addLayout(col1)
        grid_row.addLayout(col2)
        grid_row.addStretch()
        patterns_layout.addLayout(grid_row)
        layout.addWidget(patterns_card)

        # Results table
        self._result_lbl = QLabel("Drop a PDF and click Scan to find patterns.")
        self._result_lbl.setStyleSheet("color: #475569; font-size: 12px;")
        layout.addWidget(self._result_lbl)

        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(["Pattern", "Value", "Page"])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSortingEnabled(True)
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._show_context_menu)
        self._table.setMinimumHeight(180)
        layout.addWidget(self._table, 1)

        # Export row
        export_row = QHBoxLayout()
        self._export_json_btn = GhostButton("Export JSON")
        self._export_json_btn.setEnabled(False)
        self._export_json_btn.clicked.connect(self._export_json)
        self._export_csv_btn = GhostButton("Export CSV")
        self._export_csv_btn.setEnabled(False)
        self._export_csv_btn.clicked.connect(self._export_csv)
        export_row.addWidget(self._export_json_btn)
        export_row.addWidget(self._export_csv_btn)
        export_row.addStretch()
        layout.addLayout(export_row)

        self._error_lbl = QLabel("")
        self._error_lbl.setStyleSheet("color: #ef4444; font-size: 12px;")
        layout.addWidget(self._error_lbl)

        # Bottom bar
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(64)
        bar_layout = QHBoxLayout(bottom_bar)
        bar_layout.setContentsMargins(0, 12, 0, 12)

        self._scan_btn = AccentButton("Scan PDF")
        self._scan_btn.setEnabled(False)
        self._scan_btn.clicked.connect(self._on_scan)
        bar_layout.addWidget(self._scan_btn)
        layout.addWidget(bottom_bar)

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
        self._scan_btn.setEnabled(True)
        self._settings.update_for_file(path)
        ConfigManager.add_recent_file(path)

    def _on_scan(self):
        if not self._current_file:
            return
        selected = [name for name, cb in self._pattern_cbs.items() if cb.isChecked()]
        if not selected:
            self._error_lbl.setText("Select at least one pattern.")
            return

        inputs = RegexExtractionInput(file=self._current_file, patterns=selected)
        self._worker_mgr.start(
            extract_patterns, inputs,
            title="Scanning for patterns…",
            on_finished=self._on_finished,
            on_error=self._on_error,
        )

    def _on_finished(self, result):
        if not result.success:
            return
        self._matches = result.extra.get("matches", [])
        self._populate_table(self._matches)
        self._result_lbl.setText(result.message)
        has = bool(self._matches)
        self._export_json_btn.setEnabled(has)
        self._export_csv_btn.setEnabled(has)

    def _populate_table(self, matches: list[RegexMatch]):
        self._table.setSortingEnabled(False)
        self._table.setRowCount(0)
        for m in matches:
            row = self._table.rowCount()
            self._table.insertRow(row)
            self._table.setItem(row, 0, QTableWidgetItem(m.pattern_name))
            self._table.setItem(row, 1, QTableWidgetItem(m.value))
            page_item = QTableWidgetItem()
            page_item.setData(Qt.ItemDataRole.DisplayRole, m.page)
            self._table.setItem(row, 2, page_item)
        self._table.setSortingEnabled(True)

    def _show_context_menu(self, pos):
        if not self._table.selectedItems():
            return
        menu = QMenu(self)
        copy_action = QAction("Copy value", self)
        copy_action.triggered.connect(self._copy_selected_value)
        menu.addAction(copy_action)
        menu.exec(self._table.viewport().mapToGlobal(pos))

    def _copy_selected_value(self):
        rows = self._table.selectedItems()
        if rows:
            from PyQt6.QtWidgets import QApplication
            row = self._table.currentRow()
            value_item = self._table.item(row, 1)
            if value_item:
                QApplication.clipboard().setText(value_item.text())

    def _export_json(self):
        from PyQt6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Export as JSON", "patterns.json", "JSON Files (*.json)"
        )
        if path:
            export_to_json(self._matches, Path(path))
            QMessageBox.information(self, "Exported", f"Saved to {path}")

    def _export_csv(self):
        from PyQt6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Export as CSV", "patterns.csv", "CSV Files (*.csv)"
        )
        if path:
            export_to_csv(self._matches, Path(path))
            QMessageBox.information(self, "Exported", f"Saved to {path}")

    def _on_error(self, msg: str):
        self._error_lbl.setText(msg)
        QMessageBox.critical(self, "Error", msg)
