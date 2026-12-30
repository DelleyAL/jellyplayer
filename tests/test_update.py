"""« Mettre à jour » of the Windows app."""

import hashlib
import io
import zipfile
from pathlib import Path

import httpx
import pytest
import respx

from jellyplayer import config, update
from jellyplayer.ui import app
from jellyplayer.ui.settings import SettingsDialog
from jellyplayer.ui.update import Installer
from tests.fakes import FakeClient
from tests.test_ui_flow import cfg_path, logged_cfg, make_window  # noqa: F401

URL = "https://github.example/JellyPlayer-windows-x64.zip"


def archive(*names: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in names:
            z.writestr(f"JellyPlayer/{name}", "new")
    return out.getvalue()


ZIP = archive("JellyPlayer.exe", "_internal/base.dll")


def release(build: int, beta: bool = False, data: bytes = ZIP, **more: object) -> dict:
    sha = hashlib.sha256(data).hexdigest()
    asset = {"name": update.ASSET, "digest": f"sha256:{sha}", "size": len(data),
             "browser_download_url": URL}  # fmt: skip
    return {"tag_name": f"v0.5.{build}", "prerelease": beta, "body": "- Nouveau",
            "assets": [asset], **more}  # fmt: skip


def found(data: bytes = ZIP) -> update.Update:
    u = update.read_release(release(12, data=data))
    assert u
    return u


def test_only_complete_releases_count() -> None:
    u = found()
    assert (u.version, u.build, u.beta, u.notes) == ("0.5.12", 12, False, "- Nouveau")
    for bad in ({"tag_name": "nightly"}, {"draft": True}, {"assets": []},
                {"assets": [{"name": update.ASSET, "digest": None}]}):  # fmt: skip
        assert update.read_release({**release(12), **bad}) is None


@respx.mock
def test_stable_channel_asks_for_the_latest_stable_one() -> None:
    respx.get(f"{update.RELEASES}/latest").respond(json=release(12))
    assert update.find(False, 11).build == 12
    assert update.find(False, 12) is None
    assert update.find(False, 13) is None  # never back to an older version
    respx.get(f"{update.RELEASES}/latest").respond(404)
    assert update.find(False, 1) is None


@respx.mock
def test_beta_channel_takes_the_newest_of_both() -> None:
    route = respx.get(update.RELEASES, params={"per_page": "10"})
    route.respond(json=[release(12), release(14, beta=True), release(13, beta=True)])
    assert update.find(True, 11).build == 14
    route.respond(json=[release(15), release(14, beta=True)])
    assert update.find(True, 11).build == 15


@respx.mock
def test_download_is_checked_and_unpacked(tmp_path: Path) -> None:
    respx.get(URL).respond(content=ZIP)
    seen: list[int] = []
    new = update.download(found(), tmp_path / "u", lambda p: seen.append(p))
    assert (new / "JellyPlayer.exe").read_text() == "new" and seen[-1] == 100
    assert not (tmp_path / "u" / update.ASSET).exists()


@respx.mock
def test_bad_downloads_are_refused(tmp_path: Path) -> None:
    respx.get(URL).respond(content=b"something else")
    with pytest.raises(update.UpdateError, match="abîmé"):
        update.download(found(), tmp_path / "u")
    short = archive("JellyPlayer.exe")
    respx.get(URL).respond(content=short)
    with pytest.raises(update.UpdateError, match="incomplète"):
        update.download(found(short), tmp_path / "u")
    with pytest.raises(update.UpdateError, match="annulée"):
        update.download(found(short), tmp_path / "u", lambda _p: False)
    respx.get(URL).mock(side_effect=httpx.ConnectError("offline"))
    with pytest.raises(update.UpdateError, match="téléchargement"):
        update.download(found(), tmp_path / "u")


def folders(tmp_path: Path) -> tuple[Path, Path]:
    for name in ("old", "new"):
        (tmp_path / name / "_internal").mkdir(parents=True)
        (tmp_path / name / "_internal" / "base.dll").write_text(name)
        (tmp_path / name / update.EXE).write_text(name)
    (tmp_path / "old" / "my notes.txt").write_text("mine")
    return tmp_path / "old", tmp_path / "new"


def contents(folder: Path) -> list[str]:
    return [(folder / update.EXE).read_text(), (folder / "_internal" / "base.dll").read_text()]


def test_install_replaces_the_app_and_nothing_else(tmp_path: Path) -> None:
    target, new = folders(tmp_path)
    update.install(new, target)
    assert contents(target) == ["new", "new"]
    assert (target / "my notes.txt").read_text() == "mine"


def test_failed_install_puts_the_old_version_back(tmp_path: Path) -> None:
    target, new = folders(tmp_path)
    (new / update.EXE).unlink()  # the copy stops halfway
    with pytest.raises(OSError):
        update.install(new, target)
    assert contents(target) == ["old", "old"]


def test_install_gives_up_when_the_app_stays_open(tmp_path: Path, monkeypatch) -> None:
    target, new = folders(tmp_path)

    def refused(*_args: object) -> None:
        raise PermissionError

    monkeypatch.setattr(Path, "rename", refused)
    with pytest.raises(PermissionError):
        update.install(new, target, wait=0)
    monkeypatch.undo()
    assert contents(target) == ["old", "old"]


def test_installer_opens_the_app_even_after_a_failure(tmp_path: Path, monkeypatch) -> None:
    target, new = folders(tmp_path)
    started: list[Path] = []
    monkeypatch.setattr(update, "start", lambda exe, *a: started.append(exe))
    monkeypatch.setattr(update.sys, "executable", str(new / update.EXE))
    monkeypatch.setattr(update, "supported", lambda: True)
    monkeypatch.setattr(app, "setup_logging", lambda: None)
    assert app.main(["x", update.INSTALL_FLAG, str(target)]) == 0
    assert contents(target) == ["new", "new"]
    (new / update.EXE).unlink()
    assert update.run_installer(target) == 1
    assert started == [target / update.EXE] * 2


def test_leftovers_are_removed(tmp_path: Path, monkeypatch) -> None:
    target, new = folders(tmp_path)
    update.install(new, target)
    monkeypatch.setattr(update.sys, "executable", str(target / update.EXE))
    monkeypatch.setattr(update, "staging_dir", lambda: new)
    update.clean()
    assert sorted(p.name for p in target.iterdir()) == sorted([*update.PARTS, "my notes.txt"])
    assert not new.exists()


# -- in the window --------------------------------------------------------------------------


def test_button_follows_the_channel(qapp, wait_until, cfg_path, tmp_path, monkeypatch) -> None:  # noqa: F811
    asked: list[bool] = []

    def find(beta: bool) -> update.Update | None:
        asked.append(beta)
        return found() if beta else None

    monkeypatch.setattr(update, "supported", lambda: True)
    monkeypatch.setattr(update, "find", find)
    window = make_window(logged_cfg(), FakeClient(), tmp_path)
    shell = window.shell
    wait_until(lambda: asked == [False])
    assert shell.update_button.isHidden()
    shell.session.cfg.prefs["beta"] = True
    shell.session.prefs_changed.emit()
    wait_until(lambda: not shell.update_button.isHidden())
    window.close()


def test_nothing_is_asked_from_the_sources(qapp, cfg_path, tmp_path, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(update, "find", lambda beta: pytest.fail("asked"))
    window = make_window(logged_cfg(), FakeClient(), tmp_path)
    assert window.shell.update_button.isHidden()
    window.close()


def test_beta_choice_is_saved(qapp, cfg_path) -> None:  # noqa: F811
    cfg = logged_cfg()
    dialog = SettingsDialog(cfg)
    assert not dialog.beta.isChecked()
    dialog.beta.setChecked(True)
    dialog.apply()
    assert config.load().prefs["beta"] is True


@pytest.mark.parametrize("problem", [None, update.UpdateError("Fichier abîmé."), OSError("x")])
def test_installer_window(qapp, wait_until, tmp_path, monkeypatch, problem) -> None:
    from PySide6.QtWidgets import QMessageBox, QWidget

    said: list[str] = []
    handed: list[Path] = []

    def download(_u, _folder, tell):
        assert tell(50) is True
        if problem:
            raise problem
        return tmp_path

    monkeypatch.setattr(update, "check_writable", lambda _f: None)
    monkeypatch.setattr(update, "download", download)
    monkeypatch.setattr(update, "hand_over", handed.append)
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text: said.append(text))
    parent = QWidget()
    installer = Installer(found(), parent)
    ready: list[bool] = []
    installer.ready.connect(lambda: ready.append(True))
    installer.start()
    wait_until(lambda: bool(said or ready))
    if problem is None:
        assert handed == [tmp_path] and not said
    else:
        assert not handed and not ready
        known = isinstance(problem, update.UpdateError)
        assert said[0].startswith("Fichier" if known else "La mise")
