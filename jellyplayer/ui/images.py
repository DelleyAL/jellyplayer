"""Poster / thumbnail loading with a disk cache (%LOCALAPPDATA%\\JellyPlayer\\cache) and a
small in-memory LRU. Downloads run in the image thread pool; `loaded(key)` tells views to
repaint."""

from __future__ import annotations

import logging
import os
import re
import tempfile
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from platformdirs import user_cache_dir
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage, QPixmap

from jellyplayer.config import APP_NAME
from jellyplayer.ui import workers

log = logging.getLogger(__name__)

Item = dict[str, Any]
DISK_LIMIT = 500 * 1024**2
TMDB = "Tmdb"  # image type of the pictures of Seerr: `item_id` is their path there
_UNSAFE = re.compile(r"[^A-Za-z0-9_-]")


def default_cache_dir() -> Path:
    # Windows: %LOCALAPPDATA%\JellyPlayer\cache
    return Path(user_cache_dir(APP_NAME, appauthor=False, opinion=False)) / "cache"


@dataclass(frozen=True)
class ImageRef:
    item_id: str
    image_type: str
    tag: str
    max_width: int | None = None
    max_height: int | None = None

    @property
    def key(self) -> str:
        size = f"w{self.max_width}" if self.max_width else f"h{self.max_height}"
        raw = f"{self.item_id}_{self.image_type}_{self.tag}_{size}"
        return _UNSAFE.sub("", raw)


def _tag(item: Item, image_type: str) -> str | None:
    return (item.get("ImageTags") or {}).get(image_type)


def poster_ref(item: Item, max_height: int) -> ImageRef | None:
    """2:3 poster: the item's own Primary, or its series' poster for episodes/seasons."""
    if item.get("Type") == "Request":
        path = item.get("Poster")
        width = 342 if max_height <= 513 else 500  # two of the sizes of TMDB
        return ImageRef(path, TMDB, "", max_width=width) if path else None
    own = _tag(item, "Primary")
    series_tag = item.get("SeriesPrimaryImageTag")
    if item.get("Type") == "Episode" and item.get("SeriesId") and series_tag:
        return ImageRef(item["SeriesId"], "Primary", series_tag, max_height=max_height)
    if own:
        return ImageRef(item["Id"], "Primary", own, max_height=max_height)
    if item.get("SeriesId") and series_tag:
        return ImageRef(item["SeriesId"], "Primary", series_tag, max_height=max_height)
    return None


def thumb_ref(item: Item, max_width: int) -> ImageRef | None:
    """16:9 thumbnail: episode still, else Thumb, else backdrop, else poster (cropped)."""
    if item.get("Type") == "Episode" and _tag(item, "Primary"):
        return ImageRef(item["Id"], "Primary", _tag(item, "Primary") or "", max_width=max_width)
    if _tag(item, "Thumb"):
        return ImageRef(item["Id"], "Thumb", _tag(item, "Thumb") or "", max_width=max_width)
    if item.get("ParentThumbItemId") and item.get("ParentThumbImageTag"):
        return ImageRef(
            item["ParentThumbItemId"], "Thumb", item["ParentThumbImageTag"], max_width=max_width
        )
    backdrop = backdrop_ref(item, max_width)
    if backdrop:
        return backdrop
    if _tag(item, "Primary"):
        return ImageRef(item["Id"], "Primary", _tag(item, "Primary") or "", max_width=max_width)
    return None


def backdrop_ref(item: Item, max_width: int) -> ImageRef | None:
    tags = item.get("BackdropImageTags") or []
    if tags:
        return ImageRef(item["Id"], "Backdrop", tags[0], max_width=max_width)
    parent_tags = item.get("ParentBackdropImageTags") or []
    if item.get("ParentBackdropItemId") and parent_tags:
        return ImageRef(
            item["ParentBackdropItemId"], "Backdrop", parent_tags[0], max_width=max_width
        )
    return None


class ImageCache(QObject):
    loaded = Signal(str)  # ImageRef.key

    def __init__(
        self,
        fetch: Callable[[ImageRef], bytes],
        cache_dir: Path | None = None,
        *,
        max_items: int = 400,
    ) -> None:
        super().__init__()
        self._fetch = fetch
        self.cache_dir = cache_dir or default_cache_dir()
        self._max_items = max_items
        self._memory: OrderedDict[str, QPixmap] = OrderedDict()
        self._loading: set[str] = set()
        self._failed: set[str] = set()

    def get(self, ref: ImageRef | None) -> QPixmap | None:
        """Pixmap if available now; otherwise start loading it and return None."""
        if ref is None:
            return None
        key = ref.key
        pix = self._memory.get(key)
        if pix is not None:
            self._memory.move_to_end(key)
            return pix
        if key not in self._loading and key not in self._failed:
            self._loading.add(key)
            workers.run(
                lambda: self._load(ref),
                lambda img: self._on_loaded(key, img),
                lambda e: self._on_failed(key, e),
                owner=self,
                pool=workers.image_pool(),
            )
        return None

    # -- worker thread ---------------------------------------------------------------

    def _load(self, ref: ImageRef) -> QImage:
        path = self.cache_dir / f"{ref.key}.img"
        data: bytes | None = None
        if path.exists():
            try:
                data = path.read_bytes()
                os.utime(path)  # keep recently used files when pruning
            except OSError:
                data = None
        if data is None:
            data = self._fetch(ref)
            self._write(path, data)
        img = QImage()
        if not img.loadFromData(data):
            path.unlink(missing_ok=True)
            raise ValueError(f"image illisible : {ref.key}")
        return img

    def _write(self, path: Path, data: bytes) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        except OSError as e:
            log.debug("Cache image non écrit : %s", e)

    # -- UI thread ----------------------------------------------------------------------

    def _on_loaded(self, key: str, img: QImage) -> None:
        self._loading.discard(key)
        self._memory[key] = QPixmap.fromImage(img)
        while len(self._memory) > self._max_items:
            self._memory.popitem(last=False)
        self.loaded.emit(key)

    def _on_failed(self, key: str, exc: Exception) -> None:
        self._loading.discard(key)
        self._failed.add(key)
        log.debug("Image non chargée (%s) : %s", key, exc)

    def prune_async(self, max_bytes: int = DISK_LIMIT) -> None:
        workers.run(lambda: prune(self.cache_dir, max_bytes), owner=self, pool=workers.image_pool())


def prune(cache_dir: Path, max_bytes: int) -> int:
    """Delete the least recently used files until the cache fits in `max_bytes`.
    Returns the number of files removed."""
    if not cache_dir.is_dir():
        return 0
    files = []
    for p in cache_dir.iterdir():
        if p.is_file():
            st = p.stat()
            if p.suffix == ".tmp" and st.st_mtime < time.time() - 3600:
                p.unlink(missing_ok=True)
                continue
            files.append((st.st_mtime, st.st_size, p))
    total = sum(size for _, size, _ in files)
    removed = 0
    for _, size, p in sorted(files):
        if total <= max_bytes:
            break
        p.unlink(missing_ok=True)
        total -= size
        removed += 1
    return removed
