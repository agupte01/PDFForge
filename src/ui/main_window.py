"""
Main application window.

MainWindow is the top-level QMainWindow that hosts every view. Its layout is
a horizontal strip:

  [NavSidebar] | [QStackedWidget (views)] | [SettingsPanel]

The sidebar and settings panel are separated from the stacked widget by a
QSplitter so the user can collapse the settings panel by dragging the handle.
The ProgressOverlay is a child of the stacked widget so it covers only the
content area — not the sidebar or settings panel — during long operations.

All 13 views are instantiated at startup and placed into the stack. Switching
views is O(1) — it just changes the stack's current index and updates the
sidebar's active button.

Theme toggling (Ctrl+D) re-applies the stylesheet to the live QApplication,
which Qt propagates to all open widgets automatically. The new preference is
persisted to QSettings immediately so the next launch opens with the same theme.

Window geometry is saved on closeEvent and restored in _restore_geometry, so
the window reopens at the same size and position.
"""

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QSplitter, QStackedWidget, QApplication
)
from PyQt6.QtCore import Qt, QByteArray
from PyQt6.QtGui import QKeySequence, QShortcut

from .widgets.sidebar import NavSidebar
from .widgets.settings_panel import SettingsPanel
from .widgets.progress_overlay import ProgressOverlay

from .merge_view        import MergeView
from .split_view        import SplitView
from .compress_view     import CompressView
from .convert_view      import ConvertView
from .edit_view         import EditView
from .watermark_view    import WatermarkView
from .security_view     import SecurityView
from .page_numbers_view import PageNumbersView
from .text_extract_view import TextExtractView
from .ocr_view          import OCRView
from .regex_extract_view import RegexExtractView
from .analyzer_view     import AnalyzerView
from .batch_view        import BatchView

from utils.config import ConfigManager
from utils import theme as theme_mod

# Canonical ordering of views — used by both the sidebar and the Ctrl+N shortcuts.
# The index in this list matches the QStackedWidget index.
VIEW_KEYS = [
    "merge", "split", "compress", "convert", "edit", "watermark", "security",
    "page_numbers", "extract", "ocr", "regex", "analyzer", "batch",
]

VIEW_CLASSES = {
    "merge":        MergeView,
    "split":        SplitView,
    "compress":     CompressView,
    "convert":      ConvertView,
    "edit":         EditView,
    "watermark":    WatermarkView,
    "security":     SecurityView,
    "page_numbers": PageNumbersView,
    "extract":      TextExtractView,
    "ocr":          OCRView,
    "regex":        RegexExtractView,
    "analyzer":     AnalyzerView,
    "batch":        BatchView,
}


