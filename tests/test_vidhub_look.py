"""Home rows, my list, right-click menu, surprise, tint, speed and sleep timer."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QMenu

from jellyplayer.ui import labels, theme
from jellyplayer.ui.details import DetailsPage, SeriesPage
from jellyplayer.ui.grid import GridPage
from jellyplayer.ui.item_menu import build_item_menu
from jellyplayer.ui.player_controls import SLEEP_AT_END, ControlsOverlay
from jellyplayer.ui.settings import SettingsDialog
from tests.fakes import FakeClient
from tests.test_playback import FakePlay
from tests.test_ui_flow import cfg_path, logged_cfg, make_window  # noqa: F401

S = 10_000_000


def test_card_labels() -> None:
    item = {"RunTimeTicks": 1429 * S, "CommunityRating": 7.16,
            "UserData": {"PlaybackPositionTicks": 327 * S, "Played": True}}
    assert labels.clock_label(item) == "05:27 / 23:49"
    assert labels.progress(item) == 0.0  # seen: no bar in the grids…
    assert labels.position_fraction(item) == pytest.approx(327 / 1429)  # …but one to resume
    assert labels.fmt_clock(3725) == "1:02:05"
    assert labels.rating_badge(item) == "7.2" and labels.rating_badge({}) == ""
    assert labels.ends_at({"RunTimeTicks": 5400 * S}, 1800, datetime(2026, 1, 1, 23, 30)) == (
        "Fin à 00:30"
    )
    assert labels.clock_label({}) == labels.ends_at({}) == ""


def test_tech_chips() -> None:
    video = {"Type": "Video", "Width": 3840, "Height": 1600, "Codec": "hevc", "BitDepth": 10,
             "VideoRangeType": "HDR10"}
    audio = {"Type": "Audio", "Channels": 8, "Profile": "Dolby TrueHD + Dolby Atmos"}
    assert labels.tech_chips({"MediaStreams": [video, audio]}) == [
        "4K", "HDR", "HEVC 10 bits", "Atmos", "7.1",
    ]
    sdr = {"Type": "Video", "Width": 1920, "Height": 804, "Codec": "h264", "VideoRangeType": "SDR"}
    assert labels.tech_chips({"MediaStreams": [sdr]}) == ["1080p", "H.264"]
    assert labels.tech_chips(None) == []


def test_tint_is_dark_and_absent_in_the_light_theme(qapp) -> None:
    assert labels.blurhash_color("L0") is None
    assert labels.blurhash_color("L00000fQ") == (0, 0, 0)
    for rgb in ((255, 255, 255), (255, 0, 0), (0, 0, 0), (20, 90, 200)):
        assert max(labels.tint_color(rgb)) <= 64
    theme.apply(qapp, "dark")
    assert theme.page_color((50, 30, 20)).name() == "#321e14"
    theme.apply(qapp, "light")
    assert theme.page_color((50, 30, 20)).name() == theme.LIGHT.bg
    theme.apply(qapp, "dark")


def test_home_rows_keep_the_saved_order() -> None:
    assert [r for r, _ in labels.home_rows(None)] == [r for r, _ in labels.HOME_ROWS]
    rows = labels.home_rows([{"id": "genres"}, {"id": "gone"}, {"id": "resume", "on": False}])
    assert rows[:2] == [("genres", True), ("resume", False)]
    assert len(rows) == len(labels.HOME_ROWS)
    # a row added since comes after the one it follows by default, not at the end
    old = [{"id": r} for r, _ in reversed(labels.HOME_ROWS) if r != "requests"]
    ids = [r for r, _ in labels.home_rows(old)]
    assert ids.index("requests") == ids.index("favorites") + 1


def test_settings_save_the_home_rows(qapp, cfg_path: Path) -> None:  # noqa: F811
    cfg = logged_cfg()
    dialog = SettingsDialog(cfg)
    dialog.rows.item(0).setCheckState(Qt.CheckState.Unchecked)
    dialog.rows.insertItem(0, dialog.rows.takeItem(dialog.rows.count() - 1))
    dialog.apply()
    assert labels.home_rows(cfg.prefs["home"])[:2] == [("genres", True), ("resume", False)]


def test_home_my_list_menu_and_surprise(
    qapp, wait_until, tmp_path: Path, cfg_path: Path  # noqa: F811
) -> None:
    client = FakeClient()
    client.movies[0]["UserData"].update(Played=True, IsFavorite=True)
    play = FakePlay(position=1500.0)
    win = make_window(logged_cfg(), client, tmp_path, play)
    shell = win.shell
    assert shell is not None
    home = shell.home
    dune_id = client.movies[0]["Id"]
    client.resume_items = lambda limit=24: [client.item(dune_id)]  # type: ignore[method-assign]
    home.refresh()
    wait_until(lambda: home.favorites.model.rowCount() == 1 and home.media.model.rowCount() == 2)
    wait_until(lambda: [i["Id"] for i in home.resume.model.items] == [dune_id])

    # A click on « Reprendre la lecture » plays where it was left, even a title seen before.
    dune = home.resume.model.items[0]
    home.resume.view.item_activated.emit(dune)
    wait_until(lambda: "Arrêté à" in shell.playing_label.text())
    assert play.calls[0][2]["start"] == pytest.approx(1980.0)

    # Hidden rows
    shell.session.cfg.prefs["home"] = [{"id": "media", "on": False}]
    shell.session.prefs_changed.emit()
    assert not home.media.isVisibleTo(home) and home.favorites.isVisibleTo(home)

    # « Ma liste » follows the menu's changes
    shell.open_favorites()
    page = shell.current
    assert isinstance(page, GridPage)
    wait_until(lambda: page.model.rowCount() == 1)

    def menu_for(item: dict) -> dict:
        menu = build_item_menu(shell, shell.session, item, play=shell.play_title,
                               open_item=shell.open_item, on_error=shell._action_failed)
        assert isinstance(menu, QMenu)
        return {a.text(): a for a in menu.actions() if a.text()}

    movie = client.item(client.movies[2]["Id"])
    actions = menu_for(movie)
    assert "Oublier la position de lecture" not in actions
    actions["Ajouter à ma liste"].trigger()
    wait_until(lambda: page.model.rowCount() == 2)
    actions = menu_for(page.model.items[0])
    actions["Retirer de ma liste"].trigger()
    actions["Oublier la position de lecture"].trigger()
    wait_until(lambda: ("clear_resume", (dune["Id"],)) in client.calls)
    wait_until(lambda: page.model.rowCount() == 1)
    person = {"Id": "p", "Type": "Actor", "Name": "X"}
    shell.show_item_menu(person, QPoint(0, 0))  # no menu, no error

    # Surprise: a second try replaces the first page
    shell.surprise_button.click()
    wait_until(lambda: isinstance(shell.current, (DetailsPage, SeriesPage)))
    first, depth = shell.current, len(shell.history)
    shell.surprise_button.click()
    wait_until(lambda: shell.current is not first)
    assert len(shell.history) == depth
    shell.current.favorite_button.click()
    wait_until(lambda: shell.current.favorite_button.isEnabled())
    win.close()


def test_options_menu_speed_and_timer(qapp) -> None:
    c = ControlsOverlay()
    speeds: list[float] = []
    c.speed_selected.connect(speeds.append)
    c.set_property("speed", 1.5)
    subs = {m.title(): m for m in c.build_options_menu().findChildren(QMenu)}
    speed = {a.text(): a for a in subs["Vitesse de lecture : 1,5×"].actions()}
    assert speed["1,5×"].isChecked() and not speed["Normale"].isChecked()
    speed["2×"].trigger()
    timer = {a.text(): a for a in subs["Arrêter la lecture : Désactivé"].actions()}
    timer["30 min"].trigger()
    assert speeds == [2.0] and c.sleep == 30


def test_sleep_timer_pauses_and_blocks_the_next_episode(
    qapp, wait_until, tmp_path: Path, cfg_path: Path, monkeypatch  # noqa: F811
) -> None:
    win = make_window(logged_cfg(), FakeClient(), tmp_path)
    shell = win.shell
    assert shell is not None
    controls = shell.player_page.controls
    controls.sleep_selected.emit(15)
    assert shell._sleep_timer.isActive() and shell._sleep_timer.interval() == 15 * 60_000
    controls.sleep_selected.emit(0)
    assert not shell._sleep_timer.isActive()

    episode = {"Id": "e", "Type": "Episode", "SeriesId": "s"}
    monkeypatch.setattr(type(shell), "in_player", property(lambda _s: True))
    assert shell._offers_next(episode)
    controls.sleep_selected.emit(SLEEP_AT_END)
    assert not shell._offers_next(episode)

    sent: list[tuple[str, ...]] = []
    monkeypatch.setattr(type(shell.session.playback), "is_playing", property(lambda _s: True))
    monkeypatch.setattr(shell.session.playback, "send_command", lambda *a: sent.append(a))
    shell._on_sleep()
    assert sent[0] == ("set", "pause", "yes") and controls.sleep == 0
    monkeypatch.undo()
    win.close()
