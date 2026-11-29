"""
PDFForge — entry point.

This file wires everything together: it creates the QApplication, detects
the best available system font, loads the user's saved theme preference, and
hands control to MainWindow. It also installs a global exception hook so any
unhandled error pops an error dialog rather than silently crashing the process.
"""

import sys
import traceback
import logging
from pathlib import Path

# Make sure the project root is on the import path regardless of where the
# user launches the script from.
sys.path.insert(0, str(Path(__file__).parent))

from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtGui import QFont

from ui.main_window import MainWindow
from utils import __version__
from utils import theme as theme_mod
from utils.config import ConfigManager
from utils.logging_setup import setup_logging

logger = logging.getLogger(__name__)


def exception_hook(exc_type, exc_value, exc_traceback):
    """Global handler for unhandled exceptions — shows a dialog instead of crashing silently.

    KeyboardInterrupt is passed through to the default hook so Ctrl-C still
    terminates the process cleanly from the terminal.
    """
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return

    tb = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
    logger.error("Unhandled exception:\n%s", tb)

    # The QApplication may not exist yet if the crash happened very early, so
    # wrap in a try/except to avoid a secondary failure inside the error handler.
    try:
        msg = QMessageBox()
        msg.setIcon(QMessageBox.Icon.Critical)
        msg.setWindowTitle("Unexpected Error")
        msg.setText(f"An unexpected error occurred:\n\n{exc_value}")
        msg.setDetailedText(tb)
        msg.exec()
    except Exception:
        pass


def main():
    # Warnings and above go to stderr; INFO and above also go to a rotating
    # log file (see utils/logging_setup.py for the per-platform location).
    log_path = setup_logging()
    logger.info("PDFForge %s starting (Python %s, %s)", __version__, sys.version.split()[0], sys.platform)
    if log_path:
        logger.info("Logging to %s", log_path)
    sys.excepthook = exception_hook

    app = QApplication(sys.argv)
    app.setApplicationName("PDFForge")
    app.setOrganizationName("PDFForge")
    app.setApplicationVersion(__version__)

    # Pick the best available UI font in order of preference. Inter looks the
    # sharpest on high-DPI screens; SF Pro Display is the macOS system font;
    # Helvetica Neue is a universally safe fallback.
    from PyQt6.QtGui import QFontDatabase
    available = QFontDatabase.families()
    font_name = "Inter" if "Inter" in available else (
        "SF Pro Display" if "SF Pro Display" in available else "Helvetica Neue"
    )
    font = QFont(font_name, 10)
    font.setHintingPreference(QFont.HintingPreference.PreferDefaultHinting)
    app.setFont(font)

    # Load the theme the user last used (dark by default) and apply it before
    # the window is shown so there is no flash of unstyled content.
    config = ConfigManager.load()
    theme_mod.apply_theme(app, dark=(config.theme == "dark"))

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
