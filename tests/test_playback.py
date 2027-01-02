"""Track selection in mpv and playback started from the UI (mpv replaced by fakes)."""

from __future__ import annotations

import threading
from typing import Any

import pytest

from jellyplayer.api import JellyfinError
from jellyplayer.player import (
    Event,
    ExternalSub,
    PlaybackState,
    PlayerHandle,
    apply_tracks,
)
from jellyplayer.segments import Zone, ZoneKind
from jellyplayer.ui import playback as playback_mod
from jellyplayer.ui.playback import (
    PlaybackController,
    PlayRequest,
    TrailerError,
    run_playback,
    trailer_request,
)
from tests.fakes import FakeClient

T = 10_000_000

STREAMS = [
    {"Index": 0, "Type": "Subtitle", "Language": "fre", "IsExternal": True},
    {"Index": 1, "Type": "Video"},
    {"Index": 2, "Type": "Audio", "Language": "fre"},
    {"Index": 3, "Type": "Audio", "Language": "eng"},
    {"Index": 4, "Type": "Subtitle", "Language": "fre", "IsForced": True},
    {"Index": 5, "Type": "Subtitle", "Language": "fre"},
]
SRT = "http://jellyfin.test/Videos/it/src/Subtitles/0/Stream.srt"


class FakeMpv:
    """Just enough of python-mpv's MPV for apply_tracks / PlayerHandle."""

    def __init__(self) -> None:
        self.track_list: list[dict[str, Any]] = [
            {"type": "video", "id": 1, "ff-index": 0},
            {"type": "audio", "id": 1, "ff-index": 1, "selected": True},
            {"type": "audio", "id": 2, "ff-index": 2},
            {"type": "sub", "id": 1, "ff-index": 3, "selected": True},
            {"type": "sub", "id": 2, "ff-index": 4},
        ]
        self.commands: list[tuple[Any, ...]] = []
        self.aid: Any = None  # None = never set by apply_tracks
        self.sid: Any = None

    def command(self, *args: Any) -> None:
        self.commands.append(args)
        if args[0] == "sub-add":
            self.track_list.append(
                {"type": "sub", "id": 3, "external": True, "external-filename": args[1]}
            )


def test_apply_tracks_adds_external_subs_and_selects() -> None:
    mpv = FakeMpv()
    apply_tracks(
        mpv,
        STREAMS,
        external_subs=[ExternalSub(SRT, "Français", "fre")],
        external={SRT: 0},
        audio_index=3,  # English = 2nd audio track in mpv
        subtitle_index=0,  # the external .srt
    )
    assert mpv.commands == [("sub-add", SRT, "auto", "Français", "fre")]
    assert mpv.aid == 2
    assert mpv.sid == 3


def test_apply_tracks_embedded_subtitle_and_none() -> None:
    mpv = FakeMpv()
    apply_tracks(mpv, STREAMS, subtitle_index=5)
    assert mpv.sid == 2 and mpv.aid is None  # audio untouched when not chosen
    apply_tracks(mpv, STREAMS, subtitle_index=None)
    assert mpv.sid == "no"


def test_player_handle_stop_before_and_after_attach() -> None:
    early = PlayerHandle()
    early.stop()
    mpv = FakeMpv()
    early._attach(mpv)
    assert mpv.commands == [("quit",)]
    handle = PlayerHandle()
    mpv2 = FakeMpv()
    handle._attach(mpv2)
    handle.stop()
    assert mpv2.commands == [("quit",)]
    handle._detach()
    handle.stop()  # nothing attached: no error
    assert mpv2.commands == [("quit",)]


class FakePlay:
    """Replaces player.play: simulates load + a few events, records arguments."""

    def __init__(
        self,
        position: float = 1200.0,
        block: threading.Event | None = None,
        reached_end: bool = False,
    ) -> None:
        self.calls: list[tuple[str, list[str], dict[str, Any]]] = []
        self.mpv = FakeMpv()
        self.position = position
        self.block = block
        self.reached_end = reached_end

    def __call__(self, url: str, headers: list[str], **kw: Any) -> PlaybackState:
        self.calls.append((url, headers, kw))
        kw["on_loaded"](self.mpv)
        state = PlaybackState(position=kw.get("start") or 0.0, tracks=self.mpv.track_list)
        kw["on_event"](Event.LOADED, state)
        if kw.get("on_property") is not None:  # the app's own controls (embedded)
            for name, value in (("duration", 3000.0), ("time-pos", state.position),
                                ("pause", False), ("volume", 80.0)):
                kw["on_property"](name, value)
        if kw.get("on_zone") is not None:  # each zone in turn (mpv's thread in reality)
            for zone in kw["zones"]:
                kw["on_zone"](zone)
        if self.block is not None:
            self.block.wait(5)
        state.position = self.position
        state.reached_end = self.reached_end
        kw["on_event"](Event.TICK, state)
        return state


