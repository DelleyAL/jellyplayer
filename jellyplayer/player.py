"""libmpv wrapper (phase 1: blocking playback in mpv's own window).

python-mpv callbacks run in mpv's event thread: here they only update plain state
guarded by threading primitives. Qt integration (Signals) comes in phase 3.
"""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

_mpv: ModuleType | None = None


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


@dataclass
class PlaybackResult:
    position: float = 0.0
    duration: float | None = None
    reached_end: bool = False
    tracks: list[dict[str, Any]] = field(default_factory=list)


def play(
    url: str,
    http_headers: list[str],
    *,
    title: str | None = None,
    start: float | None = None,
    fullscreen: bool = False,
    on_loaded: Callable[[list[dict[str, Any]]], None] | None = None,
) -> PlaybackResult:
    """Play `url` in a new mpv window and block until it is closed or the file ends.

    `on_loaded(track_list)` is called from the caller's thread once the file is loaded.
    """
    mpv = load_mpv()
    for h in http_headers:
        if "," in h:
            raise ValueError("http-header-fields est séparé par des virgules")

    result = PlaybackResult()
    loaded = threading.Event()
    done = threading.Event()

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
            result.position = value

    @player.property_observer("duration")
    def _on_duration(_name: str, value: float | None) -> None:
        if value is not None:
            result.duration = value

    @player.event_callback("file-loaded")
    def _on_file_loaded(_event: Any) -> None:
        loaded.set()

    @player.event_callback("end-file")
    def _on_end_file(event: Any) -> None:
        if event.data.reason == mpv.MpvEventEndFile.EOF:
            result.reached_end = True
        done.set()

    @player.event_callback("shutdown")
    def _on_shutdown(_event: Any) -> None:
        done.set()

    try:
        player.play(url)
        while not done.is_set():
            if loaded.wait(0.2):
                loaded.clear()
                result.tracks = list(player.track_list or [])
                if on_loaded:
                    on_loaded(result.tracks)
    finally:
        player.terminate()

    if result.reached_end and result.duration:
        result.position = result.duration
    return result
