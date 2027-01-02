"""Starts mpv from the UI.

The whole playback (PlaybackInfo, mpv loop, progress reports) runs in a dedicated
thread: python-mpv callbacks and HTTP never touch the UI thread. Results come back to Qt
only through Signals of this QObject (which lives in the UI thread).
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from jellyplayer import player
from jellyplayer.api import SUBTITLE_FORMATS, JellyfinClient, JellyfinError, ticks_to_seconds
from jellyplayer.paths import vendor_dir, yt_dlp_name
from jellyplayer.player import Event, ExternalSub, PlaybackState, PlayerHandle
from jellyplayer.segments import INTRO_AT_START, Zone, ZoneKind, episode_zones
from jellyplayer.tracks import (
    choose_streams,
    memo,
    mpv_track_id,
    selected_jellyfin_index,
    subtitle_for,
    subtitle_memo,
)
from jellyplayer.ui.labels import (
    audio_options,
    playback_title,
    secondary_subtitles,
    subtitle_options,
)

log = logging.getLogger(__name__)

Item = dict[str, Any]

# Seconds of playback before the subtitles are downloaded: the stream fills mpv's
# cache first (the server may have to read the whole file to extract them).
SUBTITLE_PREFETCH_DELAY = 10.0


@dataclass
class PlayRequest:
    item: Item
    media_source_id: str | None = None
    audio_index: int | None = None
    subtitle_index: int | None = None
    start: float = 0.0
    fullscreen: bool | None = None  # None: the user's preference (Session.play)
    # True: ignore audio/subtitle_index and choose the tracks from `lang` once the
    # source is known (« Lire » without the details page, next episode).
    auto_tracks: bool = False
    lang: str = "vo"  # "vo" or "vf"
    # What was changed by hand on the title's page: "audio", "subtitle", both or nothing.
    picked: tuple[str, ...] = ()
    # Tracks chosen by hand for this series (tracks.memo), used by `auto_tracks`; None: ask the
    # server. Kept up to date during playback, for the next episode.
    kept: dict[str, Any] | None = None
    subtitles: str = "none"  # "none" or "auto"
    hwdec: str = "auto-safe"
    # Native window to draw the video in (set by the controller); None = own mpv window.
    wid: int | None = None
    # Or a widget mpv renders into through its render API (macOS): see ui/mpv_gl.py.
    render_host: Any = None
    volume: float | None = None  # None: mpv's default (100)
    # A YouTube trailer (`item` is then made by `trailer_request`): played through
    # yt-dlp, nothing is reported to the server.
    trailer_url: str | None = None
    # Started from the previous episode (« Épisode suivant »): an intro at the very start
    # of the episode is skipped without asking.
    skip_intro: bool = False


@dataclass
class TrackMenu:
    """Audio and subtitle choices of the playing file, with Jellyfin's labels."""

    audio: list[tuple[str, int]]
    subtitles: list[tuple[str, int | None]]  # « Aucun » first, see labels.subtitle_options
    audio_index: int | None = None  # selected Jellyfin stream indexes
    subtitle_index: int | None = None
    # Subtitles in other languages, grouped under « Autres langues… ».
    secondary: frozenset[int] = frozenset()


class TrackSwitch:
    """Maps a Jellyfin stream index to the mpv track to select (any thread)."""

    def __init__(
        self, streams: list[dict[str, Any]], external: dict[str, int], state: PlaybackState
    ) -> None:
        self.streams = streams
        self.external = external
        self.state = state  # its `tracks` follow mpv's track-list

    def mpv_id(self, index: int) -> int | None:
        return mpv_track_id(self.streams, self.state.tracks, index, self.external)


