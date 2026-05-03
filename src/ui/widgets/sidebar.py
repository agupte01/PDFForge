from pathlib import Path

from PyQt6.QtWidgets import (
    QWidget, QPushButton, QVBoxLayout, QLabel, QFrame,
    QScrollArea, QSizePolicy, QToolButton
)
from PyQt6.QtCore import pyqtSignal, Qt, QSize
from PyQt6.QtGui import QFont

TOOLS_CORE = [
    ("merge",        "⊕",  "Merge"),
    ("split",        "✂",  "Split"),
    ("compress",     "◈",  "Compress"),
    ("convert",      "⇄",  "Convert"),
    ("edit",         "✏",  "Edit"),
    ("watermark",    "◎",  "Watermark"),
    ("security",     "🔒", "Security"),
]

TOOLS_ANALYSIS = [
    ("page_numbers", "#",  "Page Nos"),
    ("extract",      "≡",  "Extract"),
    ("ocr",          "👁", "OCR"),
    ("regex",        "⌕",  "Regex"),
    ("analyzer",     "ℹ",  "Analyzer"),
    ("batch",        "⚡", "Batch"),
]


class NavButton(QPushButton):
    def __init__(self, key: str, icon: str, label: str, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("NavButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(54)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(label)
        self.setProperty("active", False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 4)
        layout.setSpacing(1)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        icon_lbl = QLabel(icon)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        icon_font = QFont()
        icon_font.setPointSize(15)
        icon_lbl.setFont(icon_font)

        text_lbl = QLabel(label)
        text_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        text_font = QFont()
        text_font.setPointSize(8)
        text_lbl.setFont(text_font)

        layout.addWidget(icon_lbl)
        layout.addWidget(text_lbl)

    def set_active(self, active: bool):
        self.setProperty("active", active)
        self.style().unpolish(self)
        self.style().polish(self)


class GroupLabel(QLabel):
    """Small uppercase section divider label."""
    def __init__(self, text: str, parent=None):
        super().__init__(text.upper(), parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            "color: #3d3d6a; font-size: 8px; font-weight: 700; "
            "letter-spacing: 0.8px; padding: 2px 0;"
        )
        self.setFixedHeight(18)


class RecentFilesSection(QWidget):
    file_opened = pyqtSignal(Path)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        # Toggle header
        self._toggle = QToolButton()
        self._toggle.setText("▸ Recent")
        self._toggle.setCheckable(True)
        self._toggle.setChecked(False)
        self._toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self._toggle.setStyleSheet(
            "QToolButton { color: #3d3d6a; font-size: 9px; font-weight: 700; "
            "border: none; background: transparent; padding: 2px 4px; "
            "letter-spacing: 0.5px; text-align: left; } "
            "QToolButton:checked { color: #6d4aed; }"
        )
        self._toggle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._toggle.clicked.connect(self._toggle_visibility)
        layout.addWidget(self._toggle)

        # File list (collapsible)
        self._list_widget = QWidget()
        self._list_layout = QVBoxLayout(self._list_widget)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(1)
        self._list_widget.hide()
        layout.addWidget(self._list_widget)

    def _toggle_visibility(self, checked: bool):
        self._toggle.setText("▾ Recent" if checked else "▸ Recent")
        self._list_widget.setVisible(checked)

    def refresh(self, paths: list):
        # Clear old buttons
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for path_str in paths[:8]:
            path = Path(path_str)
            if not path.exists():
                continue
            btn = QPushButton(path.name)
            btn.setFlat(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(str(path))
            btn.setStyleSheet(
                "QPushButton { color: #475569; font-size: 9px; text-align: left; "
                "border: none; padding: 3px 6px; border-radius: 4px; } "
                "QPushButton:hover { color: #8b5cf6; background: #1e1e3a; }"
            )
            btn.clicked.connect(lambda _, p=path: self.file_opened.emit(p))
            self._list_layout.addWidget(btn)


class NavSidebar(QWidget):
    view_changed = pyqtSignal(str)
    recent_file_opened = pyqtSignal(Path)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NavSidebar")
        self.setFixedWidth(80)

        self._buttons: dict[str, NavButton] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # App logo (fixed, not scrollable)
        logo = QLabel("PDF\nForge")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_font = QFont()
        logo_font.setPointSize(9)
        logo_font.setBold(True)
        logo.setFont(logo_font)
        logo.setFixedHeight(52)
        logo.setStyleSheet(
            "color: #8b5cf6; margin: 0; padding: 8px 0 4px 0;"
            "background: transparent;"
        )
        outer.addWidget(logo)

        # Scrollable button area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet(
            "QScrollBar:vertical { width: 4px; } "
            "QScrollBar::handle:vertical { background: #3d3d6a; border-radius: 2px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )

        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(4, 4, 4, 4)
        inner_layout.setSpacing(2)

        # Core tools group
        inner_layout.addWidget(GroupLabel("Core"))
        self._add_divider(inner_layout)

        for key, icon, label in TOOLS_CORE:
            btn = NavButton(key, icon, label)
            btn.clicked.connect(lambda _, k=key: self._on_click(k))
            self._buttons[key] = btn
            inner_layout.addWidget(btn)

        inner_layout.addSpacing(6)

        # Analysis tools group
        inner_layout.addWidget(GroupLabel("Analysis"))
        self._add_divider(inner_layout)

        for key, icon, label in TOOLS_ANALYSIS:
            btn = NavButton(key, icon, label)
            btn.clicked.connect(lambda _, k=key: self._on_click(k))
            self._buttons[key] = btn
            inner_layout.addWidget(btn)

        inner_layout.addSpacing(4)

        # Recent files section
        self._recent_section = RecentFilesSection()
        self._recent_section.file_opened.connect(self.recent_file_opened)
        inner_layout.addWidget(self._recent_section)

        inner_layout.addStretch()
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)

        # Activate first button
        self.set_active("merge")

    def _add_divider(self, layout: QVBoxLayout):
        div = QFrame()
        div.setFrameShape(QFrame.Shape.HLine)
        div.setFixedHeight(1)
        div.setStyleSheet("background: #2d2d5a; border: none; margin: 1px 4px;")
        layout.addWidget(div)

    def _on_click(self, key: str):
        self.set_active(key)
        self.view_changed.emit(key)

    def set_active(self, key: str):
        for k, btn in self._buttons.items():
            btn.set_active(k == key)

    def refresh_recent(self, paths: list):
        self._recent_section.refresh(paths)
