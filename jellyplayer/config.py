"""Persistent configuration: %APPDATA%\\JellyPlayer\\config.json.

Stores the server URL, user id, access token, a stable device id and user preferences.
The password is never stored.

Several people can use the PC: a profile is a Jellyfin account that signed in here (same
rules as web/js/profiles.js). The values of the person watching stay at the top level, where
they were before profiles existed; `profiles` holds everybody, that person included.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import uuid
from copy import deepcopy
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
    "seerr": "",  # address of Seerr, for the requests; empty: no « Demandes »
    "beta": False,  # also offer the beta versions as updates
    "home": [],  # home page rows, in order: [{"id": "resume", "on": true}, …]
    "autoplay_next": True,  # offer the next episode with a countdown
}

# What belongs to a person; the rest (theme, decoding, full screen, volume, beta) is the PC's.
PROFILE_PREFS = ("lang", "subtitles", "home", "autoplay_next")
IDENTITY = ("user_id", "user_name", "token", "server_url", "device_id", "image",
            "seerr_session")
PROFILE_COLORS = (
    "#1e88c9", "#d9534f", "#3a9d5d", "#8e5bd0", "#d98a1f", "#c2478f", "#2aa3a3", "#6b7785",
)


def config_path() -> Path:
    return Path(user_config_dir(APP_NAME, appauthor=False, roaming=True)) / "config.json"


@dataclass
class Config:
    server_url: str = ""
    user_id: str = ""
    token: str = ""
    device_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    prefs: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_PREFS))
    user_name: str = ""
    image: str = ""  # tag of the person's picture on the server
    seerr_session: str = ""  # as private as the token
    profiles: list[dict[str, Any]] = field(default_factory=list)

    def __repr__(self) -> str:
        token = "***" if self.token else ""
        return (
            f"Config(server_url={self.server_url!r}, user_id={self.user_id!r}, "
            f"token={token!r}, device_id={self.device_id!r}, prefs={self.prefs!r}, "
            f"profiles={len(self.profiles)})"
        )

    @property
    def is_logged_in(self) -> bool:
        return bool(self.server_url and self.user_id and self.token)

    # -- profiles ---------------------------------------------------------------------

    @property
    def several(self) -> bool:
        return len(self.profiles) > 1

    def profile(self, user_id: str) -> dict[str, Any] | None:
        return next((p for p in self.profiles if p["user_id"] == user_id), None)

    def color_of(self, user_id: str) -> str:
        ids = [p["user_id"] for p in self.profiles]
        return PROFILE_COLORS[(ids.index(user_id) if user_id in ids else 0) % len(PROFILE_COLORS)]

    def remember(self) -> None:
        """Write the current person's values into the list."""
        if not self.user_id or not self.server_url:
            return
        mine: dict[str, Any] = {k: getattr(self, k) for k in IDENTITY}
        mine["prefs"] = {k: deepcopy(self.prefs[k]) for k in PROFILE_PREFS if k in self.prefs}
        for i, p in enumerate(self.profiles):
            if p["user_id"] == self.user_id:
                self.profiles[i] = mine
                return
        self.profiles.append(mine)

    def _become(self, who: dict[str, Any], prefs: dict[str, Any]) -> None:
        for k in IDENTITY:
            setattr(self, k, who.get(k) or "")
        own = {k: deepcopy(prefs.get(k, DEFAULT_PREFS[k])) for k in PROFILE_PREFS}
        self.prefs = {**self.prefs, **own}

    def pick(self, user_id: str) -> bool:
        """Another person watches from now on."""
        self.remember()
        who = self.profile(user_id)
        if who is None:
            return False
        self._become(who, who.get("prefs") or {})
        return True

    def signed_in(self, **who: str) -> dict[str, Any] | None:
        """Someone (IDENTITY values) has just signed in and is the one watching. Returns the
        session this replaces, to be closed on the server, or None."""
        self.remember()
        known = self.profile(who["user_id"])
        if known is not None:
            prefs = known.get("prefs") or {}
        else:  # the very first sign-in keeps the choices already made on this PC
            prefs = {} if self.profiles else self.prefs
        self._become(who, prefs)
        self.remember()
        if known is None or not known.get("token") or known["token"] == self.token:
            return None
        return known if known.get("device_id") != self.device_id else None

    def clear_auth(self) -> None:
        """The current person leaves this PC."""
        self.profiles = [p for p in self.profiles if p["user_id"] != self.user_id]
        self.user_id = self.token = self.image = self.seerr_session = ""

    def expire(self) -> None:
        """The server refuses the current session: the person stays, without a token."""
        self.token = ""
        self.remember()

    def device_id_for(self, user_name: str) -> str:
        """Two people never share a device id: some server versions close the first session."""
        if not self.profiles:
            return self.device_id
        name = user_name.strip().casefold()
        for p in self.profiles:
            if name and (p.get("user_name") or "").casefold() == name and p.get("device_id"):
                return p["device_id"]
        return uuid.uuid4().hex

    def save(self, path: Path | None = None) -> None:
        self.remember()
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
        profiles = [
            p for p in (data.get("profiles") or [])
            if isinstance(p, dict) and p.get("user_id") and p.get("server_url")
        ]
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
        user_name=data.get("user_name") or "",
        image=data.get("image") or "",
        seerr_session=data.get("seerr_session") or "",
        profiles=profiles,
    )
    cfg.remember()  # a file from before the profiles: its account is the first one
    if not data.get("device_id"):
        cfg.save(path)
    return cfg
