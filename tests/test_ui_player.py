"""Home rows scrolling and the player page embedded in the main window."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent

from jellyplayer.ui.grid import POSTER, CardView, ItemsModel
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
    surface.wheelEvent(wheel(0, 120))
    surface.keyPressEvent(
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier, " ")
    )
    pos = (str(int(100 * ratio)), str(int(50 * ratio)))
    assert sent == [
        ("mouse", *pos),
        ("mouse", *pos),
        ("keydown", "MBTN_LEFT"),
        ("keyup", "MBTN_LEFT"),
        ("keypress", "WHEEL_UP"),
        ("keypress", "SPACE"),
    ]
    surface.stop_input()
