"""Where the app's own files are, from the sources or from the PyInstaller build."""

from __future__ import annotations

import os
import platform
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
    name = "jellyplayer.ico" if sys.platform == "win32" else "jellyplayer.png"
    return bundle_dir() / "assets" / name


def log_dir() -> Path:
    """%LOCALAPPDATA%\\JellyPlayer\\logs"""
    return Path(user_log_dir(APP_NAME, appauthor=False, opinion=False)) / "logs"


IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

# Folders where Homebrew installs libmpv (Apple silicon, Intel).
MAC_LIB_DIRS = ("/opt/homebrew/lib", "/usr/local/lib")


def libmpv_name() -> str:
    """File name of libmpv on this system."""
    if IS_WINDOWS:
        return "libmpv-2.dll"
    if IS_MAC:
        return "libmpv.2.dylib"
    return "libmpv.so.2"


def is_arm_linux() -> bool:
    """Raspberry Pi / Compute Module 4 and other ARM boards."""
    return IS_LINUX and platform.machine().lower() in ("aarch64", "arm64", "armv7l")


def use_render_api() -> bool:
    """Draw the video through mpv's render API in a Qt OpenGL widget, instead of giving
    mpv a native window id (`wid`). Needed on macOS, where libmpv cannot draw into
    another window; JELLYPLAYER_RENDER=gl forces it elsewhere (tests, Wayland)."""
    forced = os.environ.get("JELLYPLAYER_RENDER", "").lower()
    if forced in ("gl", "wid"):
        return forced == "gl"
    return IS_MAC


def yt_dlp_name() -> str:
    return "yt-dlp.exe" if IS_WINDOWS else "yt-dlp"