class SubtitlePrefetch:
    """Loads the embedded text subtitles into mpv as local files, in the background.

    Selecting an embedded subtitle makes mpv re-read the file from the server, from 10 s
    before the current position (about 0.6 s, or more, before it shows). A local copy
    shows at once: `mpv_track_id` prefers it. Each copy is added to `external` (path ->
    Jellyfin Index) before mpv gets it, so that reports and the menu map it back. The
    files are deleted when playback ends.
    """

    def __init__(
        self,
        client: JellyfinClient,
        item_id: str,
        source_id: str,
        streams: list[dict[str, Any]],
        external: dict[str, int],
        handle: PlayerHandle,
        delay: float = SUBTITLE_PREFETCH_DELAY,
    ) -> None:
        self.client = client
        self.ids = (item_id, source_id)
        self.external = external
        self.handle = handle
        self.delay = delay
        self.wanted = [
            s for s in streams
            if s.get("Type") == "Subtitle"
            and not s.get("IsExternal")
            and s.get("IsTextSubtitleStream")
            and (s.get("Codec") or "").lower() in SUBTITLE_FORMATS
        ]
        self.loaded: list[str] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.wanted and self._thread is None:
            self._thread = threading.Thread(
                target=self._run, name="jellyplayer-subtitles", daemon=True
            )
            self._thread.start()

    def stop(self) -> None:
        """Playback ended: give up and delete the files (without waiting for a download)."""
        self._stop.set()

    def _run(self) -> None:
        if self._stop.wait(self.delay):
            return
        folder = Path(tempfile.mkdtemp(prefix="jellyplayer-subs-"))
        try:
            for s in self.wanted:
                if self._stop.is_set():
                    return
                ext = SUBTITLE_FORMATS[(s.get("Codec") or "").lower()]
                path = str(folder / f"{s['Index']}.{ext}")
                try:
                    Path(path).write_bytes(self.client.subtitle(*self.ids, s))
                except (JellyfinError, OSError) as e:
                    log.info("Sous-titre #%s non préchargé : %s", s.get("Index"), e)
                    continue
                self.external[path] = int(s["Index"])
                if self._stop.is_set():
                    return
                self.handle.command(
                    "sub-add", path, "auto", s.get("DisplayTitle") or "", s.get("Language") or ""
                )
                self.loaded.append(path)
            log.info("%d sous-titres préchargés", len(self.loaded))
            self._stop.wait()  # mpv may read the files until playback ends
        finally:
            shutil.rmtree(folder, ignore_errors=True)


def find_zones(client: JellyfinClient, item: Item) -> list[Zone]:
    """An episode's intro / recap (to skip) and end credits (next episode), if known."""
    if item.get("Type") != "Episode":
        return []
    item_id = item["Id"]
    try:
        full = client.item(item_id)
    except JellyfinError as e:
        log.info("Chapitres indisponibles : %s", e)
        return []
    try:
        segments = client.media_segments(item_id, ["Intro", "Recap", "Outro"])
    except JellyfinError as e:  # no segments on this server: chapters only
        log.debug("Segments indisponibles : %s", e)
        segments = []
    duration = ticks_to_seconds(full.get("RunTimeTicks") or item.get("RunTimeTicks"))
    return episode_zones(duration, chapters=full.get("Chapters"), segments=segments)


def series_tracks(client: JellyfinClient, item: Item) -> dict[str, Any]:
    """Tracks chosen by hand for the series of `item`; nothing for a film or without an answer."""
    if item.get("Type") != "Episode" or not item.get("SeriesId"):
        return {}
    try:
        return client.series_tracks(item["SeriesId"])
    except (JellyfinError, ValueError) as e:  # playback goes on without them
        log.info("Pistes de la série inconnues : %s", e)
        return {}


def keep_tracks(client: JellyfinClient, item: Item, changes: dict[str, Any]) -> None:
    """The next episodes, on every device, start with the tracks chosen in this one."""
    if not changes or item.get("Type") != "Episode" or not item.get("SeriesId"):
        return
    try:
        client.keep_series_tracks(item["SeriesId"], changes)
    except (JellyfinError, ValueError) as e:
        log.warning("Pistes de la série non retenues : %s", e)


