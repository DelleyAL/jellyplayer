"""Player commands, keys and controls; server and settings errors."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import respx
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent

from jellyplayer import api, config
from jellyplayer.ui.playback import PlaybackController
from jellyplayer.ui.player_controls import ICONS, ControlsOverlay, SeekBar, volume_icon
from jellyplayer.ui.player_page import VideoSurface, mpv_key_name
from tests.fakes import FakeClient

BASE = "http://jellyfin.test"
NONE = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier
ALT = Qt.KeyboardModifier.AltModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


# -- commands sent to mpv ----------------------------------------------------


@pytest.fixture
def sent(qapp: Any) -> tuple[PlaybackController, list[tuple[str, ...]]]:
    ctrl = PlaybackController(FakeClient())  # type: ignore[arg-type]
    out: list[tuple[str, ...]] = []
    ctrl._handle = SimpleNamespace(command=lambda *a: out.append(a))  # type: ignore[assignment]
    return ctrl, out


@pytest.mark.parametrize(("method", "args", "command"), [
    ("toggle_pause", (), ("cycle", "pause")),
    ("pause", (), ("set", "pause", "yes")),
    ("toggle_mute", (), ("cycle", "mute")),
    ("toggle_fullscreen", (), ("cycle", "fullscreen")),
    ("seek_relative", (-10,), ("seek", "-10.000", "relative+exact")),
    ("seek_to", (90.5,), ("seek", "90.500", "absolute+exact")),
    ("seek_to", (-3,), ("seek", "0.000", "absolute+exact")),  # never before the start
    ("set_volume", (55.0,), ("set", "volume", "55")),
    ("set_speed", (1.25,), ("set", "speed", "1.25")),
    ("set_speed", (2.0,), ("set", "speed", "2")),
    ("show_text", ("Bonsoir", 2.5), ("show-text", "Bonsoir", "2500")),
    ("select_subtitle", (None,), ("set", "sid", "no")),
])
def test_player_commands(sent: Any, method: str, args: tuple[Any, ...], command: Any) -> None:
    ctrl, out = sent
    getattr(ctrl, method)(*args)
    assert out == [command]


def test_drag_seeks_on_keyframes(sent: Any) -> None:
    ctrl, out = sent
    ctrl.seek_to(5, exact=False)
    assert out == [("seek", "5.000", "absolute+keyframes")]


def test_tracks_are_not_changed_before_they_are_known(sent: Any) -> None:
    ctrl, out = sent
    ctrl.select_audio(2)
    ctrl.select_subtitle(4)
    assert out == []
    ctrl._switch = SimpleNamespace(mpv_id=lambda index: {2: 1, 4: 3}.get(index))
    ctrl.select_audio(2)
    ctrl.select_subtitle(4)
    ctrl.select_audio(99)  # unknown track: nothing
    assert out == [("set", "aid", "1"), ("set", "sid", "3")]


def test_commands_without_a_playback_do_nothing(qapp: Any) -> None:
    ctrl = PlaybackController(FakeClient())  # type: ignore[arg-type]
    ctrl.toggle_pause()
    ctrl.request_stop()
    assert not ctrl.is_playing


# -- keys ----------------------------------------------------


@pytest.mark.parametrize(("key", "text", "modifiers", "name"), [
    (Qt.Key.Key_Escape, "\x1b", NONE, "ESC"),
    (Qt.Key.Key_Return, "\r", NONE, "ENTER"),
    (Qt.Key.Key_F11, "", NONE, "F11"),
    (Qt.Key.Key_MediaTogglePlayPause, "", NONE, "PLAYPAUSE"),
    (Qt.Key.Key_VolumeMute, "", NONE, "MUTE"),
    (Qt.Key.Key_PageDown, "", NONE, "PGDWN"),
    (Qt.Key.Key_Up, "", ALT, "Alt+UP"),
    (Qt.Key.Key_Left, "", CTRL | SHIFT, "Ctrl+Shift+LEFT"),
    (Qt.Key.Key_S, "", CTRL | SHIFT, "Ctrl+s"),
    (Qt.Key.Key_Eacute, "é", NONE, "é"),
    (Qt.Key.Key_AltGr, "", NONE, None),
    (Qt.Key.Key_Print, "", NONE, None),
    (0x0FFFFFF0, "", NONE, None),
])
def test_more_key_names(key: Any, text: str, modifiers: Any, name: str | None) -> None:
    assert mpv_key_name(key, text, modifiers) == name


def test_tab_goes_to_mpv_and_the_app_reads_keys_first(qapp: Any) -> None:
    surface = VideoSurface()
    out: list[tuple[str, ...]] = []
    surface.send = lambda *a: out.append(a)

    def key(code: Qt.Key, text: str = "") -> QKeyEvent:
        return QKeyEvent(QEvent.Type.KeyPress, code, NONE, text)

    assert surface.event(key(Qt.Key.Key_Tab, "\t"))
    surface.key_hook = lambda e: e.key() == Qt.Key.Key_Escape
    surface.keyPressEvent(key(Qt.Key.Key_Escape))  # used by the app (closes a card)
    surface.keyPressEvent(key(Qt.Key.Key_M, "m"))
    assert out == [("keypress", "TAB"), ("keypress", "m")]
    surface.stop_input()


# -- controls ----------------------------------------------------


@pytest.mark.parametrize(("volume", "muted", "icon"), [
    (0, False, "mute"), (50, True, "mute"), (1, False, "vol1"), (33.9, False, "vol1"),
    (34, False, "vol2"), (66, False, "vol2"), (67, False, "vol3"), (130, False, "vol3"),
])
def test_volume_icons(volume: float, muted: bool, icon: str) -> None:
    assert volume_icon(volume, muted) == ICONS[icon]


def mouse(kind: QEvent.Type, x: float, button: Qt.MouseButton = Qt.MouseButton.LeftButton) -> Any:
    return QMouseEvent(kind, QPointF(x, 10), QPointF(x, 10), button, button, NONE)


def test_position_waits_while_the_bar_is_dragged(qapp: Any) -> None:
    bar = SeekBar()
    bar.resize(216, 24)
    bar.set_duration(1000)
    bar.set_position(100)
    bar.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, 58))
    bar.set_position(101)  # mpv goes on playing meanwhile
    assert bar.shown_position == 250 and bar.position == 100
    bar.mouseMoveEvent(mouse(QEvent.Type.MouseMove, 108))
    assert bar.shown_position == 500
    bar.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, 158))
    bar.set_position(None)  # unknown for a moment: the bar does not jump
    assert bar.shown_position == 750


def test_bar_ignores_clicks_without_a_duration_or_with_the_right_button(qapp: Any) -> None:
    bar = SeekBar()
    bar.resize(216, 24)
    seeks: list[float] = []
    bar.seek_requested.connect(lambda s, _f: seeks.append(s))
    for duration, button in ((None, Qt.MouseButton.LeftButton), (100, Qt.MouseButton.RightButton)):
        bar.set_duration(duration)
        bar.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, 58, button))
        bar.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, 58, button))
    assert seeks == [] and bar.seconds_at(58) == 25


@pytest.mark.parametrize("position", [0, 500, 1000, 5000])
def test_bar_can_always_be_painted(qapp: Any, position: int) -> None:
    bar = SeekBar()
    bar.resize(216, 24)
    assert not bar.grab().isNull()  # no duration yet
    bar.set_duration(1000)
    bar.set_position(position)
    bar.set_buffered(60)
    bar._hover = True
    assert not bar.grab().isNull()


@pytest.mark.parametrize("x", [-20, 0, 300, 5000])
def test_time_bubble_stays_inside_the_controls(qapp: Any, x: int) -> None:
    controls = ControlsOverlay()
    controls.resize(700, 120)
    controls._show_bubble(x, 30)
    assert controls.bubble.isHidden()  # nothing to show before the duration is known
    controls.set_property("duration", 3600.0)
    controls._show_bubble(x, 3599)
    assert controls.bubble.text() == "0:59:59"
    assert controls.bubble.x() >= 4 and controls.bubble.geometry().right() < 700


@pytest.mark.parametrize(("episode", "tip"), [
    ({"Name": "Fin", "ParentIndexNumber": 1, "IndexNumber": 9}, "Épisode suivant : S01E09 · Fin"),
    ({"Name": "Bonus"}, "Épisode suivant : Bonus"),
    ({"Name": None}, "Épisode suivant : "),
])
def test_next_episode_button(qapp: Any, episode: dict[str, Any], tip: str) -> None:
    controls = ControlsOverlay()
    controls.set_next(episode)
    assert not controls.next_button.isHidden() and controls.next_button.toolTip() == tip
    controls.set_next(None)
    assert controls.next_button.isHidden()


def test_no_track_menu_before_the_tracks_are_known(qapp: Any) -> None:
    controls = ControlsOverlay()
    controls.clear_tracks()
    assert not controls.tracks_button.isEnabled() and controls.build_tracks_menu().isEmpty()


# -- server errors ----------------------------------------------------


@pytest.fixture
def client() -> api.JellyfinClient:
    return api.JellyfinClient(BASE, device_id="d", token="s3cret", user_id="u", device_name="PC")


@respx.mock
@pytest.mark.parametrize(("status", "error"), [
    (401, api.AuthError), (403, api.AuthError), (404, api.NotFoundError),
    (400, api.JellyfinError), (500, api.JellyfinError), (503, api.JellyfinError),
])
def test_server_errors(client: api.JellyfinClient, status: int, error: type[Exception]) -> None:
    respx.get(f"{BASE}/Items/i").mock(return_value=httpx.Response(status, text="s3cret"))
    with pytest.raises(api.JellyfinError) as caught:
        client.item("i")
    assert type(caught.value) is error and "s3cret" not in str(caught.value)


@pytest.mark.parametrize("call", [
    lambda c: c.user_views(), lambda c: c.items(), lambda c: c.item("i"),
    lambda c: c.resume_items(), lambda c: c.next_up(), lambda c: c.seasons("s"),
    lambda c: c.episodes("s"), lambda c: c.set_played("i", True),
    lambda c: c.set_favorite("i", True), lambda c: c.clear_resume("i"),
])
def test_nothing_is_sent_when_signed_out(call: Any) -> None:
    signed_out = api.JellyfinClient(BASE, device_id="d", device_name="PC")
    with respx.mock(assert_all_called=False) as server:
        route = server.route().mock(return_value=httpx.Response(200, json={}))
        with pytest.raises(api.AuthError):
            call(signed_out)
        assert not route.called


@respx.mock
@pytest.mark.parametrize("answer", [{}, {"AccessToken": "x"}, {"User": {"Id": "u"}},
                                    {"AccessToken": "x", "User": None}])
def test_incomplete_login_answer(answer: dict[str, Any]) -> None:
    respx.post(f"{BASE}/Users/AuthenticateByName").mock(
        return_value=httpx.Response(200, json=answer)
    )
    c = api.JellyfinClient(BASE, device_id="d", device_name="PC")
    with pytest.raises(api.JellyfinError):
        c.authenticate("a", "b")
    assert c.token is None and c.user_id is None


def test_choice_of_the_media_source() -> None:
    info = api.PlaybackInfo("ps", [{"Id": "a"}, {"Id": "b"}])
    assert info.source()["Id"] == "a" and info.source("b")["Id"] == "b"
    with pytest.raises(api.NotFoundError):
        info.source("c")
    with pytest.raises(api.JellyfinError):
        api.PlaybackInfo("ps").source()


# -- settings file ----------------------------------------------------


@pytest.mark.parametrize("content", ["", "{", "[]", "null", "\x00\x00\x00", '{"prefs": 3}'])
def test_damaged_settings_do_not_stop_the_app(tmp_path: Path, content: str) -> None:
    path = tmp_path / "config.json"
    path.write_text(content, encoding="utf-8")
    cfg = config.load(path)
    assert not cfg.is_logged_in and cfg.device_id and cfg.prefs == config.DEFAULT_PREFS
    assert config.load(path).device_id == cfg.device_id  # written again, readable


def test_damaged_settings_are_kept_aside(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text('{"server_url": "http://x", ', encoding="utf-8")
    config.load(path)
    assert (tmp_path / "config.damaged.json").read_text(encoding="utf-8").startswith('{"server')


def test_new_settings_are_added_to_an_old_file(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"server_url": "http://x", "prefs": {"lang": "vf"}}), "utf-8")
    cfg = config.load(path)
    assert cfg.prefs == {**config.DEFAULT_PREFS, "lang": "vf"} and cfg.server_url == "http://x"


def test_failed_save_keeps_the_previous_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "config.json"
    cfg = config.load(path)
    before = path.read_text(encoding="utf-8")
    cfg.prefs["lang"] = {1, 2}  # cannot be written as JSON
    with pytest.raises(TypeError):
        cfg.save(path)
    assert path.read_text(encoding="utf-8") == before
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]  # no temporary file left
