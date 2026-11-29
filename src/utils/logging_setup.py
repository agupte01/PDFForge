"""
Application logging.

Logs go to two places:
  - stderr, at WARNING and above (unchanged from before, for terminal runs)
  - a rotating log file, at INFO and above, so users launching the app from
    Finder or a Start menu still leave a trail that can be attached to a bug
    report. The file is capped at ~1 MB x 3 backups.

The log directory follows each platform's convention:
  macOS    ~/Library/Logs/PDFForge/
  Windows  %LOCALAPPDATA%\\PDFForge\\Logs\\
  Linux    $XDG_STATE_HOME/pdfforge/ (default ~/.local/state/pdfforge/)

No Qt imports here, so this can be used before QApplication exists.
"""

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
LOG_FILENAME = "pdfforge.log"


def log_dir() -> Path:
    """Return the platform-appropriate directory for log files (not created)."""
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Logs" / "PDFForge"
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        return Path(base) / "PDFForge" / "Logs"
    base = os.environ.get("XDG_STATE_HOME") or str(home / ".local" / "state")
    return Path(base) / "pdfforge"


def setup_logging(directory: Optional[Path] = None, file_level: int = logging.INFO) -> Optional[Path]:
    """Configure root logging. Returns the log file path, or None if it can't be written.

    Safe to call more than once: existing handlers installed by this function
    are replaced rather than duplicated.
    """
    root = logging.getLogger()
    root.setLevel(min(file_level, logging.WARNING))
    for h in list(root.handlers):
        if getattr(h, "_pdfforge", False):
            root.removeHandler(h)
            h.close()

    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)
    console.setFormatter(logging.Formatter(LOG_FORMAT))
    console._pdfforge = True
    root.addHandler(console)

    directory = directory or log_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / LOG_FILENAME
        file_handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    except OSError:
        # A read-only or missing home directory must never stop the app starting.
        logging.getLogger(__name__).warning("File logging disabled: cannot write to %s", directory)
        return None
    file_handler.setLevel(file_level)
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
    file_handler._pdfforge = True
    root.addHandler(file_handler)
    return path