def test_run_playback_uses_static_stream_header_and_auto_tracks() -> None:
    client = FakeClient()
    play = FakePlay()
    movie = client.movies[0]
    req = PlayRequest(item=movie, start=60.0, auto_tracks=True)
    state = run_playback(client, req, play=play)  # type: ignore[arg-type]
    url, headers, kw = play.calls[0]
    assert "static=true" in url and f"/Videos/{movie['Id']}/stream" in url
    assert headers == ['Authorization: MediaBrowser Token="tok"']
    assert kw["start"] == 60.0 and kw["title"] == movie["Name"]
    # defaults: VO (English = 2nd mpv audio), only the parts in another language
    assert play.mpv.aid == 2 and play.mpv.sid == 1
    # the external .srt is loaded with sub-add
    assert play.mpv.commands[0][0] == "sub-add"
    names = [c[0] for c in client.calls if c[0].startswith("report_")]
    assert names == ["report_start", "report_progress", "report_stopped"]
    stopped = [c for c in client.calls if c[0] == "report_stopped"][0]
    assert stopped[1][1]["position_ticks"] == 1200 * 10_000_000
    assert state.position == 1200.0


def test_run_playback_vf_with_automatic_subtitles() -> None:
    client = FakeClient()
    play = FakePlay()
    req = PlayRequest(item=client.movies[0], auto_tracks=True, lang="vf", subtitles="auto")
    run_playback(client, req, play=play)  # type: ignore[arg-type]
    # French audio #2 (1st mpv audio) + French forced #4 (1st embedded subtitle in mpv,
    # behind the external one in Jellyfin)
    assert play.mpv.aid == 1 and play.mpv.sid == 1


def episodes_of(client: FakeClient) -> list[dict[str, Any]]:
    return client.episodes_by_season[f"{client.series[0]['Id']}-season1"]


def test_tracks_chosen_by_hand_are_kept_for_the_series() -> None:
    client = FakeClient()
    first_ep, second_ep = episodes_of(client)[:2]  # audio #2 French, #3 English
    series = first_ep["SeriesId"]

    class SwitchPlay(FakePlay):
        """Somebody picks the English track during playback."""

        def __call__(self, url: str, headers: list[str], **kw: Any) -> PlaybackState:
            on_event = kw["on_event"]

            def switched(event: Event, state: PlaybackState) -> None:
                if event is Event.TICK:
                    for t in state.tracks:
                        if t["type"] == "audio":
                            t["selected"] = t["id"] == 2
                    on_event(Event.TRACK, state)
                on_event(event, state)

            return super().__call__(url, headers, **{**kw, "on_event": switched})

    first = PlayRequest(item=first_ep, auto_tracks=True, lang="vf")
    run_playback(client, first, play=FakePlay())  # type: ignore[arg-type]
    # nothing chosen by hand: the preference decides
    assert not first.kept and series not in client.tracks
    run_playback(client, first, play=SwitchPlay())  # type: ignore[arg-type]
    assert first.kept == client.tracks[series] == {"audio": {"Language": "eng"}}

    play = FakePlay()
    following = PlayRequest(item=second_ep, auto_tracks=True, lang="vf")  # another device
    run_playback(client, following, play=play)  # type: ignore[arg-type]
    assert play.mpv.aid == 2  # English, not the French of the preference
    assert following.kept == first.kept  # and for the one after


