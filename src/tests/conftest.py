"""Shared pytest setup.

- Forces Qt's offscreen platform so tests run headless (CI, SSH).
- Redirects QSettings to a temp INI file for every test, so tests never read
  or overwrite the developer's real PDFForge preferences / recent files.
"""

import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path):
    from utils.config import ConfigManager
    try:
        from PyQt6.QtCore import QSettings
    except ImportError:  # core-only environments
        yield
        return
    previous = ConfigManager._settings
    ConfigManager._settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    yield
    ConfigManager._settings = previous
