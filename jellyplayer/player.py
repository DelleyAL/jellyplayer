"""libmpv wrapper + playback reporting.

python-mpv callbacks run in mpv's event thread: they only push events into a queue.
`play()` drains that queue in the caller's thread and hands each event, with a fresh
PlaybackState snapshot, to `on_event` (e.g. a Reporter). In phase 3 the same events
will be forwarded to Qt through Signals.
"""

from __future__ import annotations

import logging
import os
import queue
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol

from jellyplayer.api import JellyfinError, seconds_to_ticks

log = logging.getLogger(__name__)

_mpv: ModuleType | None = None

PROGRESS_INTERVAL = 10.0


def vendor_dir() -> Path:
    if getattr(sys, "frozen", False):  # PyInstaller one-folder build
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "vendor"
    return Path(__file__).resolve().parent.parent / "vendor"


def load_mpv() -> ModuleType:
    """Import python-mpv after making vendor/libmpv-2.dll findable."""
    global _mpv
    if _mpv is None:
        vendor = vendor_dir()
        if not (vendor / "libmpv-2.dll").exists():
            raise RuntimeError(
                f"libmpv-2.dll introuvable dans {vendor} "
                "(lancer scripts\\fetch_libmpv.ps1)"
            )
        os.add_dll_directory(str(vendor))
        os.environ["PATH"] = str(vendor) + os.pathsep + os.environ.get("PATH", "")
        import mpv

        _mpv = mpv
    return _mpv


class Event(StrEnum):
    LOADED = "loaded"
    TICK = "tick"
    PAUSE = "pause"
    SEEK = "seek"
    TRACK = "track"


@dataclass
class PlaybackState:
    position: float = 0.0
    duration: float | None = None
    paused: bool = False
    audio_index: int | None = None  # Jellyfin/ffprobe index (mpv ff-index)
    subtitle_index: int | None = None
    tracks: list[dict[str, Any]] = field(default_factory=list)
    reached_end: bool = False
    error: str | None = None


def selected_ff_index(tracks: list[dict[str, Any]], kind: str) -> int | None:
    """ff-index of the selected track of `kind` ("audio" / "sub"), None if none/external."""
    for t in tracks:
        if t.get("type") == kind and t.get("selected") and not t.get("external"):
            idx = t.get("ff-index")
            return int(idx) if idx is not None else None
    return None