@pytest.mark.parametrize(
    ("kept", "before", "after"), [({}, 4, 0), ({"subtitle": None}, 4, 4),
                                  ({"subtitle": {"Language": "fre"}}, 0, 0)],
)
def test_subtitles_follow_the_audio_changed_during_playback(
    kept: dict[str, Any], before: int, after: int
) -> None:
    client = FakeClient()
    ep = episodes_of(client)[0]  # audio #2 French, #3 English; French subtitles #0, #4 forced
    client.tracks[ep["SeriesId"]] = dict(kept)
    menus: list[Any] = []
    handle = PlayerHandle()
    sent: list[tuple[Any, ...]] = []
    handle.command = lambda *a: sent.append(a)  # type: ignore[method-assign]
    sids = {0: 3, 4: 1}  # Jellyfin index -> mpv sid

    class SwitchPlay(FakePlay):
        def __call__(self, url: str, headers: list[str], **kw: Any) -> PlaybackState:
            def select(aid: int, sid: int | None) -> PlaybackState:
                for t in self.mpv.track_list:
                    if t["type"] in ("audio", "sub"):
                        t["selected"] = t["id"] == (aid if t["type"] == "audio" else sid)
                return PlaybackState(tracks=self.mpv.track_list)

            kw["on_loaded"](self.mpv)
            kw["on_event"](Event.LOADED, select(1, sids[before]))
            kw["on_event"](Event.TRACK, select(2, sids[before]))  # English, picked in the menu
            kw["on_event"](Event.TRACK, select(2, sids[before]))  # mpv is slow to follow
            kw["on_event"](Event.TRACK, select(2, sids[after]))
            return PlaybackState()

    req = PlayRequest(item=ep, auto_tracks=True, lang="vf", subtitles="auto")
    run_playback(client, req, handle, SwitchPlay(),  # type: ignore[arg-type]
                 on_tracks=lambda menu, _switch: menus.append(menu))
    assert sent == ([("set", "sid", str(sids[after]))] if before != after else [])
    assert [(m.audio_index, m.subtitle_index) for m in menus] == [
        (2, before), (3, after), (3, after), (3, after)]
    assert [m.subtitles[0][1] for m in menus] == [4, 4, 4, 4]  # « Aucun »
    # the subtitles were not picked by hand
    assert client.tracks[ep["SeriesId"]] == {**kept, "audio": {"Language": "eng"}}


def test_subtitles_changed_during_playback_are_kept_even_turned_off() -> None:
    client = FakeClient()
    ep = episodes_of(client)[0]

    class SubtitlePlay(FakePlay):
        """Somebody picks the mpv subtitle track `sid` (None: off) during playback."""

        sid: int | None = None

        def __call__(self, url: str, headers: list[str], **kw: Any) -> PlaybackState:
            on_event = kw["on_event"]

            def switched(event: Event, state: PlaybackState) -> None:
                if event is Event.TICK:
                    for t in state.tracks:
                        if t["type"] == "sub":
                            t["selected"] = t["id"] == self.sid
                    on_event(Event.TRACK, state)
                on_event(event, state)

            return super().__call__(url, headers, **{**kw, "on_event": switched})

    play = SubtitlePlay()
    play.sid = 2  # full French subtitles
    run_playback(client, PlayRequest(item=ep, auto_tracks=True), play=play)  # type: ignore[arg-type]
    assert client.tracks[ep["SeriesId"]] == {"subtitle": {"Language": "fre"}}
    play.sid = None
    req = PlayRequest(item=ep, auto_tracks=True)
    run_playback(client, req, play=play)  # type: ignore[arg-type]
    assert client.tracks[ep["SeriesId"]] == {"subtitle": None}


def test_tracks_picked_on_the_details_page_are_kept() -> None:
    client = FakeClient()
    ep = episodes_of(client)[0]
    req = PlayRequest(item=ep, audio_index=3, subtitle_index=5)
    run_playback(client, req, play=FakePlay())  # type: ignore[arg-type]
    assert client.tracks == {}  # shown there, not picked
    req = PlayRequest(item=ep, audio_index=3, subtitle_index=5, picked=("subtitle",))
    run_playback(client, req, play=FakePlay())  # type: ignore[arg-type]
    assert client.tracks == {ep["SeriesId"]: {"subtitle": {"Language": "fre"}}}


def test_playback_does_not_need_the_kept_tracks() -> None:
    class Broken(FakeClient):
        def series_tracks(self, series_id: str) -> dict[str, Any]:
            raise JellyfinError("no answer")

        def keep_series_tracks(self, series_id: str, changes: dict[str, Any]) -> None:
            raise JellyfinError("no answer")

    client = Broken()
    play = FakePlay()
    req = PlayRequest(item=episodes_of(client)[0], auto_tracks=True, picked=("audio",))
    run_playback(client, req, play=play)  # type: ignore[arg-type]
    assert play.calls


def test_films_keep_nothing() -> None:
    client = FakeClient()
    req = PlayRequest(item=client.movies[0], audio_index=3, picked=("audio",))
    run_playback(client, req, play=FakePlay())  # type: ignore[arg-type]
    assert client.tracks == {}


