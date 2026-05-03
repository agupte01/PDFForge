"""
Theme system — dark and light mode via QSS stylesheets and QPalette.

The design uses a single colour dictionary (either DARK_COLORS or LIGHT_COLORS)
to parameterise a large QSS template string. Every widget style in the app
derives its colours from this dict, so switching themes is a single call to
apply_theme() — no per-widget overrides needed.

The QPalette is set alongside the stylesheet to cover native OS widgets and
any third-party components that read the palette rather than parsing QSS.
Both are applied at startup and toggled together when the user hits Ctrl+D.

Colour palette design notes:
  - Primary background is a deep navy (#1a1a2e) rather than pure black, which
    reduces eye strain and looks less harsh on OLED screens.
  - The accent colour (#7c3aed, violet-600) stays consistent in both themes
    for brand identity.
  - Status colours (success, warning, danger) follow conventional green/amber/red
    but are tuned for adequate contrast against the dark background.
  - Named object IDs (e.g. #AccentButton, #Card, #NavButton) are used throughout
    so QSS rules target specific widget roles rather than widget types, avoiding
    unintended style bleed.
"""

DARK_COLORS = {
    "bg_primary":       "#1a1a2e",
    "bg_secondary":     "#16213e",
    "bg_tertiary":      "#0f3460",
    "bg_card":          "#1e1e3a",
    "bg_hover":         "#252545",
    "accent":           "#7c3aed",
    "accent_hover":     "#6d28d9",
    "accent_light":     "#8b5cf6",
    "text_primary":     "#f1f5f9",
    "text_secondary":   "#94a3b8",
    "text_muted":       "#475569",
    "border":           "#2d2d5a",
    "border_light":     "#3d3d6a",
    "success":          "#10b981",
    "warning":          "#f59e0b",
    "danger":           "#ef4444",
    "danger_hover":     "#dc2626",
    "scrollbar":        "#2d2d5a",
    "scrollbar_handle": "#4d4d8a",
    "drop_zone_bg":     "#1a1a35",
    "drop_zone_border": "#4d4d8a",
    "drop_zone_active": "#7c3aed",
    "progress_bg":      "#2d2d5a",
    "progress_fill":    "#7c3aed",
    "sidebar_width":    "72",
    "tooltip_bg":       "#2d2d5a",
    "tooltip_text":     "#f1f5f9",
}

LIGHT_COLORS = {
    "bg_primary":       "#f8fafc",
    "bg_secondary":     "#f1f5f9",
    "bg_tertiary":      "#e2e8f0",
    "bg_card":          "#ffffff",
    "bg_hover":         "#e8f0fe",
    "accent":           "#7c3aed",
    "accent_hover":     "#6d28d9",
    "accent_light":     "#8b5cf6",
    "text_primary":     "#1e293b",
    "text_secondary":   "#475569",
    "text_muted":       "#94a3b8",
    "border":           "#e2e8f0",
    "border_light":     "#cbd5e1",
    "success":          "#059669",
    "warning":          "#d97706",
    "danger":           "#dc2626",
    "danger_hover":     "#b91c1c",
    "scrollbar":        "#e2e8f0",
    "scrollbar_handle": "#94a3b8",
    "drop_zone_bg":     "#faf5ff",
    "drop_zone_border": "#c4b5fd",
    "drop_zone_active": "#7c3aed",
    "progress_bg":      "#e2e8f0",
    "progress_fill":    "#7c3aed",
    "sidebar_width":    "72",
    "tooltip_bg":       "#1e293b",
    "tooltip_text":     "#f1f5f9",
}


