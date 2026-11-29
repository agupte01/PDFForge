"""
Application configuration — persistence via QSettings.

AppConfig is a plain dataclass that holds every user-configurable value.
ConfigManager is a collection of class methods that load and save AppConfig
to the platform's native settings store (plist on macOS, registry on Windows,
INI file on Linux) through Qt's QSettings abstraction.

QSettings is instantiated lazily on first access so the module can be imported
in core code (which has no QApplication) without triggering Qt initialisation.
In practice the lazy init is only relevant in test contexts; in the running app
QSettings is always available by the time ConfigManager is first called.

Recent files are capped at 10 entries and maintain insertion-order recency:
adding a path that already exists first removes its old position, then inserts
it at the front. This gives the sidebar a stable, predictable list.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class AppConfig:
    """All persisted user preferences for the application.

    Fields are initialised to sensible defaults so a fresh installation
    requires no user configuration before the app is usable.
    """
    theme: str = "dark"
    last_input_dir: str = ""          # remembered starting directory for open dialogs
    last_output_dir: str = ""         # remembered starting directory for save dialogs
    recent_files: list = field(default_factory=list)   # list[str] paths, most recent first
    compress_level: int = 3           # default compression preset (1–5)
    convert_dpi: int = 150            # default DPI for PDF → image conversion
    convert_format: str = "PNG"       # default image format for PDF → image conversion
    watermark_opacity: float = 0.3    # last-used watermark opacity
    window_geometry: bytes = b""      # serialised window size/position (QByteArray)
    window_state: bytes = b""         # serialised splitter/toolbar state


class ConfigManager:
    """Static interface for loading and saving AppConfig via QSettings.

    All methods are class methods so callers never need to instantiate this
    class. The singleton QSettings object is stored as a class variable and
    reused across all calls within a session.
    """

    _settings = None

    @classmethod
    def _get_settings(cls):
        """Return the shared QSettings instance, creating it on first call."""
        if cls._settings is None:
            from PyQt6.QtCore import QSettings
            cls._settings = QSettings("PDFForge", "PDFForge")
        return cls._settings

    @classmethod
    def load(cls) -> AppConfig:
        """Read all settings from the persistent store and return an AppConfig.

        Missing keys fall back to the AppConfig defaults. Type coercion is
        applied explicitly because QSettings returns all values as strings on
        some platforms.
        """
        s = cls._get_settings()
        config = AppConfig()
        config.theme          = s.value("theme", "dark")
        config.last_input_dir = s.value("last_input_dir", "")
        config.last_output_dir = s.value("last_output_dir", "")
        recent = s.value("recent_files", []) or []
        # QSettings returns a bare string for one-element lists on some
        # backends (INI on Linux/Windows); normalise so callers get a list.
        if isinstance(recent, str):
            recent = [recent]
        config.recent_files   = [str(r) for r in recent]
        config.compress_level = _as(int, s.value("compress_level", 3), 3)
        config.convert_dpi    = _as(int, s.value("convert_dpi", 150), 150)
        config.convert_format = s.value("convert_format", "PNG")
        config.watermark_opacity = _as(float, s.value("watermark_opacity", 0.3), 0.3)
        config.window_geometry = s.value("window_geometry", b"") or b""
        config.window_state    = s.value("window_state", b"") or b""
        return config

    @classmethod
    def save(cls, config: AppConfig) -> None:
        """Write an AppConfig to the persistent store.

        The recent_files list is trimmed to 10 entries on save to ensure the
        stored list never grows beyond that regardless of how add_recent_file
        is called.
        """
        s = cls._get_settings()
        s.setValue("theme",            config.theme)
        s.setValue("last_input_dir",   config.last_input_dir)
        s.setValue("last_output_dir",  config.last_output_dir)
        s.setValue("recent_files",     config.recent_files[:10])
        s.setValue("compress_level",   config.compress_level)
        s.setValue("convert_dpi",      config.convert_dpi)
        s.setValue("convert_format",   config.convert_format)
        s.setValue("watermark_opacity", config.watermark_opacity)
        s.setValue("window_geometry",  config.window_geometry)
        s.setValue("window_state",     config.window_state)

    @classmethod
    def add_recent_file(cls, path: Path) -> None:
        """Add a file to the top of the recent files list and persist immediately.

        If the file is already in the list it is moved to the front rather than
        duplicated. This is called from every view's _on_file_dropped handler so
        any file touched by any tool is tracked automatically.
        """
        config = cls.load()
        path_str = str(path)
        if path_str in config.recent_files:
            config.recent_files.remove(path_str)
        config.recent_files.insert(0, path_str)
        config.recent_files = config.recent_files[:10]
        cls.save(config)


def _as(kind, value, default):
    """Coerce a QSettings value, falling back to `default` if it is corrupt."""
    try:
        return kind(value)
    except (TypeError, ValueError):
        return default
