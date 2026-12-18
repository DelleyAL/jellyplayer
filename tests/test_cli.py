"""The command-line tool, against the in-memory server and a fake mpv."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pytest

from jellyplayer import cli, config, player
from tests.fakes import FakeClient
from tests.fakes_mpv import FakeMPV, fake_mpv_module


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    """A logged-in config in tmp_path and every JellyfinClient replaced by one fake."""
    path = tmp_path / "config.json"
    monkeypatch.setattr(config, "config_path", lambda: path)
    cfg = config.load()
    cfg.server_url, cfg.user_id, cfg.token = "http://jellyfin.test", "u1", "tok"
    cfg.save()
    fake = FakeClient()
    monkeypatch.setattr(cli, "JellyfinClient", lambda *a, **kw: fake)
    return fake


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_libs(server: FakeClient, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "libs")
    assert code == 0
    assert "lib-movies  Films" in out and "tvshows" in out


def test_ls_shows_progress_and_watched(server: FakeClient, capsys) -> None:
    code, out, _ = run(capsys, "ls", "lib-movies")
    assert code == 0
    dune = next(line for line in out.splitlines() if "Dune" in line)
    assert dune.endswith("à 0:33:00")
    assert next(line for line in out.splitlines() if "Blade Runner" in line).endswith("vu")
    assert "10 élément(s)" in out


def test_search(server: FakeClient, capsys) -> None:
    code, out, _ = run(capsys, "search", "inter")
    assert code == 0 and "Interstellar (2014)" in out
    _, out, _ = run(capsys, "search", "zzz")
    assert "(vide)" in out


def test_not_logged_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "config.json")
    code, _, err = run(capsys, "libs")
    assert code == 1 and "Non connecté" in err


def test_auth_error_exit_code(server: FakeClient, capsys) -> None:
    server.fail_auth = True
    code, _, err = run(capsys, "libs")
    assert code == 2 and "Reconnectez-vous" in err


def test_login_saves_token_never_password(server: FakeClient, monkeypatch, capsys) -> None:
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: "secret")
    code, out, _ = run(capsys, "login", "--server", "jellyfin.test", "--user", "alice")
    assert code == 0 and "Jellyfin 12.4.0" in out and "alice" in out
    saved = json.loads(config.config_path().read_text(encoding="utf-8"))
    assert saved["token"] == "new-token"
    assert "secret" not in config.config_path().read_text(encoding="utf-8")


def test_login_wrong_password(server: FakeClient, monkeypatch, capsys) -> None:
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: "nope")
    code, _, err = run(capsys, "login", "--server", "http://jellyfin.test", "--user", "alice")
    assert code == 2 and "Accès refusé" in err


def test_logout(server: FakeClient, capsys) -> None:
    code, out, _ = run(capsys, "logout")
    assert code == 0 and "Déconnecté" in out
    assert ("logout", ()) in server.calls
    assert not config.load().is_logged_in


def test_play_by_title_reports_direct_play(server: FakeClient, monkeypatch, capsys) -> None:
    def script(m: FakeMPV) -> None:
        m.set("duration", 100.0)
        m.track_list = [{"type": "audio", "id": 1, "ff-index": 2, "selected": True}]
        m.emit("file-loaded")
        m.emit("playback-restart")
        m.end()

    module = fake_mpv_module(script)
    monkeypatch.setattr(player, "_mpv", module)
    code, out, _ = run(capsys, "play", "Interstellar", "--from-start")
    assert code == 0
    assert "Trouvé : Interstellar (2014)" in out
    assert "# 3 Audio" in out  # the source's streams
    assert "Lecture signalée au serveur (Direct Play)." in out
    assert "Arrêt à 0:01:40 (fin)" in out
    names = [c[0] for c in server.calls]
    assert "report_start" in names and "report_stopped" in names
    m = module.created[0]
    assert m.url is not None and "static=true" in m.url
    assert m.options["http_header_fields"].startswith("Authorization: MediaBrowser Token=")


def test_play_ambiguous_title(server: FakeClient, capsys) -> None:
    code, out, err = run(capsys, "play", "a")
    assert code == 1 and "Plusieurs résultats" in err
    assert "Interstellar" in out  # the candidates are listed


def test_play_unknown_title(server: FakeClient, capsys) -> None:
    code, _, err = run(capsys, "play", "zzz")
    assert code == 1 and "Aucun film" in err


def args(**kw: Any) -> argparse.Namespace:
    return argparse.Namespace(**{"resume": False, "from_start": False, **kw})


def test_choose_start(monkeypatch: pytest.MonkeyPatch) -> None:
    item = {"UserData": {"PlaybackPositionTicks": 600 * 10_000_000}}
    assert cli.choose_start({}, args()) == 0.0
    assert cli.choose_start(item, args(resume=True)) == 600.0
    assert cli.choose_start(item, args(from_start=True)) == 0.0
    answers = iter(["?", "d"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    assert cli.choose_start(item, args()) == 0.0
    monkeypatch.setattr("builtins.input", lambda _prompt: "")
    assert cli.choose_start(item, args()) == 600.0


def test_helpers() -> None:
    assert cli.is_item_id("0123456789abcdef0123456789ABCDEF")
    assert cli.is_item_id("01234567-89ab-cdef-0123-456789abcdef")
    assert not cli.is_item_id("Interstellar")
    assert cli.fmt_time(3725.9) == "1:02:05"
    ep = {"Type": "Episode", "SeriesName": "Dark", "ParentIndexNumber": 1, "IndexNumber": 3,
          "Name": "Hier"}
    assert cli.item_label(ep) == "Dark S01E03 - Hier"