def build_stylesheet(c: dict) -> str:
    """Generate the full application QSS stylesheet from a colour dictionary.

    All colour references are substituted from `c` at call time. Both
    DARK_STYLESHEET and LIGHT_STYLESHEET are built once at module import and
    stored as module-level constants to avoid regenerating them on every theme
    toggle.
    """
    return f"""
/* Global defaults — everything inherits from here */
QWidget {{
    background-color: {c['bg_primary']};
    color: {c['text_primary']};
    font-family: "Helvetica Neue", "Arial", system-ui, sans-serif;
    font-size: 13px;
    selection-background-color: {c['accent']};
    selection-color: #ffffff;
}}
QMainWindow {{
    background-color: {c['bg_primary']};
}}

/* Tooltips */
QToolTip {{
    background-color: {c['tooltip_bg']};
    color: {c['tooltip_text']};
    border: 1px solid {c['border_light']};
    padding: 5px 8px;
    border-radius: 6px;
    font-size: 12px;
}}

/* Sidebar container */
#NavSidebar {{
    background-color: {c['bg_secondary']};
    border-right: 1px solid {c['border']};
}}

/* Navigation buttons in the sidebar */
#NavButton {{
    background-color: transparent;
    border: none;
    border-radius: 10px;
    color: {c['text_secondary']};
    padding: 8px 4px;
    font-size: 11px;
    font-weight: 500;
    text-align: center;
}}
#NavButton:hover {{
    background-color: {c['bg_hover']};
    color: {c['text_primary']};
}}
#NavButton[active="true"] {{
    background-color: {c['accent']};
    color: #ffffff;
}}

/* Primary action button */
#AccentButton {{
    background-color: {c['accent']};
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 10px 24px;
    font-size: 14px;
    font-weight: 600;
    min-height: 40px;
}}
#AccentButton:hover {{
    background-color: {c['accent_hover']};
}}
#AccentButton:pressed {{
    background-color: {c['accent_hover']};
    padding-top: 11px;
}}
#AccentButton:disabled {{
    background-color: {c['bg_tertiary']};
    color: {c['text_muted']};
}}

/* Secondary/ghost button */
#GhostButton {{
    background-color: transparent;
    color: {c['accent_light']};
    border: 1px solid {c['border_light']};
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 13px;
    font-weight: 500;
    min-height: 36px;
}}
#GhostButton:hover {{
    background-color: {c['bg_hover']};
    border-color: {c['accent_light']};
}}
#GhostButton:disabled {{
    color: {c['text_muted']};
    border-color: {c['border']};
}}

/* Destructive action button */
#DangerButton {{
    background-color: {c['danger']};
    color: #ffffff;
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 13px;
    font-weight: 500;
    min-height: 36px;
}}
#DangerButton:hover {{
    background-color: {c['danger_hover']};
}}

/* Small icon-only toolbar button */
#IconButton {{
    background-color: transparent;
    border: none;
    border-radius: 6px;
    padding: 6px;
    color: {c['text_secondary']};
}}
#IconButton:hover {{
    background-color: {c['bg_hover']};
    color: {c['text_primary']};
}}
#IconButton:pressed {{
    background-color: {c['bg_tertiary']};
}}
#IconButton:disabled {{
    color: {c['text_muted']};
}}
#IconButton[active="true"] {{
    background-color: {c['bg_tertiary']};
    color: {c['accent_light']};
}}

/* Text input fields */
QLineEdit, QTextEdit, QPlainTextEdit {{
    background-color: {c['bg_card']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 8px 12px;
    color: {c['text_primary']};
    font-size: 13px;
    min-height: 36px;
    selection-background-color: {c['accent']};
}}
QLineEdit:focus, QTextEdit:focus {{
    border-color: {c['accent']};
    outline: none;
}}
QLineEdit:disabled {{
    background-color: {c['bg_secondary']};
    color: {c['text_muted']};
}}

/* Numeric spinboxes */
QSpinBox, QDoubleSpinBox {{
    background-color: {c['bg_card']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 6px 10px;
    color: {c['text_primary']};
    font-size: 13px;
    min-height: 36px;
}}
QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {c['accent']};
}}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    background-color: {c['bg_tertiary']};
    border: none;
    width: 18px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
    background-color: {c['accent']};
}}

/* Dropdown selectors */
QComboBox {{
    background-color: {c['bg_card']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 8px 12px;
    color: {c['text_primary']};
    font-size: 13px;
    min-height: 36px;
}}
QComboBox:focus {{
    border-color: {c['accent']};
}}
QComboBox::drop-down {{
    border: none;
    width: 28px;
}}
QComboBox QAbstractItemView {{
    background-color: {c['bg_card']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    color: {c['text_primary']};
    selection-background-color: {c['accent']};
    outline: none;
    padding: 4px;
}}

/* Horizontal slider (opacity, scale controls) */
QSlider::groove:horizontal {{
    height: 4px;
    background: {c['progress_bg']};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {c['accent']};
    width: 16px;
    height: 16px;
    border-radius: 8px;
    margin: -6px 0;
}}
QSlider::handle:horizontal:hover {{
    background: {c['accent_hover']};
}}
QSlider::sub-page:horizontal {{
    background: {c['accent']};
    border-radius: 2px;
}}

/* Inline progress bars (used in batch view) */
QProgressBar {{
    background-color: {c['progress_bg']};
    border: none;
    border-radius: 4px;
    height: 8px;
    text-align: center;
    font-size: 11px;
    color: {c['text_secondary']};
}}
QProgressBar::chunk {{
    background-color: {c['progress_fill']};
    border-radius: 4px;
}}

/* Tab bars (used in convert, watermark, security, analyzer views) */
QTabWidget::pane {{
    border: 1px solid {c['border']};
    border-radius: 8px;
    background-color: {c['bg_card']};
    top: -1px;
}}
QTabBar::tab {{
    background-color: transparent;
    color: {c['text_secondary']};
    padding: 8px 18px;
    border-bottom: 2px solid transparent;
    font-size: 13px;
    font-weight: 500;
    margin-right: 2px;
}}
QTabBar::tab:selected {{
    color: {c['accent_light']};
    border-bottom: 2px solid {c['accent']};
}}
QTabBar::tab:hover:!selected {{
    color: {c['text_primary']};
    border-bottom: 2px solid {c['border_light']};
}}

/* File list and batch queue */
QListWidget {{
    background-color: {c['bg_card']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    outline: none;
    padding: 4px;
}}
QListWidget::item {{
    border-radius: 6px;
    padding: 2px;
    margin: 2px 0;
}}
QListWidget::item:selected {{
    background-color: {c['bg_hover']};
}}
QListWidget::item:hover:!selected {{
    background-color: {c['bg_secondary']};
}}

/* Scroll areas — no border so they blend with the view background */
QScrollArea {{
    border: none;
    background-color: transparent;
}}

/* Custom narrow scrollbars */
QScrollBar:vertical {{
    background: {c['scrollbar']};
    width: 8px;
    border-radius: 4px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {c['scrollbar_handle']};
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: {c['accent_light']};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar:horizontal {{
    background: {c['scrollbar']};
    height: 8px;
    border-radius: 4px;
    margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: {c['scrollbar_handle']};
    border-radius: 4px;
    min-width: 30px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {c['accent_light']};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

/* Main content/sidebar splitter handle */
QSplitter::handle {{
    background-color: {c['border']};
    width: 1px;
}}

/* Group boxes (used where Card pattern isn't appropriate) */
QGroupBox {{
    border: 1px solid {c['border']};
    border-radius: 8px;
    margin-top: 12px;
    padding: 12px 8px 8px 8px;
    font-size: 12px;
    font-weight: 600;
    color: {c['text_secondary']};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 6px;
    left: 10px;
    top: -7px;
    background-color: {c['bg_primary']};
    color: {c['text_secondary']};
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}}

/* Checkboxes and radio buttons */
QCheckBox, QRadioButton {{
    color: {c['text_primary']};
    spacing: 8px;
    font-size: 13px;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border: 2px solid {c['border_light']};
    border-radius: 3px;
    background-color: {c['bg_card']};
}}
QRadioButton::indicator {{
    border-radius: 8px;
}}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background-color: {c['accent']};
    border-color: {c['accent']};
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: {c['accent_light']};
}}

/* Font picker in watermark/page number views */
QFontComboBox {{
    background-color: {c['bg_card']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 6px 12px;
    color: {c['text_primary']};
    min-height: 36px;
}}

/* Drag-and-drop zone */
#FileDropZone {{
    background-color: {c['drop_zone_bg']};
    border: 2px dashed {c['drop_zone_border']};
    border-radius: 12px;
}}
#FileDropZone[drag_active="true"] {{
    background-color: {c['bg_hover']};
    border-color: {c['drop_zone_active']};
}}

/* Generic card/panel container */
#Card {{
    background-color: {c['bg_card']};
    border: 1px solid {c['border']};
    border-radius: 12px;
}}

/* View-level heading labels */
#ViewTitle {{
    font-size: 22px;
    font-weight: 700;
    color: {c['text_primary']};
}}
#ViewSubtitle {{
    font-size: 13px;
    color: {c['text_secondary']};
}}

/* Section headings inside cards */
#SectionHeader {{
    font-size: 11px;
    font-weight: 600;
    color: {c['text_muted']};
    text-transform: uppercase;
    letter-spacing: 0.8px;
    padding-bottom: 4px;
    border-bottom: 1px solid {c['border']};
}}

/* Edit view toolbar strip */
#Toolbar {{
    background-color: {c['bg_secondary']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 4px;
}}

/* Translucent overlay shown during long operations */
#ProgressOverlay {{
    background-color: rgba(10, 10, 20, 0.85);
    border-radius: 12px;
}}
#ProgressTitle {{
    font-size: 16px;
    font-weight: 600;
    color: {c['text_primary']};
}}
#ProgressStatus {{
    font-size: 12px;
    color: {c['text_secondary']};
}}

/* Page thumbnail cards in the edit view */
#PageThumbnail {{
    background-color: {c['bg_card']};
    border: 2px solid {c['border']};
    border-radius: 6px;
}}
#PageThumbnail[selected="true"] {{
    border-color: {c['accent']};
    background-color: {c['bg_hover']};
}}

/* Right-side metadata/result panel */
#SettingsPanel {{
    background-color: {c['bg_secondary']};
    border-left: 1px solid {c['border']};
}}

/* Key/value label pairs in the settings panel */
#InfoKey {{
    font-size: 11px;
    color: {c['text_muted']};
    font-weight: 500;
}}
#InfoValue {{
    font-size: 12px;
    color: {c['text_secondary']};
    font-weight: 600;
}}

/* Toast notifications */
#ToastWidget {{
    background-color: {c['bg_card']};
    border: 1px solid {c['border_light']};
    border-radius: 10px;
    padding: 8px 16px;
}}
#ToastSuccess {{
    border-left: 3px solid {c['success']};
}}
#ToastError {{
    border-left: 3px solid {c['danger']};
}}

/* Password strength indicator bars (4 segments, colour-coded) */
#StrengthBar0 {{ background-color: {c['border']}; border-radius: 2px; }}
#StrengthBar1 {{ background-color: {c['danger']}; border-radius: 2px; }}
#StrengthBar2 {{ background-color: {c['warning']}; border-radius: 2px; }}
#StrengthBar3 {{ background-color: #84cc16; border-radius: 2px; }}
#StrengthBar4 {{ background-color: {c['success']}; border-radius: 2px; }}
"""


