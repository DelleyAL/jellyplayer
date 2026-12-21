"""player.play(): the loop between mpv's events and the reporting, with a fake mpv."""

from __future__ import annotations

import time
from typing import Any

import pytest

from jellyplayer import player
from jellyplayer.player import Event, PlaybackState, PlayerHandle
from jellyplayer.segments import Zone, ZoneKind
from tests.fakes_mpv import FakeMPV, MpvEventEndFile, fake_mpv_module

HEADER = 'Authorization: MediaBrowser Token="tok"'


def use_fake(monkeypatch: pytest.MonkeyPatch, script: Any = None) -> Any:
    module = fake_mpv_module(script)
    monkeypatch.setattr(player, "_mpv", module)  # load_mpv() returns it as is
    return module


def start_playing(m: FakeMPV, duration: float = 100.0) -> None:
    m.set("duration", duration)
    m.set("pause", False)  # before the start: not a pause event
    m.track_list = [{"type": "audio", "id": 1, "ff-index": 1, "selected": True}]
    m.emit("file-loaded")
    m.emit("playback-restart")  # the initial start, not a seek


def test_events_reach_on_event_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    def script(m: FakeMPV) -> None:
        start_playing(m)
        m.set("time-pos", 5.0)
        m.set("pause", True)
        m.emit("playback-restart")  # a seek
        m.set("aid", 2)
        time.sleep(0.05)  # a few progress ticks
        m.end(MpvEventEndFile.EOF)

    use_fake(monkeypatch, script)
    events: list[Event] = []
    snapshots: list[PlaybackState] = []
    loaded_with: list[Any] = []

    def on_event(ev: Event, st: PlaybackState) -> None:
        events.append(ev)
        snapshots.append(st)

    state = player.play("http://x/stream", [HEADER], on_event=on_event,
                        on_loaded=loaded_with.append, tick_interval=0.01)
    assert [e for e in events if e is not Event.TICK] == [
        Event.LOADED, Event.PAUSE, Event.SEEK, Event.TRACK]
    assert Event.TICK in events
    assert isinstance(loaded_with[0], FakeMPV)
    assert snapshots[0].tracks[0]["id"] == 1  # track-list snapshot at each event
    assert state.reached_end and state.position == 100.0  # the end counts as watched
    assert state.paused and state.error is None
    assert loaded_with[0].terminated


def test_options_for_embedded_playback(monkeypatch: pytest.MonkeyPatch) -> None:
    module = use_fake(monkeypatch, lambda m: m.end())
    player.play("http://x/stream", [HEADER], title="Dune", start=12.0, wid=42, osc=False,
                volume=55.0, hwdec="nvdec")
    opts = module.created[0].options
    assert opts["wid"] == "42" and opts["force_window"] is False
    assert opts["osc"] is False and opts["osd_level"] == 0
    assert opts["volume"] == "55" and opts["start"] == "12.000" and opts["hwdec"] == "nvdec"
    assert opts["http_header_fields"] == HEADER
    assert opts["force_media_title"] == "Dune" and opts["title"] == "Dune — JellyPlayer"
    assert opts["vo"] == "gpu-next" and opts["cache"] == "yes" and opts["keep_open"] == "no"


def test_ytdl_only_for_trailers(monkeypatch: pytest.MonkeyPatch) -> None:
    module = use_fake(monkeypatch, lambda m: m.end())
    player.play("http://x/stream", [HEADER], wid=42)
    opts = module.created[0].options
    assert opts["ytdl"] is False and opts["script_opts"] == "osc-idlescreen=no"
    player.play("https://youtu.be/x", [], wid=42, ytdl_path=r"C:\app\vendor\yt-dlp.exe")
    opts = module.created[1].options
    assert opts["ytdl"] is True and "http_header_fields" not in opts  # no token to YouTube
    assert opts["script_opts"] == (
        r"osc-idlescreen=no,ytdl_hook-ytdl_path=C:\app\vendor\yt-dlp.exe")


def test_header_with_comma_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    module = use_fake(monkeypatch)
    with pytest.raises(ValueError):
        player.play("http://x/stream", ['Authorization: MediaBrowser Client="a", Token="b"'])
    assert module.created == []  # refused before mpv starts


def test_error_at_end_of_file(monkeypatch: pytest.MonkeyPatch) -> None:
    use_fake(monkeypatch, lambda m: m.end(MpvEventEndFile.ERROR, error=-13))
    state = player.play("http://x/stream", [HEADER])
    assert state.error == "erreur mpv -13" and not state.reached_end


def test_zones_entered_and_left(monkeypatch: pytest.MonkeyPatch) -> None:
    intro = Zone(ZoneKind.INTRO, 10.0, 20.0)

    def script(m: FakeMPV) -> None:
        m.set("time-pos", 12.0)  # before the start: ignored
        start_playing(m)
        for pos in (5.0, 12.0, 15.0, 25.0):
            m.set("time-pos", pos)
        m.end()

    use_fake(monkeypatch, script)
    seen: list[Zone | None] = []
    player.play("http://x/stream", [HEADER], zones=[intro], on_zone=seen.append)
    assert seen == [intro, None]