def test_controller_runs_in_thread_and_reports_back(qapp, wait_until) -> None:
    client = FakeClient()
    gate = threading.Event()
    play = FakePlay(block=gate)
    ctrl = PlaybackController(client, play=play)  # type: ignore[arg-type]
    started: list[Any] = []
    finished: list[tuple[Any, PlaybackState]] = []
    ctrl.started.connect(started.append)
    ctrl.finished.connect(lambda item, state: finished.append((item, state)))
    movie = client.movies[2]
    assert ctrl.play(PlayRequest(item=movie, audio_index=3, subtitle_index=None))
    assert ctrl.is_playing and started == [movie]
    assert not ctrl.play(PlayRequest(item=movie))  # one playback at a time
    gate.set()
    wait_until(lambda: bool(finished))
    assert finished[0][1].position == 1200.0
    assert not ctrl.is_playing
    assert play.mpv.aid == 2 and play.mpv.sid == "no"


def test_controller_reports_errors(qapp, wait_until) -> None:
    client = FakeClient()

    def broken_play(*_a: Any, **_kw: Any) -> PlaybackState:
        raise RuntimeError("libmpv-2.dll introuvable")

    ctrl = PlaybackController(client, play=broken_play)
    failed: list[str] = []
    ctrl.failed.connect(lambda _item, msg: failed.append(msg))
    ctrl.play(PlayRequest(item=client.movies[0]))
    wait_until(lambda: bool(failed))
    assert "libmpv" in failed[0]
    assert not ctrl.is_playing


def test_run_playback_passes_the_episode_zones() -> None:
    client = FakeClient()
    ep = client.episodes_by_season[f"{client.series[0]['Id']}-season1"][0]
    client.segments[ep["Id"]] = [
        {"Type": "Intro", "StartTicks": 60 * T, "EndTicks": 150 * T},
        {"Type": "Outro", "StartTicks": 2600 * T, "EndTicks": 2800 * T},
    ]
    seen: list[Zone | None] = []
    play = FakePlay()
    run_playback(client, PlayRequest(item=ep), play=play, on_zone=seen.append)  # type: ignore[arg-type]
    intro = Zone(ZoneKind.INTRO, 60, 150)
    credits = Zone(ZoneKind.CREDITS, 2600, 0.8 * 3600 + 1)  # the Outro beats the chapter
    assert play.calls[0][2]["zones"] == [intro, credits]
    assert seen == [intro, credits]

    play = FakePlay()  # movies: no lookup, no zones
    run_playback(client, PlayRequest(item=client.movies[0]), play=play, on_zone=seen.append)  # type: ignore[arg-type]
    assert play.calls[0][2]["zones"] == [] and play.calls[0][2]["on_zone"] is None


def test_embedded_playback_uses_own_controls() -> None:
    client = FakeClient()
    play = FakePlay()
    props: list[tuple[str, object]] = []
    menus: list[object] = []
    req = PlayRequest(item=client.movies[0], wid=1234, auto_tracks=True, volume=55.0)
    run_playback(client, req, play=play, on_property=lambda n, v: props.append((n, v)),  # type: ignore[arg-type]
                 on_tracks=lambda menu, _switch: menus.append(menu))
    kw = play.calls[0][2]
    assert kw["osc"] is False and kw["volume"] == 55.0
    assert ("duration", 3000.0) in props
    menu = menus[0]
    assert [label for label, _ in menu.subtitles][0] == "Aucun"
    assert menu.audio == [("Français", 2), ("Anglais — TrueHD", 3)]
    # what mpv reports as selected (the fake mpv's track list), as Jellyfin indexes
    assert (menu.audio_index, menu.subtitle_index) == (2, 4)

    play = FakePlay()  # own mpv window (no wid): mpv's controller
    run_playback(client, PlayRequest(item=client.movies[0]), play=play,  # type: ignore[arg-type]
                 on_property=lambda n, v: None)
    assert play.calls[0][2]["osc"] is True and play.calls[0][2]["on_property"] is None


