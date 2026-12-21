"""Where the app's files are, and the per-platform helpers (jellyplayer/paths.py)."""

import sys
from pathlib import Path

import pytest

from jellyplayer import paths


def test_from_the_sources() -> None:
    root = Path(paths.__file__).resolve().parent.parent
    assert not paths.is_frozen()
    assert paths.vendor_dir() == root / "vendor"
    icon = "jellyplayer.ico" if sys.platform == "win32" else "jellyplayer.png"
    assert paths.icon_path() == root / "assets" / icon
    assert paths.log_dir().name == "logs" and "JellyPlayer" in str(paths.log_dir())


def test_from_the_pyinstaller_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_internal"), raising=False)
    assert paths.is_frozen()
    assert paths.vendor_dir() == tmp_path / "_internal" / "vendor"


def test_render_api_only_on_mac_unless_forced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JELLYPLAYER_RENDER", raising=False)
    monkeypatch.setattr(paths, "IS_MAC", True)
    assert paths.use_render_api()
    monkeypatch.setattr(paths, "IS_MAC", False)
    assert not paths.use_render_api()
    monkeypatch.setenv("JELLYPLAYER_RENDER", "gl")
    assert paths.use_render_api()
    monkeypatch.setattr(paths, "IS_MAC", True)
    monkeypatch.setenv("JELLYPLAYER_RENDER", "wid")
    assert not paths.use_render_api()


@pytest.mark.parametrize(
    ("windows", "mac", "lib", "ytdlp"),
    [
        (True, False, "libmpv-2.dll", "yt-dlp.exe"),
        (False, True, "libmpv.2.dylib", "yt-dlp"),
        (False, False, "libmpv.so.2", "yt-dlp"),
    ],
)
def test_library_names(
    monkeypatch: pytest.MonkeyPatch, windows: bool, mac: bool, lib: str, ytdlp: str
) -> None:
    monkeypatch.setattr(paths, "IS_WINDOWS", windows)
    monkeypatch.setattr(paths, "IS_MAC", mac)
    assert paths.libmpv_name() == lib
    assert paths.yt_dlp_name() == ytdlp


def test_arm_linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "IS_LINUX", True)
    monkeypatch.setattr(paths.platform, "machine", lambda: "aarch64")
    assert paths.is_arm_linux()
    monkeypatch.setattr(paths.platform, "machine", lambda: "x86_64")
    assert not paths.is_arm_linux()
