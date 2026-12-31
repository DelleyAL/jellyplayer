"""Home rows scrolling and the player page embedded in the main window."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent

from jellyplayer.ui.cards import POSTER, CardView, ItemsModel
from jellyplayer.ui.images import ImageCache
from jellyplayer.ui.playback import PlaybackController, PlayRequest
from tests.fakes import FakeClient
from tests.test_playback import FakePlay
from tests.test_ui_flow import cfg_path, logged_cfg, make_window  # noqa: F401


def wheel(dx: int, dy: int, shift: bool = False) -> QWheelEvent:
    mods = Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier
    return QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(dx, dy),
        Qt.MouseButton.NoButton,
        mods,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )


def make_row(tmp_path: Path) -> CardView:
    images = ImageCache(lambda _ref: b"", tmp_path / "cache")
    model = ItemsModel(images, POSTER)
    model.set_items([{"Id": str(i), "Name": f"Film {i}", "Type": "Movie"} for i in range(30)])
    view = CardView(model, horizontal=True)
    view.resize(800, view.height())
    view.show()
    return view


def test_vertical_wheel_on_a_row_scrolls_the_page(qapp, tmp_path: Path) -> None:
    view = make_row(tmp_path)
    qapp.processEvents()
    bar = view.horizontalScrollBar()
    assert bar.maximum() > 0
    ev = wheel(0, -120)
    view.wheelEvent(ev)
    assert not ev.isAccepted()  # passed on to the page
    assert bar.value() == 0

    ev = wheel(-120, 0)  # horizontal wheel / touchpad swipe
    view.wheelEvent(ev)
    assert ev.isAccepted() and bar.value() == 120

    ev = wheel(0, -120, shift=True)  # Shift+wheel
    view.wheelEvent(ev)
    assert ev.isAccepted() and bar.value() == 240
    view.close()


def test_row_arrows_scroll_by_a_page(qapp, wait_until, tmp_path: Path) -> None:
    view = make_row(tmp_path)
    qapp.processEvents()
    bar = view.horizontalScrollBar()
    view.scroll_page(1)
    stopped = view._scroll_anim.State.Stopped
    wait_until(lambda: bar.value() > 0 and view._scroll_anim.state() == stopped)
    first = bar.value()
    assert first >= view.gridSize().width()
    view.scroll_page(-1)
    wait_until(lambda: bar.value() == 0)
    view.close()


def test_playback_shows_player_page_and_follows_fullscreen(
    qapp, wait_until, tmp_path: Path, cfg_path: Path  # noqa: F811
) -> None:
    client = FakeClient()
    gate = threading.Event()
    play = FakePlay(block=gate)
    win = make_window(logged_cfg(), client, tmp_path, play)
    shell = win.shell
    assert shell is not None
    previous = shell.current
    ctrl: PlaybackController = shell.session.playback
    req = PlayRequest(item=client.movies[0])
    ctrl.play(req)
    wait_until(lambda: bool(play.calls))
    # the video is drawn in the player page's native window
    assert play.calls[0][2]["wid"] == shell.player_page.video_wid()
    assert req.wid is not None
    assert shell.in_player and not shell.top_bar.isVisible()

    play.calls[0][2]["on_fullscreen"](True)  # called from mpv's thread
    wait_until(win.isFullScreen)
    assert not shell.player_page.bar.isVisible()
    play.calls[0][2]["on_fullscreen"](False)
    wait_until(lambda: not win.isFullScreen())
    assert shell.player_page.bar.isVisible()

    play.calls[0][2]["on_fullscreen"](True)
    wait_until(win.isFullScreen)
    gate.set()  # playback ends while fullscreen: back to the previous page, windowed
    wait_until(lambda: not ctrl.is_playing)
    assert shell.current is previous and shell.stack.currentWidget() is previous
    assert shell.top_bar.isVisible() and not win.isFullScreen()
    win.close()


def test_back_during_playback_stops_mpv(qapp, wait_until, tmp_path: Path, cfg_path: Path) -> None:  # noqa: F811
    client = FakeClient()
    gate = threading.Event()
    play = FakePlay(block=gate)
    win = make_window(logged_cfg(), client, tmp_path, play)
    shell = win.shell
    assert shell is not None
    stops: list[bool] = []
    shell.session.playback.request_stop = lambda: (stops.append(True), gate.set())  # type: ignore[method-assign]
    shell.session.playback.play(PlayRequest(item=client.movies[0]))
    wait_until(lambda: bool(play.calls))
    shell.back()
    assert stops == [True]
    wait_until(lambda: not shell.in_player)
    win.close()


def test_mpv_key_names() -> None:
    from jellyplayer.ui.player_page import mpv_key_name

    none = Qt.KeyboardModifier.NoModifier
    shift = Qt.KeyboardModifier.ShiftModifier
    ctrl = Qt.KeyboardModifier.ControlModifier
    assert mpv_key_name(Qt.Key.Key_Space, " ", none) == "SPACE"
    assert mpv_key_name(Qt.Key.Key_F, "f", none) == "f"
    assert mpv_key_name(Qt.Key.Key_F, "F", shift) == "F"
    assert mpv_key_name(Qt.Key.Key_NumberSign, "#", shift) == "#"
    assert mpv_key_name(Qt.Key.Key_Right, "", shift) == "Shift+RIGHT"
    assert mpv_key_name(Qt.Key.Key_Left, "", ctrl) == "Ctrl+LEFT"
    assert mpv_key_name(Qt.Key.Key_S, "\x13", ctrl) == "Ctrl+s"
    assert mpv_key_name(Qt.Key.Key_Shift, "", shift) is None


def test_video_surface_forwards_input_to_mpv(qapp) -> None:
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent, QMouseEvent

    from jellyplayer.ui.player_page import VideoSurface

    surface = VideoSurface()
    surface.resize(400, 300)
    sent: list[tuple[str, ...]] = []
    surface.send = lambda *a: sent.append(a)
    ratio = surface.devicePixelRatioF()

    def mouse(kind: QEvent.Type, button: Qt.MouseButton) -> QMouseEvent:
        return QMouseEvent(
            kind, QPointF(100, 50), QPointF(100, 50), button, button, Qt.KeyboardModifier.NoModifier
        )

    surface.mouseMoveEvent(mouse(QEvent.Type.MouseMove, Qt.MouseButton.NoButton))
    surface.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton))
    surface.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, Qt.MouseButton.LeftButton))
    surface.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, Qt.MouseButton.RightButton))
    surface.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, Qt.MouseButton.RightButton))
    surface.wheelEvent(wheel(0, 120))
    surface.keyPressEvent(
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier, " ")
    )
    pos = (str(int(100 * ratio)), str(int(50 * ratio)))
    assert sent == [
        ("mouse", *pos),
        ("mouse", *pos),  # left click: the app's own (pause), not sent to mpv
        ("mouse", *pos),
        ("keydown", "MBTN_RIGHT"),
        ("keyup", "MBTN_RIGHT"),
        ("keypress", "WHEEL_UP"),
        ("keypress", "SPACE"),
    ]
    surface.stop_input()


def test_episode_end_offers_the_next_one(qapp, wait_until, tmp_path: Path, cfg_path: Path) -> None:  # noqa: F811
    client = FakeClient()
    play = FakePlay(reached_end=True)
    cfg = logged_cfg()
    cfg.prefs["lang"] = "vo"
    win = make_window(cfg, client, tmp_path, play)
    shell = win.shell
    assert shell is not None
    s1e5 = client.episodes_by_season[f"{client.series[0]['Id']}-season1"][4]
    assert shell.session.play(PlayRequest(item=s1e5, auto_tracks=True))
    page = shell.player_page
    wait_until(lambda: page.offering_next)
    up = page.surface.up_next
    assert up.name.text() == "S02E01 · Épisode 1 de la saison 2"
    assert up.countdown.text() == "Lecture dans 10 s"
    assert shell.in_player
    assert play.calls[0][2]["hwdec"] == "auto-safe"

    chosen = {"audio": {"Language": "eng"}, "subtitle": None}
    assert shell.session.playback._request is not None
    shell.session.playback._request.kept = chosen  # picked during S01E05
    up.play_button.click()  # « Lire maintenant »: resumes S02E01 where it stopped
    wait_until(lambda: len(play.calls) == 2)
    url = play.calls[1][0]
    assert "season2-ep1" in url
    assert play.calls[1][2]["start"] == pytest.approx(0.3 * 3600)
    assert shell.session.playback.kept == chosen

    # S02E02 is offered in turn; cancelling leaves the player
    wait_until(lambda: page.offering_next and "Épisode 2 de la saison 2" in up.name.text())
    up.cancel_button.click()
    assert not shell.in_player and shell.top_bar.isVisible()
    win.close()


def test_back_shows_the_page_of_the_last_episode_played(
    qapp, wait_until, tmp_path: Path, cfg_path: Path  # noqa: F811
) -> None:
    from jellyplayer.ui.details import DetailsPage

    client = FakeClient()
    win = make_window(logged_cfg(), client, tmp_path, FakePlay(reached_end=True))
    shell = win.shell
    assert shell is not None
    shell.open_item(client.episodes_by_season[f"{client.series[0]['Id']}-season1"][3])
    first = shell.current
    assert isinstance(first, DetailsPage)
    depth = len(shell.history)
    first.play_button.click()
    page = shell.player_page
    for code in ("S01E05", "S02E01"):  # two episodes in a row
        wait_until(lambda c=code: page.offering_next and c in page.surface.up_next.name.text())
        page.surface.up_next.play_button.click()
        assert shell.in_player
    wait_until(lambda: page.offering_next and "S02E02" in page.surface.up_next.name.text())
    page.surface.up_next.cancel_button.click()
    last = shell.current
    assert isinstance(last, DetailsPage) and shell.stack.currentWidget() is last
    assert "season2-ep1" in last.item["Id"]
    assert len(shell.history) == depth
    win.close()


def test_countdown_starts_the_next_episode(qapp, wait_until) -> None:
    from jellyplayer.ui.player_page import PlayerPage

    page = PlayerPage()
    started: list[object] = []
    page.play_next.connect(started.append)
    ep = {"Id": "e2", "Name": "Suite", "SeriesName": "Série", "ParentIndexNumber": 1,
          "IndexNumber": 2}
    page.offer_next(ep, seconds=1)
    assert page.surface.up_next.countdown.text() == "Lecture dans 1 s"
    wait_until(lambda: started == [ep], timeout=3)
    assert not page.offering_next


def test_settings_dialog_saves_prefs(qapp, cfg_path: Path) -> None:  # noqa: F811
    import json

    from jellyplayer.ui.settings import SettingsDialog

    cfg = logged_cfg()
    dialog = SettingsDialog(cfg)
    assert dialog.vo.isChecked() and dialog.autoplay.isChecked()
    assert dialog.subtitles.currentData() == "none"
    dialog.vf.setChecked(True)
    dialog.subtitles.setCurrentIndex(dialog.subtitles.findData("auto"))
    dialog.fullscreen.setChecked(True)
    dialog.autoplay.setChecked(False)
    dialog.hwdec.setCurrentIndex(dialog.hwdec.findData("no"))
    dialog.theme.setCurrentIndex(dialog.theme.findData("light"))
    dialog.accept()
    saved = json.loads(cfg_path.read_text())["prefs"]
    assert [r["id"] for r in saved.pop("home")][:2] == ["resume", "nextup"]
    assert saved == {
        "lang": "vf",
        "subtitles": "auto",
        "fullscreen": True,
        "hwdec": "no",
        "theme": "light",
        "autoplay_next": False,
        "beta": False,
        "seerr": "",
    }


def test_credits_offer_the_next_episode_over_the_video(
    qapp, wait_until, tmp_path: Path, cfg_path: Path  # noqa: F811
) -> None:
    client = FakeClient()
    gate = threading.Event()
    play = FakePlay(block=gate)
    win = make_window(logged_cfg(), client, tmp_path, play)
    shell = win.shell
    assert shell is not None
    stops: list[bool] = []
    ctrl = shell.session.playback
    ctrl.request_stop = lambda: (stops.append(True), gate.set())  # type: ignore[method-assign]
    s2e3 = client.episodes_by_season[f"{client.series[0]['Id']}-season2"][2]
    assert shell.session.play(PlayRequest(item=s2e3, auto_tracks=True))
    page = shell.player_page

    # the credits start while mpv still plays: floating card over the video
    wait_until(lambda: page.offering_during_credits)
    card = page.credits_card
    assert card is not None and card.isVisible() and ctrl.is_playing
    assert card.name.text() == "S02E04 · Épisode 4 de la saison 2"

    card.play_button.click()  # stop this one, mark it watched, start the next one
    assert stops == [True] and not card.isVisible()
    wait_until(lambda: len(play.calls) == 2)
    assert "season2-ep4" in play.calls[1][0]
    wait_until(lambda: ("set_played", (s2e3["Id"], True)) in client.calls)
    assert shell.in_player
    gate.set()
    win.close()


def test_details_follow_the_settings(qapp, wait_until, tmp_path: Path, cfg_path: Path) -> None:  # noqa: F811
    from jellyplayer.ui.details import DetailsPage

    client = FakeClient()
    win = make_window(logged_cfg(), client, tmp_path, FakePlay())
    shell = win.shell
    assert shell is not None
    shell.open_item(client.movies[0])
    page = shell.current
    assert isinstance(page, DetailsPage)
    wait_until(lambda: page.audio_combo.count() == 2)
    assert page.audio_combo.currentData() == 3  # VO

    shell.session.cfg.prefs["lang"] = "vf"  # what « Enregistrer » in Réglages does
    shell.session.prefs_changed.emit()
    assert page.audio_combo.currentData() == 2  # VF, without leaving the page
    win.close()


def test_credits_card_background_is_opaque(qapp) -> None:
    from PySide6.QtWidgets import QWidget

    from jellyplayer.ui.player_page import PlayerPage

    host = QWidget()
    page = PlayerPage(host)
    host.resize(1000, 600)
    host.show()
    page.offer_during_credits({"Name": "Suite", "ParentIndexNumber": 1, "IndexNumber": 2})
    card = page.credits_card
    assert card is not None
    img = card.grab().toImage()
    assert img.pixelColor(card.width() // 2, card.height() // 2).alpha() == 255
    page.hide_credits_offer()
    host.close()


def test_skip_intro_button(qapp, wait_until, tmp_path: Path, cfg_path: Path) -> None:  # noqa: F811
    client = FakeClient()
    ep = client.episodes_by_season[f"{client.series[0]['Id']}-season1"][0]
    ep["Chapters"] = []  # no credits: only the intro zone
    client.segments[ep["Id"]] = [
        {"Type": "Intro", "StartTicks": 60 * 10_000_000, "EndTicks": 150 * 10_000_000}
    ]
    gate = threading.Event()
    play = FakePlay(block=gate)
    win = make_window(logged_cfg(), client, tmp_path, play)
    shell = win.shell
    assert shell is not None
    sent: list[tuple[str, ...]] = []
    ctrl = shell.session.playback
    ctrl.send_command = lambda *a: sent.append(a)  # type: ignore[method-assign]
    assert shell.session.play(PlayRequest(item=ep, auto_tracks=True))
    page = shell.player_page

    wait_until(lambda: page.offering_skip)
    button = page.skip_button
    assert button is not None and button.isVisible()
    assert button.text().startswith("Passer le générique")
    button.click()
    assert sent == [("seek", "150.000", "absolute")]
    assert not page.offering_skip and not button.isVisible()
    gate.set()
    wait_until(lambda: not ctrl.is_playing)
    win.close()


def test_hovered_card_grows_then_shrinks_back(qapp, wait_until, tmp_path: Path) -> None:
    view = make_row(tmp_path)
    view._set_hover_row(2)
    wait_until(lambda: view.hover_amount(2) == 1.0)
    assert view.hover_amount(1) == 0.0
    view._set_hover_row(-1)
    wait_until(lambda: view.hover_amount(2) == 0.0 and not view._frame.isActive())


def test_arriving_image_fades_in(qapp, tmp_path: Path) -> None:
    images = ImageCache(lambda _ref: b"", tmp_path / "cache")
    model = ItemsModel(images, POSTER)
    model.set_items([{"Id": "a", "Name": "A", "Type": "Movie", "ImageTags": {"Primary": "t"}}])
    key = POSTER.ref(model.items[0]).key  # type: ignore[union-attr]
    images.loaded.emit(key)
    assert model.fading
    import time
    now = time.monotonic()
    assert 0.0 <= model.image_opacity(0, now) < 0.2
    assert model.image_opacity(0, now + 1.0) == 1.0
    assert not model.fading  # done: no more repaints needed