def test_subtitle_prefetch_loads_embedded_text_subtitles(tmp_path) -> None:
    import os
    import time

    from jellyplayer.ui.playback import SubtitlePrefetch

    streams = [
        {"Index": 0, "Type": "Video"},
        {"Index": 1, "Type": "Subtitle", "Codec": "subrip", "IsTextSubtitleStream": True,
         "Language": "fre", "DisplayTitle": "Français"},
        {"Index": 2, "Type": "Subtitle", "Codec": "PGSSUB", "IsTextSubtitleStream": False},
        {"Index": 3, "Type": "Subtitle", "Codec": "srt", "IsExternal": True,
         "IsTextSubtitleStream": True},
        {"Index": 4, "Type": "Subtitle", "Codec": "ass", "IsTextSubtitleStream": True},
    ]

    class Client:
        def subtitle(self, item_id: str, source_id: str, stream: dict) -> bytes:
            return f"sub {stream['Index']}".encode()

    class Handle:
        def __init__(self) -> None:
            self.commands: list[tuple] = []

        def command(self, *args) -> None:
            self.commands.append(args)

    external: dict[str, int] = {"http://x/ext.srt": 3}
    handle = Handle()
    pf = SubtitlePrefetch(Client(), "it", "src", streams, external, handle,  # type: ignore[arg-type]
                          delay=0)
    assert [s["Index"] for s in pf.wanted] == [1, 4]  # not PGS, not already external
    pf.start()
    deadline = time.monotonic() + 5
    while len(pf.loaded) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    paths = pf.loaded
    assert [external[p] for p in paths] == [1, 4]
    assert paths[1].endswith("4.ass") and open(paths[0]).read() == "sub 1"
    assert handle.commands[0] == ("sub-add", paths[0], "auto", "Français", "fre")
    pf.stop()
    deadline = time.monotonic() + 5
    while os.path.exists(paths[0]) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not os.path.exists(paths[0])  # deleted when playback ends


def test_trailer_plays_without_server_or_token(tmp_path, monkeypatch) -> None:
    exe = tmp_path / "yt-dlp.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(playback_mod, "ytdl_path", lambda: exe)
    client = FakeClient()
    movie = client.movies[0]
    url = "https://www.youtube.com/watch?v=t0"
    req = trailer_request(movie, "Bande-annonce VF", url)
    req.wid = 7
    calls: list[tuple[str, list[str], dict[str, Any]]] = []

    def fake_play(u: str, headers: list[str], **kw: Any) -> PlaybackState:
        calls.append((u, headers, kw))
        return PlaybackState(position=30.0, reached_end=True)

    seen: list[str] = []
    run_playback(client, req, play=fake_play,  # type: ignore[arg-type]
                 on_property=lambda name, _v: seen.append(name))
    u, headers, kw = calls[0]
    assert u == url and headers == []  # never the Jellyfin token
    assert kw["ytdl_path"] == str(exe) and kw["wid"] == 7 and kw["osc"] is False
    assert kw["title"] == f"Bande-annonce — {movie['Name']}"
    assert client.calls == []  # no PlaybackInfo, no reporting
    assert req.item["Type"] == "Trailer" and req.item["TrailerUrl"] == url


def test_trailer_without_ytdlp(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(playback_mod, "ytdl_path", lambda: tmp_path / "missing.exe")
    req = trailer_request({"Id": "m1", "Name": "Dune"}, "BA", "https://y/1")
    with pytest.raises(TrailerError):
        run_playback(FakeClient(), req, play=lambda *a, **k: PlaybackState())  # type: ignore[arg-type]


def test_next_episode_skips_an_intro_at_the_very_start(qapp) -> None:
    ctrl = PlaybackController(FakeClient())  # type: ignore[arg-type]
    sent: list[tuple[str, ...]] = []
    ctrl.send_command = lambda *a: sent.append(a)  # type: ignore[method-assign]
    shown: list[Any] = []
    ctrl.skip_available.connect(shown.append)
    item = {"Id": "e2", "Type": "Episode"}
    intro = Zone(ZoneKind.INTRO, 5.0, 95.0)

    req = PlayRequest(item=item, skip_intro=True)
    ctrl._on_zone(req, intro)
    assert sent == [("seek", "95.000", "absolute")] and shown == []
    ctrl._on_zone(req, intro)  # only once
    assert len(sent) == 1 and shown == [intro]


def test_intro_is_offered_not_skipped_otherwise(qapp) -> None:
    ctrl = PlaybackController(FakeClient())  # type: ignore[arg-type]
    sent: list[tuple[str, ...]] = []
    ctrl.send_command = lambda *a: sent.append(a)  # type: ignore[method-assign]
    item = {"Id": "e2", "Type": "Episode"}
    early = Zone(ZoneKind.INTRO, 5.0, 95.0)
    late = Zone(ZoneKind.INTRO, 600.0, 690.0)
    ctrl._on_zone(PlayRequest(item=item), early)  # not from « next episode »
    ctrl._on_zone(PlayRequest(item=item, skip_intro=True, start=300.0), early)  # resumed
    ctrl._on_zone(PlayRequest(item=item, skip_intro=True), late)  # not at the start
    assert sent == []
