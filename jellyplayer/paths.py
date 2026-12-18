"""Where the app's own files are, from the sources or from the PyInstaller build."""

from __future__ import annotations

import sys
from pathlib import Path

from platformdirs import user_log_dir

from jellyplayer.config import APP_NAME


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """Root holding vendor/ and assets/: the project, or the build's _internal folder."""
    if is_frozen():  # PyInstaller one-folder build
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def vendor_dir() -> Path:
    return bundle_dir() / "vendor"


def icon_path() -> Path:
    return bundle_dir() / "assets" / "jellyplayer.ico"


def log_dir() -> Path:
    """%LOCALAPPDATA%\\JellyPlayer\\logs"""
    return Path(user_log_dir(APP_NAME, appauthor=False, opinion=False)) / "logs"
