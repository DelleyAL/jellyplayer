"""Several people on one PC: saved values (config) and the « Qui regarde ? » screen."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest

from jellyplayer import config
from jellyplayer.ui import workers
from jellyplayer.ui.main_window import MainWindow
from jellyplayer.ui.playback import PlaybackController
from jellyplayer.ui.profiles import initial
from tests.fakes import FakeClient
from tests.test_playback import FakePlay

SRV = "http://jellyfin.test"


def two_people() -> config.Config:
    cfg = config.Config(server_url=SRV, user_id="u1", token="tok1", user_name="Sam")
    cfg.prefs.update(lang="vf", theme="dark")
    cfg.remember()
    cfg.signed_in(
        server_url=SRV, user_id="u2", token="tok2", user_name="Noé", device_id="dev2"
    )
    return cfg


# -- saved values -----------------------------------------------------------------------


def test_file_from_before_the_profiles_keeps_its_account(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    old = {"server_url": SRV, "user_id": "u1", "token": "t", "device_id": "d",
           "prefs": {"lang": "vo"}}
    path.write_text(json.dumps(old))
    cfg = config.load(path)
    assert cfg.is_logged_in and not cfg.several
    assert cfg.profile("u1")["token"] == "t" and cfg.profile("u1")["prefs"]["lang"] == "vo"


def test_each_person_has_their_own_choices_the_pc_keeps_its_own() -> None:
    cfg = two_people()
    assert cfg.user_id == "u2" and cfg.prefs["lang"] == "vo"  # a new person: the defaults
    assert cfg.prefs["theme"] == "dark"  # belongs to the PC
    cfg.prefs["subtitles"] = "auto"
    assert cfg.pick("u1")
    assert (cfg.token, cfg.prefs["lang"]) == ("tok1", "vf")
    assert cfg.prefs["subtitles"] == "none"
    assert cfg.pick("u2") and cfg.prefs["subtitles"] == "auto"
    assert not cfg.pick("unknown") and cfg.user_id == "u2"


def test_saved_and_loaded_again(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    cfg = two_people()
    cfg.save(path)
    again = config.load(path)
    assert [p["user_name"] for p in again.profiles] == ["Sam", "Noé"]
    assert again.user_id == "u2" and again.pick("u1") and again.token == "tok1"


@pytest.mark.parametrize("damaged", [None, "x", {"a": 1}, [None, 3, {"user_id": "u9"}]])
def test_a_damaged_list_does_not_sign_anyone_out(tmp_path: Path, damaged: Any) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(
        {"server_url": SRV, "user_id": "u1", "token": "t", "device_id": "d", "profiles": damaged}
    ))
    cfg = config.load(path)
    assert cfg.is_logged_in and [p["user_id"] for p in cfg.profiles] == ["u1"]


def test_expired_leaving_and_device_ids() -> None:
    cfg = two_people()
    assert cfg.device_id_for("sam ") == cfg.profile("u1")["device_id"]
    assert cfg.device_id_for("Tom") not in {p["device_id"] for p in cfg.profiles}
    cfg.expire()
    assert not cfg.is_logged_in and cfg.profile("u2")["token"] == ""
    assert cfg.profile("u1")["token"] == "tok1"
    cfg.clear_auth()
    assert [p["user_id"] for p in cfg.profiles] == ["u1"] and not cfg.user_id


def test_tokens_never_in_repr() -> None:
    assert "tok1" not in repr(two_people()) and "tok2" not in repr(two_people())


def test_initial() -> None:
    assert [initial(n) for n in ("noé", "", None, " tom")] == ["L", "?", "?", "T"]


# -- screens ----------------------------------------------------------------------------


@pytest.fixture
def cfg_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "config.json"
    monkeypatch.setattr(config, "config_path", lambda: path)
    return path


class Server:
    """One fake client per connection, like the real factory."""

    NAMES = {"u1": "Sam", "u2": "Noé"}

    def __init__(self) -> None:
        self.clients: list[FakeClient] = []

    def __call__(self, url: str, device_id: str, token: str | None = None,
                 user_id: str | None = None) -> FakeClient:
        c = FakeClient(url, device_id, token, user_id)
        c.user_name = self.NAMES.get(user_id or "u1", "?")
        self.clients.append(c)
        return c

    def of(self, token: str) -> list[FakeClient]:
        return [c for c in self.clients if c.token == token]


def open_window(cfg: config.Config, server: Server, tmp_path: Path) -> MainWindow:
    win = MainWindow(
        cfg,
        client_factory=server,
        cache_dir=tmp_path / "cache",
        playback_factory=lambda c: PlaybackController(c, play=FakePlay()),
    )
    win.resize(1280, 800)
    win.show()
    return win


def test_one_person_is_never_asked(qapp, wait_until, tmp_path: Path, cfg_path: Path) -> None:
    cfg = config.Config(server_url=SRV, user_id="u1", token="tok1")
    win = open_window(cfg, Server(), tmp_path)
    assert win.stack.currentWidget() is win.shell
    assert win.shell.person_button.isHidden() and not win.shell.switch_action.isVisible()
    assert win.shell.logout_action.text() == "Se déconnecter"
    wait_until(lambda: cfg.user_name == "Sam")  # read from the server
    win.close()


def test_choose_then_change(qapp, wait_until, tmp_path: Path, cfg_path: Path) -> None:
    server, cfg = Server(), two_people()
    win = open_window(cfg, server, tmp_path)
    page = win.profiles
    assert win.stack.currentWidget() is page and win.shell is None
    assert [b.toolTip() for b in page.buttons] == ["Sam", "Noé", "Ajouter un profil"]
    assert page.back_button.isHidden()

    page.buttons[0].click()
    assert win.stack.currentWidget() is win.shell and cfg.user_id == "u1"
    assert "Sam" in win.shell.person_button.text()
    first = server.of("tok1")[0]

    win.shell.person_button.click()
    assert win.stack.currentWidget() is page and not page.back_button.isHidden()
    page.back_button.click()
    assert win.stack.currentWidget() is win.shell and not first.closed

    win.shell.person_button.click()
    page.buttons[0].click()  # the same person: nothing is loaded again
    assert len(server.of("tok1")) == 1

    win.shell.person_button.click()
    page.buttons[1].setFocus()
    QTest.keyClick(page.buttons[1], Qt.Key.Key_Return)
    assert cfg.user_id == "u2" and "Noé" in win.shell.person_button.text()
    assert first.closed and server.of("tok2")
    assert json.loads(cfg_path.read_text())["user_id"] == "u2"
    win.close()


def test_add_a_person(qapp, wait_until, tmp_path: Path, cfg_path: Path) -> None:
    server = Server()
    cfg = config.Config(server_url=SRV, user_id="u9", token="tok9", user_name="Tom")
    cfg.prefs["lang"] = "vf"
    win = open_window(cfg, server, tmp_path)
    shell = win.shell
    win.add_profile()
    login = win.login
    assert win.stack.currentWidget() is login and login.title.text() == "Ajouter un profil"
    login.back_button.click()  # changed one's mind: nothing lost
    assert win.stack.currentWidget() is shell and cfg.user_id == "u9"

    win.add_profile()
    login.user_edit.setText("Sam")
    login.password_edit.setText("faux")
    login.submit()
    wait_until(lambda: "incorrect" in login.message.text())
    assert cfg.user_id == "u9" and cfg.token == "tok9"
    login.password_edit.setText("secret")
    login.submit()
    wait_until(lambda: win.shell is not None and win.shell is not shell)
    assert [p["user_id"] for p in cfg.profiles] == ["u9", "u1"]
    assert cfg.profile("u9")["prefs"]["lang"] == "vf" and cfg.prefs["lang"] == "vo"
    assert cfg.profile("u9")["device_id"] != cfg.profile("u1")["device_id"]
    assert "secret" not in cfg_path.read_text()
    win.close()


def test_expired_session_asks_only_that_person(
    qapp, wait_until, tmp_path: Path, cfg_path: Path
) -> None:
    server, cfg = Server(), two_people()
    win = open_window(cfg, server, tmp_path)
    win.profiles.buttons[1].click()
    win.session.auth_failed.emit("401")
    assert win.stack.currentWidget() is win.login and win.shell is None
    assert win.login.user_edit.text() == "Noé"
    win.login.back_button.click()
    assert win.stack.currentWidget() is win.profiles
    win.profiles.buttons[1].click()  # no session left: the password is asked
    assert win.stack.currentWidget() is win.login and win.login.user_edit.text() == "Noé"
    win.login.back_button.click()
    win.profiles.buttons[0].click()
    assert win.stack.currentWidget() is win.shell and cfg.token == "tok1"
    win.close()


def test_remove_a_person(qapp, wait_until, tmp_path: Path, cfg_path: Path) -> None:
    server, cfg = Server(), two_people()
    win = open_window(cfg, server, tmp_path)
    win.profiles.buttons[1].click()
    assert win.shell.logout_action.text() == "Retirer Noé de ce PC"
    win.logout()
    assert win.stack.currentWidget() is win.profiles
    assert [b.toolTip() for b in win.profiles.buttons] == ["Sam", "Ajouter un profil"]
    lea = server.of("tok2")[0]
    wait_until(lambda: ("logout", ()) in lea.calls and lea.closed)
    win.profiles.buttons[0].click()
    assert win.stack.currentWidget() is win.shell and cfg.user_id == "u1"
    win.logout()
    assert win.stack.currentWidget() is win.login and cfg.profiles == []
    win.close()


def test_changing_often_leaves_nothing_behind(
    qapp, wait_until, tmp_path: Path, cfg_path: Path
) -> None:
    win = open_window(two_people(), Server(), tmp_path)

    def widgets_after(changes: int) -> int:
        for _ in range(changes):
            win.open_profile("u1" if win.cfg.user_id == "u2" else "u2")
            wait_until(lambda: workers.pending_count() == 0)
        qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)  # done by itself in the app
        return len(qapp.allWidgets())

    win.open_profile("u2")
    before = widgets_after(2)
    assert widgets_after(4) <= before
    win.close()