class MainWindow(QMainWindow):
    """Top-level application window.

    Responsibilities:
      - Build and wire up the three-panel layout.
      - Instantiate all 13 views and place them in the stack.
      - Register keyboard shortcuts for view switching and theme toggling.
      - Route recent-file clicks from the sidebar to the active view.
      - Save and restore window geometry across sessions.
    """

    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDFForge")
        self.setMinimumSize(980, 660)
        self._config = ConfigManager.load()
        self._dark_mode = self._config.theme == "dark"
        self._setup_ui()
        self._setup_shortcuts()
        self._restore_geometry()
        self._refresh_recent()

    def _setup_ui(self):
        """Build the three-panel layout and populate the view stack."""
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Sidebar — sits outside the splitter so it can't be collapsed accidentally
        self._sidebar = NavSidebar()
        self._sidebar.view_changed.connect(self.switch_view)
        self._sidebar.recent_file_opened.connect(self._open_recent_file)

        # The content widget wraps the stack so the progress overlay can be
        # positioned as a child of the stack (covering only the content area)
        self._content_widget = QWidget()
        content_layout = QHBoxLayout(self._content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        self._stack = QStackedWidget()
        # Overlay is a direct child of the stack so it can be raised above views
        self._overlay = ProgressOverlay(self._stack)
        self._overlay.hide()
        content_layout.addWidget(self._stack, 1)

        self._settings_panel = SettingsPanel()

        # Splitter separates the content area from the settings panel so the
        # user can hide or resize the panel without losing the main content.
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.addWidget(self._content_widget)
        self._splitter.addWidget(self._settings_panel)
        self._splitter.setStretchFactor(0, 1)   # content expands; settings panel doesn't
        self._splitter.setStretchFactor(1, 0)
        self._splitter.setCollapsible(0, False)  # don't let the main area collapse to nothing
        self._splitter.setSizes([760, 220])

        main_layout.addWidget(self._sidebar)
        main_layout.addWidget(self._splitter, 1)

        # Instantiate every view and add it to the stack in VIEW_KEYS order.
        # Each view gets a reference to the shared overlay and settings panel.
        self._views: dict = {}
        for key in VIEW_KEYS:
            view = VIEW_CLASSES[key](
                overlay=self._overlay,
                settings_panel=self._settings_panel,
            )
            self._views[key] = view
            self._stack.addWidget(view)

        self.switch_view("merge")

    def _setup_shortcuts(self):
        """Register global keyboard shortcuts.

        Ctrl+1 through Ctrl+9 switch to the corresponding views in VIEW_KEYS
        order. Ctrl+D toggles the theme. Ctrl+, toggles the settings panel.
        """
        QShortcut(QKeySequence("Ctrl+D"), self).activated.connect(self._toggle_theme)
        QShortcut(QKeySequence("Ctrl+,"), self).activated.connect(self._toggle_settings)
        for i, key in enumerate(VIEW_KEYS, 1):
            if i <= 9:
                # Use a default argument to capture the loop variable by value
                QShortcut(QKeySequence(f"Ctrl+{i}"), self).activated.connect(
                    lambda _, k=key: self.switch_view(k)
                )

    def switch_view(self, key: str):
        """Switch the content area to the named view and update the sidebar highlight."""
        if key not in self._views:
            return
        idx = VIEW_KEYS.index(key)
        self._stack.setCurrentIndex(idx)
        self._sidebar.set_active(key)
        if hasattr(self, "_sidebar"):
            self._refresh_recent()  # pick up files opened in other views

    def _open_recent_file(self, path):
        """Forward a recent-file click to the currently visible view.

        If the view doesn't have a _on_file_dropped method (unlikely but
        defensive), the click is silently ignored.
        """
        current_key = VIEW_KEYS[self._stack.currentIndex()]
        view = self._views.get(current_key)
        if view and hasattr(view, "_on_file_dropped"):
            view._on_file_dropped([path])

    def _refresh_recent(self):
        """Reload the recent files list from settings and push it to the sidebar."""
        config = ConfigManager.load()
        self._sidebar.refresh_recent(config.recent_files)

    def _toggle_theme(self):
        """Switch between dark and light mode and persist the choice."""
        self._dark_mode = not self._dark_mode
        theme_mod.apply_theme(QApplication.instance(), self._dark_mode)
        # Reload first: views add recent files during the session, and saving
        # the startup snapshot would erase them.
        self._config = ConfigManager.load()
        self._config.theme = "dark" if self._dark_mode else "light"
        ConfigManager.save(self._config)

    def _toggle_settings(self):
        """Show or hide the settings panel."""
        self._settings_panel.setVisible(not self._settings_panel.isVisible())

    def _restore_geometry(self):
        """Restore the saved window size and position, or centre the window if no saved state."""
        if self._config.window_geometry:
            self.restoreGeometry(QByteArray(self._config.window_geometry))
        else:
            self.resize(1140, 740)
            self._center_on_screen()

    def _center_on_screen(self):
        """Move the window to the centre of the primary screen."""
        screen = QApplication.primaryScreen()
        if screen:
            rect = screen.availableGeometry()
            self.move(
                (rect.width() - self.width()) // 2,
                (rect.height() - self.height()) // 2,
            )

    def closeEvent(self, event):
        """Save window geometry before closing so it can be restored next launch.

        If an operation is still running, confirm with the user, then cancel it
        and wait for its thread: exiting with a live QThread aborts the process
        and can leave a half-written output file.
        """
        running = [
            v._worker_mgr for v in self._views.values()
            if getattr(v, "_worker_mgr", None) is not None and v._worker_mgr.is_running()
        ]
        if running:
            from PyQt6.QtWidgets import QMessageBox
            answer = QMessageBox.question(
                self, "Operation in progress",
                "An operation is still running. Cancel it and quit?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            for mgr in running:
                mgr.cancel()
            for mgr in running:
                mgr.wait(10000)
        self._config = ConfigManager.load()  # keep recent files added this session
        self._config.window_geometry = bytes(self.saveGeometry())
        ConfigManager.save(self._config)
        super().closeEvent(event)

    def resizeEvent(self, event):
        """Keep the progress overlay sized to match the content stack on resize."""
        super().resizeEvent(event)
        if hasattr(self, "_overlay"):
            self._overlay.setGeometry(self._stack.rect())