def run_playback(
    client: JellyfinClient,
    req: PlayRequest,
    handle: PlayerHandle | None = None,
    play: Callable[..., PlaybackState] = player.play,
    on_fullscreen: Callable[[bool], None] | None = None,
    on_zone: Callable[[Zone | None], None] | None = None,
    on_property: Callable[[str, Any], None] | None = None,
    on_tracks: Callable[[TrackMenu, TrackSwitch], None] | None = None,
) -> PlaybackState:
    """Blocking: play `req` in mpv and report to the server. Runs in a worker thread.

    `on_zone(zone)` (mpv's thread) when an episode enters its intro, recap or end
    credits, `on_zone(None)` when it leaves them. `on_property` (mpv's thread): live
    position, pause, volume… for the app's own controls, which replace mpv's (embedded
    playback only). `on_tracks(menu, switch)` (this thread) when the file is loaded and
    whenever the audio or subtitle track changes.
    """
    if req.trailer_url:
        return run_trailer(req, handle, play, on_fullscreen, on_property)
    item_id = req.item["Id"]
    if req.kept is None:
        req.kept = series_tracks(client, req.item)
    info = client.playback_info(item_id)
    src = info.source(req.media_source_id)
    source_id = src["Id"]
    streams: list[dict[str, Any]] = src.get("MediaStreams") or []
    audio_index, subtitle_index = req.audio_index, req.subtitle_index
    if req.auto_tracks:
        audio_index, subtitle_index = choose_streams(streams, req.lang, req.subtitles, req.kept)
    changes: dict[str, Any] = {}

    def by_hand(kind: str, index: int | None) -> None:
        if kind == "subtitle":
            changes[kind] = subtitle_memo(streams, index)
        else:
            changes[kind] = memo(streams, index)
        req.kept = {**(req.kept or {}), kind: changes[kind]}

    for kind, index in (("audio", audio_index), ("subtitle", subtitle_index)):
        if kind in req.picked:
            by_hand(kind, index)

    external_subs: list[ExternalSub] = []
    external: dict[str, int] = {}
    for s in streams:
        if s.get("Type") == "Subtitle" and s.get("IsExternal"):
            url = client.subtitle_url(item_id, source_id, s)
            external[url] = int(s["Index"])
            external_subs.append(
                ExternalSub(url, s.get("DisplayTitle") or "", s.get("Language") or "")
            )

    def on_loaded(mpv_player: Any) -> None:
        player.apply_tracks(
            mpv_player,
            streams,
            external_subs=external_subs,
            external=external,
            audio_index=audio_index,
            subtitle_index=subtitle_index,
        )

    zones = find_zones(client, req.item) if on_zone is not None else []
    for z in zones:
        log.info("Zone %s : %.0f → %.0f s", z.kind, z.start, z.end)

    reporter = player.Reporter(client, item_id, source_id, info.play_session_id, streams, external)
    prefetch = (
        SubtitlePrefetch(client, item_id, source_id, streams, external, handle)
        if handle is not None
        else None
    )
    state = PlaybackState(position=req.start)
    shown: tuple[int | None, int | None] = (None, None)  # audio and subtitle, as last seen
    leaving: int | None = None  # the subtitle mpv still shows after we asked for another one
    following = False

    def follow_audio(switch: TrackSwitch, audio: int, subtitle: int | None) -> int | None:
        """Another audio: the subtitles that go with it, in the language chosen by hand if any."""
        nonlocal leaving, following
        wanted = subtitle_for(streams, audio, req.subtitles, req.kept)
        sid = switch.mpv_id(wanted) if wanted is not None else "no"
        if handle is None or wanted == subtitle or sid is None:
            return subtitle
        leaving, following = subtitle, True
        handle.command("set", "sid", str(sid))
        return wanted

    def on_event(event: Event, st: PlaybackState) -> None:
        nonlocal shown, following
        reporter(event, st)
        if event is Event.LOADED and prefetch is not None:
            prefetch.start()
        if event not in (Event.LOADED, Event.TRACK):
            return
        audio = selected_jellyfin_index(streams, st.tracks, "audio", external)
        subtitle = selected_jellyfin_index(streams, st.tracks, "sub", external)
        switch = TrackSwitch(streams, external, st)
        if following:
            if subtitle == leaving:  # mpv has not changed it yet
                subtitle = shown[1]
            else:
                following = False
        if event is Event.TRACK and audio is not None:  # from our menu or mpv's own keys
            if subtitle != shown[1]:
                by_hand("subtitle", subtitle)
            if audio != shown[0]:
                by_hand("audio", audio)
                subtitle = follow_audio(switch, audio, subtitle)
        shown = (audio, subtitle)
        if on_tracks is not None:
            on_tracks(
                TrackMenu(
                    audio_options(src),
                    subtitle_options(src),
                    audio,
                    subtitle,
                    frozenset(secondary_subtitles(src)),
                ),
                switch,
            )

    embedded = req.wid is not None or req.render_host is not None
    own_controls = embedded and on_property is not None
    try:
        state = play(
            client.stream_url(item_id, source_id),
            [client.mpv_auth_header()],
            title=playback_title(req.item),
            start=req.start,
            fullscreen=bool(req.fullscreen),
            hwdec=req.hwdec,
            on_event=on_event,
            on_loaded=on_loaded,
            handle=handle,
            wid=req.wid,
            render_host=req.render_host,
            on_fullscreen=on_fullscreen,
            zones=zones,
            on_zone=on_zone if zones else None,
            on_property=on_property if own_controls else None,
            osc=not own_controls,
            volume=req.volume,
        )
    finally:
        if prefetch is not None:
            prefetch.stop()
        reporter.stop(reporter.last_state or state)
        keep_tracks(client, req.item, changes)
    return state


