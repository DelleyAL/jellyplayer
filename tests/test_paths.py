import sys
from pathlib import Path

import pytest

from jellyplayer import paths


def test_from_the_sources() -> None:
    root = Path(paths.__file__).resolve().parent.parent
    assert not paths.is_frozen()
    assert paths.vendor_dir() == root / "vendor"
    assert paths.icon_path() == root / "assets" / "jellyplayer.ico"
    assert paths.log_dir().name == "logs" and "JellyPlayer" in str(paths.log_dir())


def test_from_the_pyinstaller_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_internal"), raising=False)
    assert paths.is_frozen()
    assert paths.vendor_dir() == tmp_path / "_internal" / "vendor"
