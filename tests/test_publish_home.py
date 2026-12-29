"""What is sent to your own servers, with the addresses of scripts/home.local.json."""

import hashlib
import importlib.util
import io
import json
import re
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("publish_home", ROOT / "scripts" / "publish_home.py")
assert spec and spec.loader
publish = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publish)


def test_phone_app_is_complete_without_tests():
    with tarfile.open(fileobj=io.BytesIO(publish.web_archive())) as tar:
        names = set(tar.getnames())
        assert all(m.mode in (0o644, 0o755) and m.uname == "root" for m in tar.getmembers())
    assert "index.html" in names
    for js in (ROOT / "web" / "js").glob("*.js"):
        assert f"js/{js.name}" in names
        for used in re.findall(r'from "\./([^"]+)"', js.read_text(encoding="utf-8")):
            assert f"js/{used}" in names
    assert not any("test" in n or "Dockerfile" in n for n in names)


def test_tv_announcement():
    gradle = 'versionCode = 9\n        versionName = "0.3.0"'
    m = publish.tv_manifest(gradle, b"apk", "Épisode suivant", "http://tv.example/local/tv.apk")
    assert (m["versionCode"], m["versionName"], m["notes"]) == (9, "0.3.0", "Épisode suivant")
    assert m["sha256"] == hashlib.sha256(b"apk").hexdigest()
    assert m["url"] == "http://tv.example/local/tv.apk"


def test_real_gradle_file_is_understood():
    gradle = (ROOT / "android-tv" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    assert publish.tv_manifest(gradle, b"", "", "u")["versionCode"] >= 9


def test_no_version_no_announcement():
    with pytest.raises(ValueError):
        publish.tv_manifest("", b"apk", "", "u")


def test_settings_come_from_the_personal_file(tmp_path: Path) -> None:
    path = tmp_path / "home.local.json"
    path.write_text(json.dumps({"web": {"host": "me@srv", "site": "/s"}}), encoding="utf-8")
    assert publish.needed(publish.settings(path)["web"], "host", "site") == ["me@srv", "/s"]


def test_missing_settings_are_explained(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="manquant"):
        publish.settings(tmp_path / "absent.json")
    with pytest.raises(SystemExit, match="site"):
        publish.needed({"host": "me@srv"}, "host", "site")


def test_personal_file_is_never_committed() -> None:
    assert "scripts/home.local.json" in (ROOT / ".gitignore").read_text(encoding="utf-8").split()
