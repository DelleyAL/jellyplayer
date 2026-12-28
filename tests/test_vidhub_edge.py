"""New look and features when things go wrong or are unusual."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QContextMenuEvent, QImage, QPainter
from PySide6.QtWidgets import QMenu, QStyleOptionViewItem

from jellyplayer import config
from jellyplayer.api import JellyfinError
from jellyplayer.player import PlaybackState
from jellyplayer.ui import theme
from jellyplayer.ui.cards import PERSON, POSTER, THUMB, CardView, ItemsModel
from jellyplayer.ui.details import DetailsPage
from jellyplayer.ui.grid import FILTERS, GridPage
from jellyplayer.ui.item_menu import build_item_menu
from jellyplayer.ui.player_controls import SLEEP_AT_END, SLEEPS, SPEEDS
from tests.fakes import FakeClient
from tests.test_ui_flow import cfg_path, logged_cfg, make_window  # noqa: F401

S = 10_000_000


@pytest.fixture
def opened(
    qapp: Any, tmp_path: Path, cfg_path: Path  # noqa: F811
) -> Iterator[tuple[Any, FakeClient]]:
    client = FakeClient()
    win = make_window(logged_cfg(), client, tmp_path)
    yield win.shell, client
    win.close()


def failing(*_a: Any, **_k: Any) -> Any:
    raise JellyfinError("Erreur serveur 500")


@pytest.mark.parametrize("kind", [POSTER, THUMB, PERSON], ids=lambda k: k.name)
@pytest.mark.parametrize("context", ["default", "resume", "season"])
@pytest.mark.parametrize("mode", ["dark", "light"])
def test_every_card_can_be_painted(
    qapp: Any, opened: Any, kind: Any, context: str, mode: str
) -> None:
    shell, _client = opened
    theme.apply(qapp, mode)
    items: list[dict[str, Any]] = [
        {"Id": "a", "Type": "Movie"},
        {"Id": "b", "Type": "Movie", "Name": "Film", "RunTimeTicks": 100 * S,
         "CommunityRating": 10,
         "UserData": {"PlaybackPositionTicks": 100 * S, "IsFavorite": True, "Played": True}},
        {"Id": "c", "Type": "Series", "Name": "Série", "UserData": {"UnplayedItemCount": 250}},
        {"Id": "d", "Type": "Episode", "Name": None, "RunTimeTicks": 100 * S,
         "UserData": {"PlaybackPositionTicks": S}},
    ]
    model = ItemsModel(shell.session.images, kind, context=context)
    view = CardView(model)
    model.set_items(items)
    image = QImage(kind.size, QImage.Format.Format_ARGB32)
    for row in range(len(items)):
        image.fill(Qt.GlobalColor.transparent)
        option = QStyleOptionViewItem()
        option.rect = QRect(QPoint(0, 0), kind.size)
        painter = QPainter(image)
        view.itemDelegate().paint(painter, option, model.index(row))
        painter.end()
        assert image.pixelColor(kind.size.width() // 2, kind.image_h // 2).alpha() == 255
    theme.apply(qapp, "dark")


def test_right_click_opens_the_menu_of_that_card(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    shell.open_library(client.views[0])
    page = shell.current
    wait_until(lambda: page.model.rowCount() > 2)
    asked: list[str] = []
    monkeypatch.setattr(shell, "show_item_menu", lambda item, _pos: asked.append(item["Id"]))
    spot = page.view.visualRect(page.model.index(1)).center()
    page.view.contextMenuEvent(
        QContextMenuEvent(QContextMenuEvent.Reason.Mouse, spot, page.view.mapToGlobal(spot))
    )
    outside = QPoint(-50, -50)
    page.view.contextMenuEvent(
        QContextMenuEvent(QContextMenuEvent.Reason.Mouse, outside, outside)
    )
    assert asked == [page.model.items[1]["Id"]]


@pytest.mark.parametrize("kind", ["Actor", "Season", "CollectionFolder", "Trailer", None])
def test_no_menu_for_what_is_not_a_title(opened: Any, kind: str | None) -> None:
    shell, _client = opened
    assert build_item_menu(shell, shell.session, {"Id": "x", "Type": kind}, play=failing,
                           open_item=failing, on_error=failing) is None


@pytest.mark.parametrize(("played", "ticks", "first"), [
    (False, 0, "Lire"), (False, 60 * S, "Reprendre"), (True, 60 * S, "Lire"), (True, 0, "Lire"),
])
def test_menu_words_follow_the_state(opened: Any, played: bool, ticks: int, first: str) -> None:
    shell, _client = opened
    item = {"Id": "x", "Type": "Movie",
            "UserData": {"Played": played, "PlaybackPositionTicks": ticks}}
    menu = build_item_menu(shell, shell.session, item, play=failing, open_item=failing,
                           on_error=failing)
    assert isinstance(menu, QMenu)
    texts = [a.text() for a in menu.actions()]
    assert texts[0] == first
    assert ("Marquer comme non vu" in texts) is played
    assert ("Oublier la position de lecture" in texts) is (ticks > 0)


def test_server_error_from_the_menu_is_shown(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    monkeypatch.setattr(client, "set_favorite", failing)
    menu = build_item_menu(shell, shell.session, client.movies[0], play=failing,
                           open_item=failing, on_error=shell._action_failed)
    assert menu is not None
    next(a for a in menu.actions() if a.text() == "Ajouter à ma liste").trigger()
    wait_until(lambda: "Erreur serveur 500" in shell.playing_label.text())


def test_favorite_button_stays_right_after_an_error(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    monkeypatch.setattr(client, "set_favorite", failing)
    shell.open_item(client.movies[3])
    page = shell.current
    assert isinstance(page, DetailsPage)
    page.favorite_button.click()
    wait_until(lambda: "Erreur serveur 500" in page.message.text())
    assert page.favorite_button.isEnabled() and page.favorite_button.text() == "♡  Ma liste"


def test_surprise_when_everything_is_seen_or_the_server_fails(
    opened: Any, wait_until: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    for item in client.movies + client.series:
        item["UserData"]["Played"] = True
    shell.surprise_me()
    wait_until(lambda: "Tout est déjà vu" in shell.playing_label.text())
    monkeypatch.setattr(client, "items", failing)
    shell.surprise_me()
    wait_until(lambda: "Erreur serveur 500" in shell.playing_label.text())
    assert shell.current is shell.home


def test_grid_filters_add_to_the_page_filter(opened: Any, wait_until: Any) -> None:
    shell, client = opened
    client.movies[1]["UserData"]["IsFavorite"] = True  # the only movie already seen
    client.movies[2]["UserData"]["IsFavorite"] = True
    shell.open_favorites()
    page = shell.current
    assert isinstance(page, GridPage)
    wait_until(lambda: page.model.rowCount() == 2)
    for label, expected in (("Non vus", client.movies[2]), ("Vus", client.movies[1])):
        page.seen_combo.setCurrentIndex([name for name, _ in FILTERS].index(label))
        wait_until(lambda e=expected: [i["Id"] for i in page.model.items] == [e["Id"]])


def test_broken_saved_rows_do_not_break_the_home_page(
    qapp: Any, wait_until: Any, tmp_path: Path, cfg_path: Path  # noqa: F811
) -> None:
    cfg = config.Config(server_url="http://jellyfin.test", user_id="u1", token="tok")
    cfg.prefs["home"] = ["x", None, {"id": "?"}, {"id": "genres", "on": False}]
    win = make_window(cfg, FakeClient(), tmp_path)
    home = win.shell.home if win.shell else None
    assert home is not None
    wait_until(lambda: home.next_up.model.rowCount() > 0)
    assert not home.genre_sections and not home._genres_loaded
    cfg.prefs["home"] = []  # back to the default rows: genres are loaded at last
    win.shell.session.prefs_changed.emit()  # type: ignore[union-attr]
    wait_until(lambda: len(home.genre_sections) > 0)
    win.close()


def test_timer_at_the_end_stops_after_this_episode_only(
    opened: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell, client = opened
    episode = client.episodes(client.series[0]["Id"])[0]
    state = PlaybackState(reached_end=True)
    monkeypatch.setattr(type(shell), "in_player", property(lambda _s: True))
    looked: list[Any] = []
    monkeypatch.setattr(shell, "_find_next", looked.append)
    monkeypatch.setattr(shell, "_leave_player", lambda: None)
    controls = shell.player_page.controls
    controls.sleep_selected.emit(SLEEP_AT_END)
    shell._on_playback_finished(episode, state)
    assert looked == [] and controls.sleep == 0
    shell._on_playback_finished(episode, state)
    assert looked == [episode]  # the timer is over: next episodes are offered again


def test_choices_are_the_same_as_on_the_other_apps() -> None:
    web = Path("web/js/player.js").read_text(encoding="utf-8")
    assert f"const SPEEDS = [{', '.join(f'{v:g}' for _, v in SPEEDS)}];" in web
    minutes = ", ".join("SLEEP_END" if v == SLEEP_AT_END else str(v) for _, v in SLEEPS)
    assert f"const SLEEP_CHOICES = [{minutes}];" in web
    tv = Path("android-tv/app/src/main/java/ch/jellyplayer/tv/PlayerActivity.java").read_text(
        encoding="utf-8"
    )
    assert "SPEEDS = {" + ", ".join(f"{v:g}f" for _, v in SPEEDS) + "}" in tv
    assert "SLEEP_MINUTES = {" + minutes.replace("SLEEP_END", "SLEEP_AT_END") + "}" in tv
    for name, _ in SPEEDS + SLEEPS:
        assert f'"{name}"' in tv
