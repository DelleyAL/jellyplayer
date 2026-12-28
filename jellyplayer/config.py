"""Persistent configuration: %APPDATA%\\JellyPlayer\\config.json.

Stores the server URL, user id, access token, a stable device id and user preferences.
The password is never stored.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from platformdirs import user_config_dir

log = logging.getLogger(__name__)

APP_NAME = "JellyPlayer"

DEFAULT_PREFS: dict[str, Any] = {
    "lang": "vo",  # "vo": original audio; "vf": French audio
    "subtitles": "none",  # "none": no subtitles; "auto": forced in VF, full French in VO
    "fullscreen": False,  # start playback fullscreen
    "hwdec": "auto-safe",  # mpv hardware decoding
    "theme": "system",  # "system": follow Windows; "dark"; "light"
    "home": [],  # home page rows, in order: [{"id": "resume", "on": true}, …]
    "autoplay_next": True,  # offer the next episode with a countdown
}


def config_path() -> Path:
    return Path(user_config_dir(APP_NAME, appauthor=False, roaming=True)) / "config.json"


@dataclass
class Config:
    server_url: str = ""
    user_id: str = ""
    token: str = ""
    device_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    prefs: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_PREFS))

    def __repr__(self) -> str:
        token = "***" if self.token else ""
        return (
            f"Config(server_url={self.server_url!r}, user_id={self.user_id!r}, "
            f"token={token!r}, device_id={self.device_id!r}, prefs={self.prefs!r})"
        )

    @property
    def is_logged_in(self) -> bool:
        return bool(self.server_url and self.user_id and self.token)

    def clear_auth(self) -> None:
        self.user_id = ""
        self.token = ""

    def save(self, path: Path | None = None) -> None:
        path = path or config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".config-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(asdict(self), f, indent=2)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


def load(path: Path | None = None) -> Config:
    """Load the config, creating it (with a fresh stable device id) if missing."""
    path = path or config_path()
    if not path.exists():
        cfg = Config()
        cfg.save(path)
        return cfg
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        prefs = {**DEFAULT_PREFS, **(data.get("prefs") or {})}
    except (ValueError, AttributeError, TypeError):
        # Cut short (power failure) or edited by hand: start again rather than never opening.
        log.warning("Réglages illisibles, mis de côté : %s", path)
        os.replace(path, path.with_name(f"{path.stem}.damaged{path.suffix}"))
        return load(path)
    cfg = Config(
        server_url=data.get("server_url", ""),
        user_id=data.get("user_id", ""),
        token=data.get("token", ""),
        device_id=data.get("device_id") or uuid.uuid4().hex,
        prefs=prefs,
    )
    if not data.get("device_id"):
        cfg.save(path)
    return cfg
