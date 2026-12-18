import argparse
from typing import Any

import pytest

from jellyplayer import cli
from jellyplayer.api import JellyfinError
from jellyplayer.player import Event, PlaybackState, Reporter, selected_ff_index


class FakeClient:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.fail = fail

    def _record(self, name: str, *a: Any, **kw: Any) -> None:
        self.calls.append((name, a, kw))
        if self.fail:
            raise JellyfinError("boom")

    def report_start(self, *a: Any, **kw: Any) -> None:
        self._record("start", *a, **kw)

    def report_progress(self, *a: Any, **kw: Any) -> None:
        self._record("progress", *a, **kw)

    def report_stopped(self, *a: Any, **kw: Any) -> None:
        self._record("stopped", *a, **kw)


def test_reporter_lifecycle() -> None:
    client = FakeClient()
    rep = Reporter(client, "it", "src", "ps")
    state = PlaybackState(position=1200.0, audio_index=1, subtitle_index=None)

    rep(Event.LOADED, state)
    state.paused = True
    rep(Event.PAUSE, state)
    state.position = 1210.5
    rep(Event.TICK, state)
    rep.stop(state)
    rep.stop(state)  # second stop is a no-op

    names = [c[0] for c in client.calls]
    assert names == ["start", "progress", "progress", "stopped"]
    _, args, kw = client.calls[0]
    assert args == ("it", "src", "ps")
    assert kw == {
        "position_ticks": 12_000_000_000,
        "is_paused": False,
        "audio_stream_index": 1,
        "subtitle_stream_index": None,
    }
    assert client.calls[1][2]["is_paused"] is True
    assert client.calls[3][2] == {"position_ticks": 12_105_000_000}


def test_reporter_retries_start_and_swallows_errors() -> None:
    client = FakeClient(fail=True)
    rep = Reporter(client, "it", "src", "ps")
    rep(Event.LOADED, PlaybackState())
    assert not rep.started
    client.fail = False
    rep(Event.TICK, PlaybackState(position=10))
    assert rep.started
    assert [c[0] for c in client.calls] == ["start", "start"]


def test_reporter_stop_without_start_does_nothing() -> None:
    client = FakeClient()
    Reporter(client, "it", "src", "ps").stop(PlaybackState())
    assert client.calls == []


TRACKS = [
    {"type": "video", "id": 1, "ff-index": 0, "selected": True},
    {"type": "audio", "id": 1, "ff-index": 1, "lang": "fre", "selected": False},
    {"type": "audio", "id": 2, "ff-index": 2, "lang": "eng", "selected": True},
    {"type": "sub", "id": 1, "ff-index": 3, "selected": False},
    {"type": "sub", "id": 2, "selected": True, "external": True},
]


def test_selected_ff_index() -> None:
    assert selected_ff_index(TRACKS, "audio") == 2
    assert selected_ff_index(TRACKS, "video") == 0
    assert selected_ff_index(TRACKS, "sub") is None  # external: no Jellyfin embedded index


def _args(resume: bool = False, from_start: bool = False) -> argparse.Namespace:
    return argparse.Namespace(resume=resume, from_start=from_start)


ITEM = {"UserData": {"PlaybackPositionTicks": 12_000_000_000}}


def test_choose_start_without_saved_position() -> None:
    assert cli.choose_start({"UserData": {}}, _args()) == 0.0


def test_choose_start_flags() -> None:
    assert cli.choose_start(ITEM, _args(resume=True)) == 1200.0
    assert cli.choose_start(ITEM, _args(from_start=True)) == 0.0


@pytest.mark.parametrize(("answers", "expected"), [([""], 1200.0), (["x", "d"], 0.0)])
def test_choose_start_prompt(monkeypatch, answers: list[str], expected: float) -> None:
    it = iter(answers)
    monkeypatch.setattr("builtins.input", lambda _prompt: next(it))
    assert cli.choose_start(ITEM, _args()) == expected


def test_fmt_time() -> None:
    assert cli.fmt_time(1200) == "0:20:00"
    assert cli.fmt_time(3725.9) == "1:02:05"
