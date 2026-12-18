"""A stand-in for the python-mpv module: drives `player.play()` without libmpv.

`fake_mpv_module(script)` returns an object with `MPV` and `MpvEventEndFile` like the real
module. When `play()` is called, `script(fake)` runs in a thread of its own (as mpv's
event thread would) and simulates mpv with `fake.set(...)`, `fake.emit(...)` and
`fake.end(...)`.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any


class MpvEventEndFile:
    EOF = "eof"
    STOP = "stop"
    ERROR = "error"


class FakeMPV:
    def __init__(self, script: Callable[[FakeMPV], None] | None, **options: Any) -> None:
        self.options = options
        self.script = script
        self.url: str | None = None
        self.commands: list[tuple[Any, ...]] = []
        self.track_list: list[dict[str, Any]] = []
        self.terminated = False
        self.aid: Any = "auto"
        self.sid: Any = "auto"
        self._props: dict[str, list[Callable[[str, Any], None]]] = {}
        self._events: dict[str, list[Callable[[Any], None]]] = {}
        self._thread: threading.Thread | None = None
        self.quit_requested = threading.Event()

    # -- python-mpv API used by jellyplayer.player --------------------------------------

    def property_observer(self, name: str) -> Callable[[Callable[..., None]], Callable[..., None]]:
        def deco(fn: Callable[..., None]) -> Callable[..., None]:
            self.observe_property(name, fn)
            return fn

        return deco

    def observe_property(self, name: str, fn: Callable[[str, Any], None]) -> None:
        self._props.setdefault(name, []).append(fn)

    def event_callback(self, name: str) -> Callable[[Callable[..., None]], Callable[..., None]]:
        def deco(fn: Callable[..., None]) -> Callable[..., None]:
            self._events.setdefault(name, []).append(fn)
            return fn

        return deco

    def play(self, url: str) -> None:
        self.url = url
        if self.script is not None:
            self._thread = threading.Thread(target=self.script, args=(self,), daemon=True)
            self._thread.start()

    def command(self, *args: Any) -> None:
        self.commands.append(args)
        if args and args[0] == "quit":
            self.quit_requested.set()
            self.emit("shutdown")

    def command_async(self, *args: Any) -> None:
        self.command(*args)

    def terminate(self) -> None:
        self.terminated = True

    # -- for the scripts ----------------------------------------------------------------

    def set(self, name: str, value: Any) -> None:
        for fn in self._props.get(name, []):
            fn(name, value)

    def emit(self, name: str, data: Any = None) -> None:
        for fn in self._events.get(name, []):
            fn(SimpleNamespace(data=data))

    def end(self, reason: str = MpvEventEndFile.EOF, error: int = 0) -> None:
        self.emit("end-file", SimpleNamespace(reason=reason, error=error))


def fake_mpv_module(script: Callable[[FakeMPV], None] | None = None) -> SimpleNamespace:
    created: list[FakeMPV] = []

    def factory(**options: Any) -> FakeMPV:
        m = FakeMPV(script, **options)
        created.append(m)
        return m

    return SimpleNamespace(MPV=factory, MpvEventEndFile=MpvEventEndFile, created=created)
