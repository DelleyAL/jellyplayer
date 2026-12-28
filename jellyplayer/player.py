"""libmpv wrapper + playback reporting.

python-mpv callbacks run in mpv's event thread: they only push events into a queue.
`play()` drains that queue in the caller's thread and hands each event, with a fresh
PlaybackState snapshot, to `on_event` (e.g. a Reporter). The UI runs `play()` in a
worker thread and forwards what it needs to Qt through Signals.
"""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import ModuleType
from typing import Any, Protocol

from jellyplayer.api import JellyfinError, seconds_to_ticks
from jellyplayer.paths import (
    IS_MAC,
    IS_WINDOWS,
    MAC_LIB_DIRS,
    is_arm_linux,
    libmpv_name,
    vendor_dir,
)
from jellyplayer.segments import Zone, zone_at
from jellyplayer.tracks import mpv_track_id, selected_jellyfin_index

log = logging.getLogger(__name__)

_mpv: ModuleType | None = None

PROGRESS_INTERVAL = 10.0
# Properties sent to `on_property` (the app's own player controls).
LIVE_PROPERTIES = (
    "time-pos",
    "duration",
    "pause",
    "volume",
    "mute",
    "demuxer-cache-time",
    "paused-for-cache",
    "speed",
)




def load_mpv() -> ModuleType:
    """Import python-mpv after making libmpv findable.

    Windows: vendor/libmpv-2.dll (scripts/fetch_libmpv.ps1). macOS: vendor/ (the .app) or
    Homebrew (`brew install mpv`). Linux / Raspberry Pi: the system's libmpv
    (`sudo apt install libmpv2`), or vendor/.
    """
    global _mpv
    if _mpv is None:
        vendor = vendor_dir()
        if IS_WINDOWS:
            if not (vendor / "libmpv-2.dll").exists():
                raise RuntimeError(
                    f"libmpv-2.dll introuvable dans {vendor} "
                    "(lancer scripts\\fetch_libmpv.ps1)"
                )
            os.add_dll_directory(str(vendor))
            os.environ["PATH"] = str(vendor) + os.pathsep + os.environ.get("PATH", "")
        elif IS_MAC:
            # ctypes.util.find_library reads this variable at call time.
            dirs = [str(vendor), *MAC_LIB_DIRS, os.environ.get("DYLD_FALLBACK_LIBRARY_PATH", "")]
            os.environ["DYLD_FALLBACK_LIBRARY_PATH"] = os.pathsep.join(d for d in dirs if d)
        else:
            dirs = [str(vendor), os.environ.get("LD_LIBRARY_PATH", "")]
            os.environ["LD_LIBRARY_PATH"] = os.pathsep.join(d for d in dirs if d)
        try:
            import mpv
        except OSError as e:
            hint = "brew install mpv" if IS_MAC else "sudo apt install libmpv2"
            raise RuntimeError(f"{libmpv_name()} introuvable ({hint})") from e

        _mpv = mpv
    return _mpv


def default_vo() -> str:
    """gpu-next everywhere except small ARM boards (Raspberry Pi: lighter `gpu`)."""
    return "gpu" if is_arm_linux() else "gpu-next"


class RenderHost(Protocol):
    """Where the video is drawn through mpv's render API (see ui/mpv_gl.py).

    `attach(player)` and `detach()` are called from the playback thread: the host creates
    and frees its render context in the UI thread and returns once it is done."""

    def attach(self, player: Any) -> None: ...
    def detach(self) -> None: ...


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
    tracks: list[dict[str, Any]] = field(default_factory=list)
    reached_end: bool = False
    error: str | None = None