def play(
    url: str,
    http_headers: list[str],
    *,
    title: str | None = None,
    start: float | None = None,
    fullscreen: bool = False,
    on_event: Callable[[Event, PlaybackState], None] | None = None,
    tick_interval: float = PROGRESS_INTERVAL,
) -> PlaybackState:
    """Play `url` in a new mpv window and block until it is closed or the file ends.

    `on_event` runs in the caller's thread: on LOADED, every `tick_interval` seconds
    (TICK), and on pause toggle, seek or track change.
    """
    mpv = load_mpv()
    for h in http_headers:
        if "," in h:
            raise ValueError("http-header-fields est séparé par des virgules")

    state = PlaybackState(position=start or 0.0)
    events: queue.Queue[Event | None] = queue.Queue()
    loaded = False
    restarted = False  # first playback-restart after load is the initial start, not a seek

    options: dict[str, Any] = {
        "vo": "gpu-next",
        "hwdec": "auto-safe",
        "cache": "yes",
        "demuxer_max_bytes": "512MiB",
        "demuxer_readahead_secs": 60,
        "osc": True,
        "input_default_bindings": True,
        "input_vo_keyboard": True,
        "keep_open": "no",
        "force_window": "immediate",
        "ytdl": False,
        "fullscreen": fullscreen,
        "http_header_fields": ",".join(http_headers),
    }
    if title:
        options["force_media_title"] = title
        options["title"] = f"{title} — JellyPlayer"
    if start:
        options["start"] = f"{start:.3f}"

    player = mpv.MPV(**options)

    @player.property_observer("time-pos")
    def _on_time(_name: str, value: float | None) -> None:
        if value is not None:
            state.position = value

    @player.property_observer("duration")
    def _on_duration(_name: str, value: float | None) -> None:
        if value is not None:
            state.duration = value

    @player.property_observer("pause")
    def _on_pause(_name: str, value: bool | None) -> None:
        state.paused = bool(value)
        if restarted:
            events.put(Event.PAUSE)

    # aid/sid settle while the file loads: only report changes once playback has started.
    @player.property_observer("aid")
    @player.property_observer("sid")
    def _on_track(_name: str, _value: Any) -> None:
        if restarted:
            events.put(Event.TRACK)

    @player.event_callback("file-loaded")
    def _on_file_loaded(_event: Any) -> None:
        nonlocal loaded
        loaded = True
        events.put(Event.LOADED)

    @player.event_callback("playback-restart")
    def _on_restart(_event: Any) -> None:
        nonlocal restarted
        if not loaded:
            return
        if restarted:
            events.put(Event.SEEK)
        restarted = True

    @player.event_callback("end-file")
    def _on_end_file(event: Any) -> None:
        reason = event.data.reason
        if reason == mpv.MpvEventEndFile.EOF:
            state.reached_end = True
        elif reason == mpv.MpvEventEndFile.ERROR:
            state.error = f"erreur mpv {event.data.error}"
        events.put(None)

    @player.event_callback("shutdown")
    def _on_shutdown(_event: Any) -> None:
        events.put(None)

    def snapshot() -> None:
        try:
            tracks = player.track_list
        except Exception:  # core already shut down
            return
        if tracks:
            state.tracks = list(tracks)
            state.audio_index = selected_ff_index(state.tracks, "audio")
            state.subtitle_index = selected_ff_index(state.tracks, "sub")

    try:
        player.play(url)
        next_tick = time.monotonic() + tick_interval
        while True:
            try:
                ev = events.get(timeout=max(0.0, next_tick - time.monotonic()))
            except queue.Empty:
                ev = Event.TICK if loaded else None
                next_tick = time.monotonic() + tick_interval
                if ev is None:
                    continue
            if ev is None:
                break
            if ev is Event.LOADED:
                next_tick = time.monotonic() + tick_interval
            snapshot()
            if on_event:
                on_event(ev, state)
    finally:
        player.terminate()

    if state.reached_end and state.duration:
        state.position = state.duration
    return state


class ReportingClient(Protocol):
    def report_start(self, *a: Any, **kw: Any) -> None: ...
    def report_progress(self, *a: Any, **kw: Any) -> None: ...
    def report_stopped(self, *a: Any, **kw: Any) -> None: ...


class Reporter:
    """Turns player events into /Sessions/Playing{,/Progress,/Stopped} calls.

    Network errors are logged and never interrupt playback.
    """

    def __init__(
        self, client: ReportingClient, item_id: str, media_source_id: str, play_session_id: str
    ) -> None:
        self.client = client
        self.ids = (item_id, media_source_id, play_session_id)
        self.started = False
        self.last_state: PlaybackState | None = None

    def _safe(self, fn: Callable[..., None], **kw: Any) -> bool:
        try:
            fn(*self.ids, **kw)
            return True
        except JellyfinError as e:
            log.warning("Report de lecture impossible : %s", e)
            return False

    def __call__(self, event: Event, state: PlaybackState) -> None:
        self.last_state = state
        kw: dict[str, Any] = {
            "position_ticks": seconds_to_ticks(state.position),
            "is_paused": state.paused,
            "audio_stream_index": state.audio_index,
            "subtitle_stream_index": state.subtitle_index,
        }
        if event is Event.LOADED or not self.started:
            self.started = self._safe(self.client.report_start, **kw)
        else:
            self._safe(self.client.report_progress, **kw)

    def stop(self, state: PlaybackState) -> None:
        if self.started:
            self._safe(self.client.report_stopped, position_ticks=seconds_to_ticks(state.position))
            self.started = False