def trailer_request(item: Item, name: str, url: str) -> PlayRequest:
    """PlayRequest for a trailer of `item` (a movie or a series)."""
    title = f"Bande-annonce — {item.get('Name') or name}"
    trailer = {"Id": item.get("Id"), "Type": "Trailer", "Name": title, "TrailerUrl": url}
    return PlayRequest(item=trailer, trailer_url=url)


def ytdl_path() -> Path:
    """yt-dlp next to libmpv (vendor/), else the one installed on the system (macOS, Linux)."""
    exe = vendor_dir() / yt_dlp_name()
    if exe.is_file():
        return exe
    found = shutil.which("yt-dlp")
    return Path(found) if found else exe


def run_trailer(
    req: PlayRequest,
    handle: PlayerHandle | None,
    play: Callable[..., PlaybackState],
    on_fullscreen: Callable[[bool], None] | None,
    on_property: Callable[[str, Any], None] | None,
) -> PlaybackState:
    """Blocking: a YouTube trailer in mpv. No Jellyfin call at all, and no auth header
    (it would send the token to YouTube)."""
    exe = ytdl_path()
    if not exe.is_file():
        raise TrailerError(f"yt-dlp est absent ({exe}).")
    embedded = req.wid is not None or req.render_host is not None
    own_controls = embedded and on_property is not None
    state = play(
        req.trailer_url,
        [],
        title=playback_title(req.item),
        fullscreen=bool(req.fullscreen),
        hwdec=req.hwdec,
        handle=handle,
        wid=req.wid,
        render_host=req.render_host,
        on_fullscreen=on_fullscreen,
        on_property=on_property if own_controls else None,
        osc=not own_controls,
        volume=req.volume,
        ytdl_path=str(exe),
    )
    if state.error:
        raise TrailerError(f"Bande-annonce indisponible ({state.error}).")
    return state


class TrailerError(Exception):
    """A trailer could not be played (yt-dlp missing, video removed…)."""