class PlayerHandle:
    """Lets another thread close the mpv window (e.g. when the UI quits)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._player: Any = None
        self._stop_requested = False

    def _attach(self, player: Any) -> None:
        with self._lock:
            self._player = player
            stop = self._stop_requested
        if stop:
            self._quit(player)

    def _detach(self) -> None:
        with self._lock:
            self._player = None

    @staticmethod
    def _quit(player: Any) -> None:
        try:
            player.command("quit")
        except Exception:  # core already gone
            pass

    def command(self, *args: Any) -> None:
        """Send an input command to mpv without waiting (no-op when mpv is not running)."""
        with self._lock:
            player = self._player
        if player is None:
            return
        try:
            player.command_async(*args)
        except Exception:  # core shutting down
            pass

    def stop(self) -> None:
        with self._lock:
            self._stop_requested = True
            player = self._player
        if player is not None:
            self._quit(player)


@dataclass(frozen=True)
class ExternalSub:
    url: str
    title: str = ""
    lang: str = ""


def apply_tracks(
    player: Any,
    streams: list[dict[str, Any]],
    *,
    external_subs: list[ExternalSub] | None = None,
    external: Mapping[str, int] | None = None,
    audio_index: int | None = None,
    subtitle_index: int | None = None,
) -> None:
    """Load external subtitles, then select the chosen Jellyfin streams.

    `audio_index` None keeps mpv's choice; `subtitle_index` None turns subtitles off.
    Runs at `file-loaded`, in the thread that called `play()`.
    """
    for sub in external_subs or []:
        try:
            player.command("sub-add", sub.url, "auto", sub.title, sub.lang)
        except Exception as e:
            log.warning("Sous-titre externe non chargé : %s", e)
    tracks = list(player.track_list or [])
    if audio_index is not None:
        aid = mpv_track_id(streams, tracks, audio_index, external)
        if aid is not None:
            player.aid = aid
        else:
            log.warning("Piste audio #%s introuvable dans mpv", audio_index)
    if subtitle_index is None:
        player.sid = "no"
    else:
        sid = mpv_track_id(streams, tracks, subtitle_index, external)
        if sid is not None:
            player.sid = sid
        else:
            log.warning("Sous-titre #%s introuvable dans mpv", subtitle_index)


def play(
    url: str,
    http_headers: list[str],
    *,
    title: str | None = None,
    start: float | None = None,
    fullscreen: bool = False,
    hwdec: str = "auto-safe",
    on_event: Callable[[Event, PlaybackState], None] | None = None,
    on_loaded: Callable[[Any], None] | None = None,
    handle: PlayerHandle | None = None,
    tick_interval: float = PROGRESS_INTERVAL,
    wid: int | None = None,
    on_fullscreen: Callable[[bool], None] | None = None,
    zones: list[Zone] | None = None,
    on_zone: Callable[[Zone | None], None] | None = None,
    on_property: Callable[[str, Any], None] | None = None,
    osc: bool = True,
    volume: float | None = None,
    ytdl_path: str | None = None,
    render_host: RenderHost | None = None,
) -> PlaybackState:
    """Play `url` and block until mpv is closed or the file ends.

    mpv opens its own window, or draws inside the native window `wid` (a Qt widget).
    Embedded, mpv cannot go fullscreen itself: `on_fullscreen(bool)` is called from mpv's
    thread when its `fullscreen` property changes (key f, double-click, Esc) so the host
    window can follow.

    `on_event` runs in the caller's thread: on LOADED, every `tick_interval` seconds
    (TICK), and on pause toggle, seek or track change. `on_loaded(mpv_player)` runs in
    the caller's thread at LOADED, before `on_event` (track selection). `handle.stop()`
    closes the window from any thread.

    `on_zone(zone)` is called from mpv's thread when playback enters one of `zones`
    (intro, recap, end credits), by playing on or seeking, and `on_zone(None)` when it
    leaves it.

    `on_property(name, value)` (mpv's thread) for each change of LIVE_PROPERTIES, for
    controls drawn by the host; `osc=False` then hides mpv's own controller and messages.

    `ytdl_path`: yt-dlp.exe, to play a web page (a YouTube trailer) through mpv's ytdl
    hook; no ytdl otherwise.

    `render_host` instead of `wid`: mpv renders through its render API into that host
    (macOS, where `wid` does not work with libmpv).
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
        "vo": default_vo(),
        # Raspberry Pi: its HEVC decoder (drm / v4l2) is not in mpv's "safe" list.
        "hwdec": "auto" if hwdec == "auto-safe" and is_arm_linux() else hwdec,
        "cache": "yes",
        "demuxer_max_bytes": "512MiB",
        "demuxer_readahead_secs": 60,
        "osc": osc,
        "input_default_bindings": True,
        "input_vo_keyboard": True,
        "keep_open": "no",
        "force_window": "immediate",
        "ytdl": False,
        "fullscreen": fullscreen,
    }
    if http_headers:
        options["http_header_fields"] = ",".join(http_headers)
    script_opts: list[str] = []
    if render_host is not None:
        options["vo"] = "libmpv"
        options["force_window"] = False
        script_opts.append("osc-idlescreen=no")
    elif wid is not None:
        # Embedded: the host shows its own loading screen until the video starts (no
        # mpv logo), and forwards mouse/keyboard (an embedded mpv window gets no input).
        options["wid"] = str(wid)
        options["force_window"] = False
        script_opts.append("osc-idlescreen=no")
    if ytdl_path:
        if "," in ytdl_path:
            raise ValueError("script-opts est séparé par des virgules")
        options["ytdl"] = True
        options["ytdl_format"] = "bestvideo[height<=?1080]+bestaudio/best"
        script_opts.append(f"ytdl_hook-ytdl_path={ytdl_path}")
    if script_opts:
        options["script_opts"] = ",".join(script_opts)
    if not osc:
        options["osd_level"] = 0  # the host shows position, volume…
    if volume is not None:
        options["volume"] = f"{volume:g}"
    if title:
        options["force_media_title"] = title
        options["title"] = f"{title} — JellyPlayer"
    if start:
        options["start"] = f"{start:.3f}"

    player = mpv.MPV(**options)

    current_zone: Zone | None = None

    @player.property_observer("time-pos")
    def _on_time(_name: str, value: float | None) -> None:
        nonlocal current_zone
        if value is None:
            return
        state.position = value
        if not zones or on_zone is None or not restarted:
            return
        zone = zone_at(zones, value)
        if zone != current_zone:
            current_zone = zone
            on_zone(zone)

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

    if on_property is not None:

        def _forward(name: str, value: Any) -> None:
            on_property(name, value)

        for prop in LIVE_PROPERTIES:
            player.observe_property(prop, _forward)

    if on_fullscreen is not None:

        @player.property_observer("fullscreen")
        def _on_fullscreen(_name: str, value: bool | None) -> None:
            on_fullscreen(bool(value))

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

    if handle is not None:
        handle._attach(player)
    try:
        if render_host is not None:
            render_host.attach(player)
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
                if on_loaded:
                    try:
                        on_loaded(player)
                    except Exception:
                        log.exception("Sélection des pistes impossible")
            snapshot()
            if on_event:
                on_event(ev, state)
    finally:
        if handle is not None:
            handle._detach()
        if render_host is not None:
            render_host.detach()  # the render context must go before the core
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
        self,
        client: ReportingClient,
        item_id: str,
        media_source_id: str,
        play_session_id: str,
        media_streams: list[dict[str, Any]],
        external: Mapping[str, int] | None = None,
    ) -> None:
        self.client = client
        self.media_streams = media_streams
        self.external = dict(external or {})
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
            "audio_stream_index": selected_jellyfin_index(
                self.media_streams, state.tracks, "audio", self.external
            ),
            "subtitle_stream_index": selected_jellyfin_index(
                self.media_streams, state.tracks, "sub", self.external
            ),
        }
        if event is Event.LOADED or not self.started:
            self.started = self._safe(self.client.report_start, **kw)
        else:
            self._safe(self.client.report_progress, **kw)

    def stop(self, state: PlaybackState) -> None:
        if self.started:
            self._safe(self.client.report_stopped, position_ticks=seconds_to_ticks(state.position))
            self.started = False
