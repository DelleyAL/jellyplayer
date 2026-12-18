"""Everything a logged-in UI needs: config, API client, image cache, playback."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from jellyplayer import config
from jellyplayer.api import AuthError, JellyfinClient
from jellyplayer.ui import workers
from jellyplayer.ui.images import ImageCache, ImageRef
from jellyplayer.ui.playback import PlaybackController, PlayRequest

log = logging.getLogger(__name__)


class Session(QObject):
    auth_failed = Signal(str)  # token refused: back to the login screen
    item_changed = Signal(str)  # an item's user data changed (played, position)
    prefs_changed = Signal()  # Réglages saved

    def __init__(
        self,
        cfg: config.Config,
        client: JellyfinClient,
        *,
        cache_dir: Path | None = None,
        playback: PlaybackController | None = None,
    ) -> None:
        super().__init__()
        self.cfg = cfg
        self.client = client
        self.images = ImageCache(self._fetch_image, cache_dir)
        self.playback = playback or PlaybackController(client)
        self._closed = False
        # The volume set in the player is kept for the next playback.
        self._volume: float | None = None
        self.playback.property_changed.connect(self._on_property)
        self.playback.finished.connect(self._save_volume)
        self.playback.failed.connect(self._save_volume)

    def _fetch_image(self, ref: ImageRef) -> bytes:
        url = self.client.image_url(
            ref.item_id,
            ref.image_type,
            tag=ref.tag,
            max_width=ref.max_width,
            max_height=ref.max_height,
        )
        return self.client.get_bytes(url)

    def run(
        self,
        fn: Callable[[], Any],
        on_done: Callable[[Any], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        *,
        owner: QObject | None = None,
    ) -> None:
        """workers.run, plus: an AuthError anywhere sends the user back to login."""

        def error(exc: Exception) -> None:
            if isinstance(exc, AuthError) and not self._closed:
                self.auth_failed.emit(str(exc))
            if on_error is not None:
                on_error(exc)
            elif not isinstance(exc, AuthError):
                log.warning("%s", exc)

        workers.run(fn, on_done, error, owner=owner)

    def play(self, req: PlayRequest) -> bool:
        """Start playback with the user's preferences; False if one is already running."""
        prefs = self.cfg.prefs
        req.lang = "vf" if prefs.get("lang") == "vf" else "vo"
        req.subtitles = "auto" if prefs.get("subtitles") == "auto" else "none"
        req.hwdec = str(prefs.get("hwdec") or "auto-safe")
        volume = prefs.get("volume")
        if isinstance(volume, (int, float)):
            req.volume = float(volume)
        if req.fullscreen is None:
            req.fullscreen = bool(prefs.get("fullscreen"))
        return self.playback.play(req)

    def _on_property(self, name: str, value: object) -> None:
        if name == "volume" and isinstance(value, (int, float)):
            self._volume = float(value)

    def _save_volume(self, *_args: object) -> None:
        volume, self._volume = self._volume, None
        if volume is not None and volume != self.cfg.prefs.get("volume"):
            self.cfg.prefs["volume"] = round(volume, 1)
            try:
                self.cfg.save()
            except OSError as e:
                log.warning("Volume non enregistré : %s", e)

    def close(self) -> None:
        self._closed = True
        self.playback.stop()