class PlaybackController(QObject):
    started = Signal(object)  # item
    finished = Signal(object, object)  # item, PlaybackState
    failed = Signal(object, str)  # item, message
    fullscreen_changed = Signal(bool)  # mpv asked for (or left) fullscreen
    credits_reached = Signal(object)  # item: an episode's end credits are playing
    skip_available = Signal(object)  # Zone (intro, recap) playing now, or None
    property_changed = Signal(str, object)  # live mpv property (time-pos, pause, volume…)
    tracks_changed = Signal(object)  # TrackMenu

    _done = Signal(object, object)
    _error = Signal(object, str)

    def __init__(
        self,
        client: JellyfinClient,
        play: Callable[..., PlaybackState] = player.play,
    ) -> None:
        super().__init__()
        self._client = client
        self._play = play
        self._thread: threading.Thread | None = None
        self._handle: PlayerHandle | None = None
        self._request: PlayRequest | None = None  # the last one, kept once it is over
        self.current: Item | None = None
        self._switch: TrackSwitch | None = None
        # Returns the native window id to embed the video in (UI thread), or None.
        # Native window id (int) or render host (ui/mpv_gl.py) for the video.
        self.video_target: Callable[[], Any] | None = None
        self._done.connect(self._on_done)
        self._error.connect(self._on_error)

    @property
    def is_playing(self) -> bool:
        return self._thread is not None

    @property
    def kept(self) -> dict[str, Any] | None:
        """Tracks chosen by hand for the series played last, for its next episode."""
        return self._request.kept if self._request is not None else None

    def play(self, req: PlayRequest) -> bool:
        """Start playback; False if something is already playing."""
        if self._thread is not None:
            return False
        if self.video_target is not None:
            target = self.video_target()
            if isinstance(target, int):
                req.wid = target
            else:
                req.render_host = target
        self._handle = PlayerHandle()
        self._request = req
        self.current = req.item
        self._thread = threading.Thread(
            target=self._run, args=(req, self._handle), name="jellyplayer-mpv"
        )
        self._thread.start()
        self.started.emit(req.item)
        return True

    def _run(self, req: PlayRequest, handle: PlayerHandle) -> None:
        try:
            state = run_playback(
                self._client,
                req,
                handle,
                self._play,
                on_fullscreen=self.fullscreen_changed.emit,
                on_zone=lambda zone: self._on_zone(req, zone),
                on_property=self.property_changed.emit,
                on_tracks=self._on_tracks,
            )
        except Exception as e:
            log.warning("Lecture impossible : %s", e)
            self._error.emit(req.item, str(e))
            return
        if state.error:
            self._error.emit(req.item, f"mpv : {state.error}")
            return
        self._done.emit(req.item, state)

    def _on_zone(self, req: PlayRequest, zone: Zone | None) -> None:
        """mpv's thread: entering or leaving a zone."""
        item = req.item
        if (
            zone is not None
            and zone.kind is ZoneKind.INTRO
            and req.skip_intro
            and req.start == 0
            and zone.start <= INTRO_AT_START
        ):
            req.skip_intro = False  # once: a later seek back into the intro stays free
            self.skip(zone)
            return
        if zone is not None and zone.kind is ZoneKind.CREDITS:
            self.skip_available.emit(None)
            self.credits_reached.emit(item)
        else:
            self.skip_available.emit(zone)

    def _on_tracks(self, menu: TrackMenu, switch: TrackSwitch) -> None:
        self._switch = switch
        self.tracks_changed.emit(menu)

    # -- commands for the app's player controls (UI thread, never wait) ---------------------

    def toggle_pause(self) -> None:
        self.send_command("cycle", "pause")

    def seek_relative(self, seconds: float) -> None:
        self.send_command("seek", f"{seconds:+.3f}", "relative+exact")

    def seek_to(self, seconds: float, *, exact: bool = True) -> None:
        flags = "absolute+exact" if exact else "absolute+keyframes"  # keyframes: fast, drag
        self.send_command("seek", f"{max(0.0, seconds):.3f}", flags)

    def set_volume(self, volume: float) -> None:
        self.send_command("set", "volume", f"{volume:g}")

    def toggle_mute(self) -> None:
        self.send_command("cycle", "mute")

    def set_speed(self, speed: float) -> None:
        self.send_command("set", "speed", f"{speed:g}")

    def pause(self) -> None:
        self.send_command("set", "pause", "yes")

    def show_text(self, text: str, seconds: float = 6.0) -> None:
        self.send_command("show-text", text, str(int(seconds * 1000)))

    def toggle_fullscreen(self) -> None:
        self.send_command("cycle", "fullscreen")  # mpv's `fullscreen` property, Qt follows

    def select_audio(self, index: int) -> None:
        switch = self._switch
        mpv_id = switch.mpv_id(index) if switch is not None else None
        if mpv_id is not None:
            self.send_command("set", "aid", str(mpv_id))

    def select_subtitle(self, index: int | None) -> None:
        if index is None:
            self.send_command("set", "sid", "no")
            return
        switch = self._switch
        mpv_id = switch.mpv_id(index) if switch is not None else None
        if mpv_id is not None:
            self.send_command("set", "sid", str(mpv_id))

    def skip(self, zone: Zone) -> None:
        """Jump to the end of `zone` (« Passer le générique »)."""
        self.send_command("seek", f"{zone.end:.3f}", "absolute")

    def _finish(self) -> None:
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        self._thread = None
        self._handle = None
        self._switch = None
        self.current = None

    @Slot(object, object)
    def _on_done(self, item: Item, state: PlaybackState) -> None:
        self._finish()
        self.finished.emit(item, state)

    @Slot(object, str)
    def _on_error(self, item: Item, message: str) -> None:
        self._finish()
        self.failed.emit(item, message)

    def send_command(self, *args: str) -> None:
        """Input for the running mpv (keys, mouse, jumps), from any thread, without waiting."""
        if self._handle is not None:
            self._handle.command(*args)

    def request_stop(self) -> None:
        """Close mpv without waiting: `finished` follows once the final report is sent."""
        if self._handle is not None:
            self._handle.stop()

    def stop(self, wait: float = 5.0) -> None:
        """Close mpv (if open) and wait for the final report. Used when the app quits."""
        thread, handle = self._thread, self._handle
        if thread is None or handle is None:
            return
        handle.stop()
        thread.join(timeout=wait)
