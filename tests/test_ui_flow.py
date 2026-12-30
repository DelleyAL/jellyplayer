"""End-to-end UI flows on the real widgets, with the fake server and a fake mpv."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QPushButton

from jellyplayer import config
from jellyplayer.ui.details import DetailsPage, SeriesPage
from jellyplayer.ui.grid import GridPage
from jellyplayer.ui.login import login_error_message
from jellyplayer.ui.main_window import MainWindow
from jellyplayer.ui.playback import PlaybackController
from tests.fakes import FakeClient
from tests.test_playback import FakePlay


@pytest.fixture
def cfg_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "config.json"
    monkeypatch.setattr(config, "config_path", lambda: path)
    return path


def make_window(
    cfg: config.Config, client: FakeClient, tmp_path: Path, play: Any = None
) -> MainWindow:
    win = MainWindow(
        cfg,
        client_factory=lambda *a, **k: client,
        cache_dir=tmp_path / "cache",
        playback_factory=lambda c: PlaybackController(c, play=play or FakePlay()),
    )
    win.resize(1280, 800)
    win.show()
    return win


def logged_cfg() -> config.Config:
    return config.Config(server_url="http://jellyfin.test", user_id="u1", token="tok")


def test_login_errors_then_success_saves_token_not_password(
    qapp, wait_until, tmp_path: Path, cfg_path: Path
) -> None:
    client = FakeClient(token=None, user_id=None)
    cfg = config.Config()
    win = make_window(cfg, client, tmp_path)
    login = win.login
    assert win.stack.currentWidget() is login
    assert not login.button.isEnabled()  # user name missing

    login.user_edit.setText("sam")
    login.password_edit.setText("faux")
    login.submit()
    wait_until(lambda: login.message.isVisible() and "incorrect" in login.message.text())

    login.password_edit.setText("secret")
    login.submit()
    wait_until(lambda: win.shell is not None)
    assert login.password_edit.text() == ""
    saved = json.loads(cfg_path.read_text())
    assert saved["token"] == "new-token" and saved["user_id"] == "u1"
    assert "secret" not in cfg_path.read_text()
    win.close()


def test_home_library_details_play_and_mark_played(
    qapp, wait_until, tmp_path: Path, cfg_path: Path
) -> None:
    client = FakeClient()
    play = FakePlay(position=1500.0)
    win = make_window(logged_cfg(), client, tmp_path, play)
    shell = win.shell
    assert shell is not None
    home = shell.home

    # Home rows load asynchronously; the music library is not shown.
    wait_until(lambda: home.resume.model.rowCount() == 2 and len(home.libraries) == 2)
    wait_until(lambda: all(s.model.rowCount() > 0 for _, s in home.libraries))
    assert [b.text() for b in shell.nav_group.buttons() if b.isVisible()] == [
        "Accueil", "Films", "Séries", "Ma liste",
    ]
    # Banner and discovery rows
    wait_until(lambda: home.hero.isVisibleTo(home) and len(home.hero.items) > 1)
    first = home.hero.current
    home.hero.show_index(1)
    assert home.hero.current is not first
    wait_until(lambda: len(home.genre_sections) > 0)
    wait_until(lambda: home.because.model.rowCount() > 0)
    assert home.because.title.text() == "Parce que vous avez regardé Blade Runner 2049"

    # Library grid
    shell.open_library(client.views[0])
    grid = shell.current
    assert isinstance(grid, GridPage)
    wait_until(lambda: grid.model.rowCount() == len(client.movies))
    assert grid.count_label.text() == "10 éléments"
    grid.filter_edit.setText("dune")
    wait_until(lambda: grid.model.rowCount() == 1)

    # Details: resume offered, tracks from the server's defaults
    dune = grid.model.items[0]
    shell.open_item(dune)
    page = shell.current
    assert isinstance(page, DetailsPage)
    wait_until(lambda: page.audio_combo.count() == 2)
    assert page.play_button.text() == "▶  Reprendre à 0:33:00"
    assert page.restart_button.isVisible()
    assert page.audio_combo.currentData() == 3  # VO (English) by default
    assert page.subtitle_combo.currentData() is None  # no subtitles by default
    assert page.subtitle_combo.itemText(1) == "Français — complet — externe"
    assert page.subtitle_combo.itemText(2) == "Français — forcé"

    # Choose English audio + external subtitles, resume.
    page.audio_combo.setCurrentIndex(page.audio_combo.findData(3))
    page.subtitle_combo.setCurrentIndex(page.subtitle_combo.findData(0))
    page.play_button.click()
    wait_until(lambda: "Arrêté à 0:25:00" in shell.playing_label.text())
    url, _headers, kw = play.calls[0]
    assert kw["start"] == pytest.approx(1980.0)
    assert play.mpv.aid == 2  # English
    assert play.mpv.sid == 3  # the .srt added with sub-add
    stopped = [c for c in client.calls if c[0] == "report_stopped"]
    assert stopped and stopped[0][1][1]["position_ticks"] == 1500 * 10_000_000

    # Mark as played
    page.played_button.click()
    wait_until(lambda: page.played_button.text() == "Marquer comme non vu")
    assert ("set_played", (dune["Id"], True)) in client.calls
    assert page.play_button.text() == "▶  Lire"

    # Discovery: tagline, cast, similar titles, genre and person grids
    assert page.tagline.text() == f"L'accroche de {dune['Name']}"
    assert "Réalisation : Réalisatrice" in page.credits.text()
    wait_until(lambda: page.similar_section.model.rowCount() == len(client.movies) - 1)
    assert [p["Role"] for p in page.cast_section.model.items] == ["Héros"]
    chip = page.genres.findChildren(QPushButton)[0]
    chip.click()
    genre_grid = shell.current
    assert isinstance(genre_grid, GridPage) and genre_grid.genres == [chip.text()]
    wait_until(lambda: genre_grid.model.rowCount() == len(client.movies))
    shell.back()
    shell.open_item(page.cast_section.model.items[0])
    person_grid = shell.current
    assert isinstance(person_grid, GridPage) and person_grid.person_ids
    wait_until(lambda: person_grid.model.rowCount() > 0)
    assert person_grid.title_label.text().startswith("Avec Acteur")
    shell.back()

    # Back to the grid, then home
    shell.back()
    assert shell.current is grid
    shell.go_home()
    assert shell.current is home and len(shell.history) == 1
    win.close()


def test_series_page_and_search(qapp, wait_until, tmp_path: Path, cfg_path: Path) -> None:
    client = FakeClient()
    play = FakePlay()
    win = make_window(logged_cfg(), client, tmp_path, play)
    shell = win.shell
    assert shell is not None
    severance = client.series[0]
    shell.open_item(severance)
    page = shell.current
    assert isinstance(page, SeriesPage)
    wait_until(lambda: page.model.rowCount() == 5)
    # Next up = S02E01 (season 1 watched), already started: resume button, season 2 tab
    assert page.next_button.text() == "▶  Reprendre S02E01 à 0:18:00"
    assert page.tabs.count() == 2 and page.tabs.currentIndex() == 1
    page.tabs.setCurrentIndex(0)
    wait_until(lambda: page.model.items[0]["Name"].endswith("saison 1"))

    page.next_button.click()
    wait_until(lambda: bool(play.calls) and not shell.session.playback.is_playing)
    assert play.calls[0][2]["start"] == pytest.approx(1080.0)

    # Episode -> details -> series link
    ep = page.model.items[0]
    shell.open_item(ep)
    details = shell.current
    assert isinstance(details, DetailsPage)
    assert details.series_link.text() == "Severance · S01E01"

    shell.search("in")
    results = shell.current
    assert isinstance(results, GridPage)
    wait_until(lambda: results.model.rowCount() > 0)
    assert {i["Name"] for i in results.model.items} == {"Interstellar"}
    query = [c for c in client.calls if c[0] == "items"][-1][1][1]
    assert query["recursive"] is True and query["search_term"] == "in"
    assert query["include_item_types"] == ["Movie", "Series", "Episode"]
    shell.search("dark")  # replaces the previous search page
    assert shell.history.count(results) == 0
    win.close()


def test_expired_token_returns_to_login(qapp, wait_until, tmp_path: Path, cfg_path: Path) -> None:
    client = FakeClient()
    client.fail_auth = True
    cfg = logged_cfg()
    win = make_window(cfg, client, tmp_path)
    wait_until(lambda: win.shell is None and win.stack.currentWidget() is win.login)
    assert "reconnectez-vous" in win.login.message.text()
    assert not cfg.is_logged_in
    win.close()


def test_logout_revokes_token_and_clears_config(
    qapp, wait_until, tmp_path: Path, cfg_path: Path
) -> None:
    client = FakeClient()
    cfg = logged_cfg()
    win = make_window(cfg, client, tmp_path)
    assert win.shell is not None
    win.logout()
    assert win.stack.currentWidget() is win.login
    wait_until(lambda: ("logout", ()) in client.calls and client.closed)
    saved = json.loads(cfg_path.read_text())
    assert saved["token"] == "" and saved["user_id"] == ""
    win.close()


def test_login_error_messages() -> None:
    from jellyplayer.api import AuthError, JellyfinError, NotFoundError

    server = "http://jellyfin.local"
    assert "incorrect" in login_error_message(AuthError("401"), server)
    assert "404" in login_error_message(NotFoundError("x"), server)
    assert "injoignable" in login_error_message(JellyfinError("Serveur injoignable"), server)
    assert "ne répond pas" in login_error_message(JellyfinError("Délai dépassé"), server)
