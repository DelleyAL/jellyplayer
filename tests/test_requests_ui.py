"""« Demandes » in the PC app: tab, home row with ✓ and ✕, pages, search, settings."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from jellyplayer import config
from jellyplayer.catalogue import ROWS
from jellyplayer.seerr import SeerrClient
from jellyplayer.ui import requests as pages
from jellyplayer.ui import session as session_module
from jellyplayer.ui.cards import PAD, CardView, quick_rects
from jellyplayer.ui.details import DetailsPage
from jellyplayer.ui.discover import CategoryPage
from jellyplayer.ui.main_window import MainWindow
from jellyplayer.ui.requests import RequestPage, RequestsPage
from jellyplayer.ui.settings import SettingsDialog
from tests.fakes import FakeSeerr
from tests.test_ui_flow import cfg_path, logged_cfg, make_window  # noqa: F401

URL = "http://seerr.test"
Wait = Callable[..., None]


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> FakeSeerr:
    fake = FakeSeerr()

    def factory(url: str, jellyfin: Any, *, cookie: str = "") -> SeerrClient:
        return SeerrClient(url, jellyfin, cookie=cookie, transport=httpx.MockTransport(fake.answer))

    monkeypatch.setattr(session_module, "SeerrClient", factory)
    monkeypatch.setattr(session_module, "fetch_picture", lambda _path, _width: b"")
    return fake


def open_app(server: FakeSeerr, tmp_path: Path, user: str = "u1") -> tuple[MainWindow, Any]:
    cfg = logged_cfg()
    cfg.user_id = user
    cfg.prefs["seerr"] = URL
    win = make_window(cfg, server.jellyfin(user), tmp_path)
    return win, win.shell


def press(view: CardView, row: int, accept: bool) -> None:
    rect, k = view.visualRect(view.model().index(row, 0)), view.kind
    img = QRectF(rect.x() + (rect.width() - k.image_w) / 2, rect.y() + PAD, k.image_w, k.image_h)
    spot = quick_rects(img)[0 if accept else 1].center().toPoint()
    QTest.mouseMove(view.viewport(), spot)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=spot)


def test_nothing_without_an_address(
    qapp, wait_until: Wait, tmp_path: Path, cfg_path: Path, server: FakeSeerr  # noqa: F811
) -> None:
    win = make_window(logged_cfg(), server.jellyfin("u1"), tmp_path)
    shell = win.shell
    wait_until(lambda: bool(shell.views))
    assert not shell.requests_button.isVisible() and shell.home.requests.isHidden()
    shell.open_requests()
    assert shell.current is shell.home
    # the settings switch it on, then off again
    shell.session.cfg.prefs["seerr"] = URL
    shell.session.prefs_changed.emit()
    wait_until(lambda: shell.home.requests.isVisible() and shell.waiting_label.text() == "1")
    assert shell.requests_button.isVisible()
    shell.session.cfg.prefs["seerr"] = ""
    shell.session.prefs_changed.emit()
    assert not shell.requests_button.isVisible() and not shell.waiting_label.isVisible()
    assert shell.home.requests.isHidden()
    win.close()


def test_accept_and_refuse_on_the_poster(
    qapp, wait_until: Wait, tmp_path: Path, cfg_path: Path, server: FakeSeerr,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server._add("u2", {"mediaType": "tv", "mediaId": 3, "seasons": [1]})
    win, shell = open_app(server, tmp_path)
    row = shell.home.requests
    wait_until(lambda: row.model.rowCount() == 2 and shell.waiting_label.isVisible())
    assert [(i["Name"], i["Subtitle"], i["Quick"]) for i in row.model.items] == [
        ("Série 3", "Par Léa", True), ("Film 7", "Par Léa", True)]
    # directly under « Ma liste »
    order = [shell.home._layout.itemAt(i).widget() for i in range(shell.home._layout.count())]
    groups = shell.home._groups
    assert order.index(groups["requests"]) == order.index(groups["favorites"]) + 1

    shell.home.ensureWidgetVisible(row)
    answers = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: answers.pop(0))
    press(row.view, 0, accept=False)  # « Non »
    assert [r["status"] for r in server.requests] == [1, 1]
    press(row.view, 0, accept=False)
    wait_until(lambda: [r["status"] for r in server.requests] == [1, 3])
    wait_until(lambda: row.model.items[0]["Name"] == "Film 7" and row.model.items[0]["Quick"])
    press(row.view, 0, accept=True)
    assert not row.model.items[0]["Quick"]  # one press is enough
    wait_until(lambda: [r["status"] for r in server.requests] == [2, 3])
    wait_until(lambda: not shell.waiting_label.isVisible())
    assert shell.current is shell.home  # the poster itself was not opened
    win.close()


def test_a_failed_decision_gives_the_buttons_back(
    qapp, wait_until: Wait, tmp_path: Path, cfg_path: Path, server: FakeSeerr  # noqa: F811
) -> None:
    win, shell = open_app(server, tmp_path)
    row = shell.home.requests
    wait_until(lambda: row.model.rowCount() == 1 and shell.waiting_label.isVisible())
    server.next_answer = httpx.Response(500, json={"message": "Radarr est arrêté"})
    pages.quick_answer(row, shell.session, row.model.items[0], True)
    wait_until(lambda: "Radarr" in shell.playing_label.text())
    assert row.model.items[0]["Quick"]
    win.close()


def test_page_of_the_administrator(
    qapp, wait_until: Wait, tmp_path: Path, cfg_path: Path, server: FakeSeerr  # noqa: F811
) -> None:
    win, shell = open_app(server, tmp_path)
    wait_until(lambda: shell.waiting_label.isVisible())
    shell.requests_button.click()
    page = shell.current
    assert isinstance(page, RequestsPage)
    rows = page.discover.sections
    wait_until(lambda: bool(page.decisions) and rows["trending/movie"].model.rowCount() == 2)
    wait_until(lambda: rows["trending/tv"].model.rowCount() == 1)
    assert page.mine.isHidden() and page.discover.isVisible()
    page.search_edit.setText("série")
    wait_until(lambda: page.model.rowCount() == 1)
    assert page.rows.isHidden()
    page.search_edit.setText("introuvable")
    wait_until(lambda: "Aucun résultat" in page.status.text())
    page.search_edit.clear()
    wait_until(lambda: page.rows.isVisible() and not page.status.isVisible())

    shell.open_item(page.decisions[0].card)
    title = shell.current
    assert isinstance(title, RequestPage)
    wait_until(lambda: bool(title.answers))
    assert title.send_button is None
    title.answers[0].accept_button.click()
    wait_until(lambda: server.requests[0]["status"] == 2 and not title.answers)
    wait_until(lambda: not page.decisions)  # the page under it follows
    win.close()


def test_categories_open(
    qapp, wait_until: Wait, tmp_path: Path, cfg_path: Path, server: FakeSeerr  # noqa: F811
) -> None:
    win, shell = open_app(server, tmp_path)
    shell.open_requests()
    root = shell.current
    rows = root.discover.sections
    wait_until(lambda: all(s.model.rowCount() for s in rows.values()) and bool(root.decisions))
    assert list(rows) == [key for key, _ in ROWS]
    assert not root.grab().isNull()  # the pictures of the genres and the logos are drawn

    # a row, whole: page after page, each title once
    rows["tv"].see_all.emit()
    page = shell.current
    assert isinstance(page, CategoryPage) and page.title_label.text() == "Séries populaires"
    wait_until(lambda: [i["Id"] for i in page.model.items] == ["tv/3", "tv/100"])
    # its genres, then one of them
    shell.back()
    rows["genreslider/movie"].see_all.emit()
    genres = shell.current
    wait_until(lambda: [i["Name"] for i in genres.model.items] == ["Action", "Comédie"])
    assert [i["Picture"] for i in genres.model.items] == ["/a.jpg", "/b.jpg"]
    shell.open_item(genres.model.items[0])
    page = shell.current
    wait_until(lambda: page.model.rowCount() == 3 and page.title_label.text() == "Films · Action")

    # accepted on its own page, or in the list: shown on every poster
    film = lambda model: next(i for i in model.items if i["Id"] == "movie/7")  # noqa: E731
    assert film(page.model)["State"]["key"] == "pending"
    root.decisions[0].buttons.accept_button.click()
    for model in (page.model, rows["movies"].model):
        wait_until(lambda m=model: film(m)["State"]["key"] == "accepted")
    win.close()


def test_a_category_that_fails(
    qapp, wait_until: Wait, tmp_path: Path, cfg_path: Path, server: FakeSeerr  # noqa: F811
) -> None:
    win, shell = open_app(server, tmp_path)
    wait_until(lambda: shell.waiting_label.isVisible())
    server.next_answer = httpx.Response(500, json={"message": "TMDB est en panne"})
    shell.open_item({"Id": "movies", "Type": "Category", "Name": "Films populaires"})
    wait_until(lambda: "TMDB" in shell.current.status.text())
    shell.current.view.near_end.emit()  # tried again
    wait_until(lambda: shell.current.model.rowCount() == 3 and shell.current.status.isHidden())
    win.close()


def test_somebody_else_asks_and_waits(
    qapp, wait_until: Wait, tmp_path: Path, cfg_path: Path, server: FakeSeerr  # noqa: F811
) -> None:
    win, shell = open_app(server, tmp_path, "u2")
    row = shell.home.requests
    wait_until(lambda: row.model.rowCount() == 1)
    assert not row.model.items[0]["Quick"] and row.model.items[0]["Subtitle"] == "Film · 2024"
    shell.search("série")
    wait_until(lambda: shell.current.missing.model.rowCount() == 1)
    shell.open_item(shell.current.missing.model.items[0])
    title = shell.current
    wait_until(lambda: title.send_button is not None)
    assert title.send_button.text() == "+  Demander 3 saisons" and not title.answers
    for box in title.season_boxes.values():
        box.setChecked(False)
    assert not title.send_button.isEnabled()
    title.season_boxes[2].setChecked(True)
    assert title.send_button.text() == "+  Demander 1 saison"
    title.send_button.click()
    wait_until(lambda: bool(server.sent))
    assert server.sent == [{"mediaType": "tv", "mediaId": 3, "seasons": [2]}]
    wait_until(lambda: "attendre" in shell.playing_label.text() and 2 not in title.season_boxes)
    assert not title.answers and not shell.waiting_label.isVisible()
    win.close()


def test_available_title_opens_in_the_library(
    qapp, wait_until: Wait, tmp_path: Path, cfg_path: Path, server: FakeSeerr  # noqa: F811
) -> None:
    win, shell = open_app(server, tmp_path)
    movie = shell.session.client.movies[0]
    server.titles["movie", 8]["mediaInfo"] = {"status": 5, "jellyfinMediaId": movie["Id"]}
    shell.open_item(pages.request_card({**server.titles["movie", 8], "mediaType": "movie"}))
    wait_until(lambda: shell.current.open_button is not None and shell.current.decides)
    assert shell.current.send_button is None
    shell.current.open_button.click()
    assert isinstance(shell.current, DetailsPage)
    win.close()


def test_the_session_is_kept_with_its_address(
    qapp, wait_until: Wait, tmp_path: Path, cfg_path: Path, server: FakeSeerr  # noqa: F811
) -> None:
    win, shell = open_app(server, tmp_path)
    wait_until(lambda: shell.waiting_label.isVisible())
    cfg = config.load(cfg_path)
    assert cfg.seerr_session.startswith(f"{URL} s")
    assert cfg.seerr_session not in repr(cfg)
    session = shell.session
    cookie = session.seerr.cookie
    session.cfg.prefs["seerr"] = "http://other.test"
    session.set_up_seerr()
    assert session.seerr.cookie == ""  # never sent to another server
    session.cfg.prefs["seerr"] = URL
    session.set_up_seerr()
    assert session.seerr.cookie == cookie
    session.cfg.clear_auth()
    assert session.cfg.seerr_session == ""
    win.close()


def test_settings(qapp, cfg_path: Path) -> None:  # noqa: F811
    cfg = logged_cfg()
    dialog = SettingsDialog(cfg)
    assert dialog.seerr.placeholderText() == "http://jellyfin.test".replace("jellyfin", "seerr")
    names = [dialog.rows.item(i).text() for i in range(dialog.rows.count())]
    assert "Demandes récentes" not in names
    dialog.seerr.setText(" seerr.test:5055/ ")
    dialog.apply()
    assert cfg.prefs["seerr"] == "http://seerr.test:5055"
    dialog = SettingsDialog(cfg)
    names = [dialog.rows.item(i).text() for i in range(dialog.rows.count())]
    assert names.index("Demandes récentes") == names.index("Ma liste") + 1