def test_live_properties_and_fullscreen_forwarded(monkeypatch: pytest.MonkeyPatch) -> None:
    def script(m: FakeMPV) -> None:
        start_playing(m)
        m.set("volume", 70.0)
        m.set("fullscreen", True)
        m.end()

    use_fake(monkeypatch, script)
    props: list[tuple[str, Any]] = []
    fullscreen: list[bool] = []
    player.play("http://x/stream", [HEADER], on_property=lambda n, v: props.append((n, v)),
                on_fullscreen=fullscreen.append)
    assert ("volume", 70.0) in props and ("duration", 100.0) in props
    assert fullscreen == [True]


def test_handle_stop_before_mpv_starts_quits_it(monkeypatch: pytest.MonkeyPatch) -> None:
    module = use_fake(monkeypatch)  # no script: only the quit ends playback
    handle = PlayerHandle()
    handle.command("cycle", "pause")  # nothing running: ignored
    handle.stop()
    player.play("http://x/stream", [HEADER], handle=handle)
    m = module.created[0]
    assert m.commands == [("quit",)] and m.terminated
    handle.command("cycle", "pause")  # detached again: ignored
    assert m.commands == [("quit",)]


def test_handle_commands_while_playing(monkeypatch: pytest.MonkeyPatch) -> None:
    handle = PlayerHandle()

    def script(m: FakeMPV) -> None:
        start_playing(m)
        handle.command("cycle", "pause")
        handle.stop()

    module = use_fake(monkeypatch, script)
    player.play("http://x/stream", [HEADER], handle=handle)
    assert module.created[0].commands == [("cycle", "pause"), ("quit",)]


class TrackPlayer:
    def __init__(self, tracks: list[dict[str, Any]]) -> None:
        self.track_list = tracks
        self.commands: list[tuple[Any, ...]] = []
        self.aid: Any = None
        self.sid: Any = None

    def command(self, *args: Any) -> None:
        self.commands.append(args)
        if args[0] == "sub-add":
            self.track_list.append({"type": "sub", "id": 9, "external": True,
                                    "external-filename": args[1]})


STREAMS = [
    {"Index": 0, "Type": "Subtitle", "IsExternal": True},
    {"Index": 1, "Type": "Video"},
    {"Index": 2, "Type": "Audio"},
    {"Index": 3, "Type": "Audio"},
    {"Index": 4, "Type": "Subtitle"},
]
TRACKS = [
    {"type": "video", "id": 1, "ff-index": 0},
    {"type": "audio", "id": 1, "ff-index": 1},
    {"type": "audio", "id": 2, "ff-index": 2},
    {"type": "sub", "id": 1, "ff-index": 3},
]


def test_apply_tracks_loads_external_and_selects() -> None:
    p = TrackPlayer(list(TRACKS))
    url = "http://x/Subtitles/0/Stream.srt"
    player.apply_tracks(p, STREAMS, external_subs=[player.ExternalSub(url, "FR", "fre")],
                        external={url: 0}, audio_index=3, subtitle_index=0)
    assert p.commands == [("sub-add", url, "auto", "FR", "fre")]
    assert p.aid == 2 and p.sid == 9


def test_apply_tracks_embedded_subtitle_none_and_unknown() -> None:
    p = TrackPlayer(list(TRACKS))
    player.apply_tracks(p, STREAMS, audio_index=None, subtitle_index=4)
    assert p.aid is None and p.sid == 1  # audio: mpv's choice kept
    player.apply_tracks(p, STREAMS, audio_index=99, subtitle_index=None)
    assert p.aid is None and p.sid == "no"  # unknown audio left alone; subtitles off


class FakeRenderHost:
    """Records the order of attach / detach against mpv's life (see ui/mpv_gl.py)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, bool]] = []
        self.player: Any = None

    def attach(self, mpv_player: Any) -> None:
        self.player = mpv_player
        self.calls.append(("attach", mpv_player.url is None))  # before the file is loaded

    def detach(self) -> None:
        self.calls.append(("detach", not self.player.terminated))  # before the core goes


def test_render_api_instead_of_wid(monkeypatch: pytest.MonkeyPatch) -> None:
    module = use_fake(monkeypatch, lambda m: m.end())
    host = FakeRenderHost()
    player.play("http://x/stream", [HEADER], render_host=host, osc=False)
    opts = module.created[0].options
    assert opts["vo"] == "libmpv" and "wid" not in opts and opts["force_window"] is False
    assert host.calls == [("attach", True), ("detach", True)]


def test_render_host_freed_when_playback_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    use_fake(monkeypatch, lambda m: m.end(MpvEventEndFile.ERROR, error=-2))
    host = FakeRenderHost()
    state = player.play("http://x/stream", [HEADER], render_host=host)
    assert state.error and [c[0] for c in host.calls] == ["attach", "detach"]


def test_light_video_output_on_arm_boards(monkeypatch: pytest.MonkeyPatch) -> None:
    module = use_fake(monkeypatch, lambda m: m.end())
    monkeypatch.setattr(player, "is_arm_linux", lambda: True)
    player.play("http://x/stream", [HEADER])
    opts = module.created[0].options
    assert opts["vo"] == "gpu" and opts["hwdec"] == "auto"  # Raspberry Pi / CM4