# Build both stylesheets once at import time rather than regenerating on every toggle
DARK_STYLESHEET  = build_stylesheet(DARK_COLORS)
LIGHT_STYLESHEET = build_stylesheet(LIGHT_COLORS)

_current_dark = True


def apply_theme(app, dark: bool = True) -> None:
    """Apply either the dark or light theme to the running QApplication.

    Sets both the QPalette (for native widgets) and the QSS stylesheet (for
    custom-styled widgets). The palette uses a minimal set of roles — enough to
    cover standard Qt widgets without fighting the stylesheet.
    """
    global _current_dark
    _current_dark = dark
    from PyQt6.QtGui import QPalette, QColor
    from PyQt6.QtCore import Qt

    c = DARK_COLORS if dark else LIGHT_COLORS
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window,          QColor(c["bg_primary"]))
    palette.setColor(QPalette.ColorRole.WindowText,      QColor(c["text_primary"]))
    palette.setColor(QPalette.ColorRole.Base,            QColor(c["bg_card"]))
    palette.setColor(QPalette.ColorRole.AlternateBase,   QColor(c["bg_secondary"]))
    palette.setColor(QPalette.ColorRole.Text,            QColor(c["text_primary"]))
    palette.setColor(QPalette.ColorRole.Button,          QColor(c["bg_secondary"]))
    palette.setColor(QPalette.ColorRole.ButtonText,      QColor(c["text_primary"]))
    palette.setColor(QPalette.ColorRole.Highlight,       QColor(c["accent"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(c["text_muted"]))
    app.setPalette(palette)
    app.setStyleSheet(DARK_STYLESHEET if dark else LIGHT_STYLESHEET)


def is_dark() -> bool:
    """Return True if the dark theme is currently active."""
    return _current_dark


def get_colors() -> dict:
    """Return the currently active colour dictionary."""
    return DARK_COLORS if _current_dark else LIGHT_COLORS
