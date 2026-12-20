from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent

from jellyplayer.ui.playback import PlayRequest, TrackMenu
from jellyplayer.ui.player_controls import ControlsOverlay, SeekBar, volume_icon
from tests.fakes import FakeClient
from tests.test_playback import FakePlay
from tests.test_ui_flow import cfg_path, logged_cfg, make_window  # noqa: F401


def press(widget, x: float, kind=QMouseEvent.Type.MouseButtonPress) -> None:
    ev = QMouseEvent(kind, QPointF(x, 10), QPointF(x, 10), Qt.MouseButton.LeftButton,
                     Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    if kind == QMouseEvent.Type.MouseButtonPress:
        widget.mousePressEvent(ev)
    else:
        widget.mouseReleaseEvent(ev)


def test_seek_bar_click_seeks(qapp) -> None:
    bar = SeekBar()
    bar.resize(216, 24)  # track: 8 → 208 px
    bar.set_duration(1000)
    seeks: list[tuple[float, bool]] = []
    bar.seek_requested.connect(lambda s, final: seeks.append((s, final)))
    assert bar.seconds_at(108) == 500
    assert bar.seconds_at(-50) == 0 and bar.seconds_at(999) == 1000
    press(bar, 58)
    press(bar, 58, QMouseEvent.Type.MouseButtonRelease)
    assert seeks == [(250.0, True)] and bar.position == 250


def test_controls_follow_mpv(qapp) -> None:
    c = ControlsOverlay()
    for name, value in (("duration", 3186.0), ("time-pos", 1234.0), ("pause", True),
                        ("volume", 40.0), ("mute", False)):
        c.set_property(name, value)
    assert c.time.text() == "0:20:34 / 0:53:06" and c.remaining.text() == "-0:32:32"
    assert c.play_button.toolTip().startswith("Lecture")
    assert c.volume.value() == 40
    volumes: list[float] = []
    c.volume_changed.connect(volumes.append)
    c.set_property("volume", 50.0)  # from mpv: not echoed back
    c.volume.setValue(70)  # the user moves the slider
    assert volumes == [70.0]
    assert volume_icon(0, False) == volume_icon(80, True)  # muted icon


def test_tracks_menu_selects_streams(qapp) -> None:
    c = ControlsOverlay()
    c.set_tracks(TrackMenu([("Français", 1), ("Anglais", 2)],
                           [("Aucun", None), ("Français (forcés)", 4)], 1, None))
    audio: list[int] = []
    subs: list[object] = []
    c.audio_selected.connect(audio.append)
    c.subtitle_selected.connect(subs.append)
    actions = {a.text(): a for a in c.build_tracks_menu().actions() if a.text()}
    assert actions["Français"].isChecked() and actions["Aucun"].isChecked()
    assert not actions["Audio"].isEnabled()  # section title
    actions["Anglais"].trigger()
    actions["Français (forcés)"].trigger()
    assert audio == [2] and subs == [4]


def test_player_controls_drive_mpv(qapp, wait_until, tmp_path: Path, cfg_path: Path) -> None:  # noqa: F811
    client = FakeClient()
    gate = threading.Event()
    play = FakePlay(block=gate)
    win = make_window(logged_cfg(), client, tmp_path, play)
    shell = win.shell
    assert shell is not None
    sent: list[tuple[str, ...]] = []
    ctrl = shell.session.playback
    ctrl.send_command = lambda *a: sent.append(a)  # type: ignore[method-assign]
    ep = client.episodes_by_season[f"{client.series[0]['Id']}-season1"][1]
    ep["Chapters"] = []  # no credits card in the way
    assert shell.session.play(PlayRequest(item=ep, auto_tracks=True))
    page = shell.player_page
    controls = page.controls
    assert play.calls[0][2]["osc"] is False  # mpv's own controller is off

    wait_until(lambda: page.controls_visible and controls.isVisible())
    assert controls.seek_bar.duration == 3000.0
    wait_until(lambda: controls.next_button.isVisible())  # S01E03 comes next
    assert "S01E03" in controls.next_button.toolTip()

    controls.play_button.click()
    controls.fwd10.click()
    controls.full_button.click()
    assert sent == [("cycle", "pause"), ("seek", "+10.000", "relative+exact"),
                    ("cycle", "fullscreen")]

    wait_until(lambda: controls._menu is not None)
    sent.clear()
    english = next(a for a in controls.build_tracks_menu().actions() if "Anglais" in a.text())
    english.trigger()
    assert sent and sent[0][:2] == ("set", "aid")

    # auto-hide while playing
    page._hide_timer.setInterval(50)
    page.wake()
    wait_until(lambda: not page.controls_visible and not controls.isVisible())

    # « Épisode suivant » in the controls: next one, without marking this one watched
    stops: list[bool] = []
    ctrl.request_stop = lambda: (stops.append(True), gate.set())  # type: ignore[method-assign]
    controls.next_button.click()
    assert stops == [True]
    wait_until(lambda: len(play.calls) == 2)
    assert "season1-ep3" in play.calls[1][0]
    assert not any(c[0] == "set_played" for c in client.calls)
    win.close()


def test_audio_switch_shows_indicator_until_playback_moves(qapp) -> None:
    c = ControlsOverlay()
    c.set_property("time-pos", 100.0)
    c.audio_selected.emit(2)
    assert not c.switching.isHidden()
    c.set_property("time-pos", 100.2)  # mpv still fetching the new track
    assert not c.switching.isHidden()
    c.set_property("time-pos", 100.5)
    assert c.switching.isHidden()
    c.set_property("pause", True)
    c.audio_selected.emit(1)  # paused: nothing to wait for
    assert c.switching.isHidden()


def test_click_on_video_toggles_pause_at_once(qapp) -> None:
    from jellyplayer.ui.player_page import VideoSurface

    v = VideoSurface()
    clicks: list[bool] = []
    sent: list[tuple[str, ...]] = []
    v.on_click = lambda: clicks.append(True)
    v.send = lambda *a: sent.append(a)
    press(v, 50)
    press(v, 50, QMouseEvent.Type.MouseButtonRelease)
    assert clicks == [True]  # no wait for a possible double-click
    dbl = QMouseEvent(QMouseEvent.Type.MouseButtonDblClick, QPointF(50, 10), QPointF(50, 10),
                      Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                      Qt.KeyboardModifier.NoModifier)
    v.mouseDoubleClickEvent(dbl)
    press(v, 50, QMouseEvent.Type.MouseButtonRelease)
    assert clicks == [True, True]  # pause toggled back; the second release does nothing
    assert ("cycle", "fullscreen") in sent  # fullscreen


def test_double_click_seen_as_two_plain_presses(qapp) -> None:
    # The controls' windows show up after the first click: Qt then sends the second
    # press as a plain press, not as a double-click.
    from jellyplayer.ui.player_page import VideoSurface

    v = VideoSurface()
    clicks: list[bool] = []
    sent: list[tuple[str, ...]] = []
    v.on_click = lambda: clicks.append(True)
    v.send = lambda *a: sent.append(a)
    for _ in range(2):
        press(v, 50)
        press(v, 50, QMouseEvent.Type.MouseButtonRelease)
    assert clicks == [True, True]  # paused, then playing again
    assert sent.count(("cycle", "fullscreen")) == 1  # fullscreen
    # mpv never gets the left button: it would detect the double-click too, and its
    # fullscreen toggle would cancel ours
    assert not any("MBTN_LEFT" in a for a in sent)
    v._last_press = None
    press(v, 50)
    press(v, 50, QMouseEvent.Type.MouseButtonRelease)
    assert clicks == [True, True, True]  # a later click is a plain click again


def test_other_languages_submenu(qapp) -> None:
    c = ControlsOverlay()
    c.set_tracks(TrackMenu([("Anglais", 1)],
                           [("Aucun", None), ("Français", 2), ("Danois", 3), ("Grec", 4)],
                           1, 4, frozenset({3, 4})))
    menu = c.build_tracks_menu()
    top = [a.text() for a in menu.actions() if a.text()]
    assert "Français" in top and "Danois" not in top
    sub = next(a.menu() for a in menu.actions() if a.menu() is not None)
    assert sub.title() == "Autres langues… (Grec)"
    subs: list[object] = []
    c.subtitle_selected.connect(subs.append)
    next(a for a in sub.actions() if a.text() == "Danois").trigger()
    assert subs == [3]
