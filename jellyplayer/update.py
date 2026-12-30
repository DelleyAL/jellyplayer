"""« Mettre à jour » of the Windows app: the releases on GitHub (same rules as web/js/update.js).

A release has the build number at the end of its tag (v0.5.146). Every change of `main` gives a
beta (a GitHub pre-release); the stable ones are betas promoted later, with the same files.

A running program cannot replace its own files. The new version is unpacked next to the logs,
then started from there with INSTALL_FLAG: it waits until the old one is closed, takes its
place and opens it.
"""

from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from jellyplayer import BUILD, paths

log = logging.getLogger(__name__)

RELEASES = "https://api.github.com/repos/DelleyAL/jellyplayer/releases"
ASSET = "JellyPlayer-windows-x64.zip"
EXE = "JellyPlayer.exe"
PARTS = ("_internal", EXE)  # what the app is made of; _internal cannot move while it runs
INSTALL_FLAG = "--install-update"
CLOSE_SECONDS = 60
OLD = ".old"


class UpdateError(Exception):
    """What went wrong, in words for the user."""


@dataclass(frozen=True)
class Update:
    version: str
    build: int
    beta: bool
    notes: str
    url: str
    sha256: str
    size: int


def supported() -> bool:
    return paths.is_frozen() and paths.IS_WINDOWS


def staging_dir() -> Path:
    return paths.log_dir().parent / "update"


# -- looking ----------------------------------------------------------------------------


def read_release(release: dict[str, Any]) -> Update | None:
    """A published release that has the Windows app and its checksum, or None."""
    tag = re.fullmatch(r"v(\d+\.\d+\.(\d+))", str(release.get("tag_name")))
    if not tag or release.get("draft"):
        return None
    for asset in release.get("assets") or []:
        digest = re.fullmatch(r"sha256:([0-9a-f]{64})", str(asset.get("digest")))
        if asset.get("name") == ASSET and digest:
            return Update(
                version=tag[1], build=int(tag[2]), beta=bool(release.get("prerelease")),
                notes=str(release.get("body") or "").strip(),
                url=str(asset["browser_download_url"]), sha256=digest[1],
                size=int(asset.get("size") or 0),
            )
    return None


def find(beta: bool, current: int = BUILD) -> Update | None:
    """The newest version of the channel when it is newer than this one."""
    url = f"{RELEASES}?per_page=10" if beta else f"{RELEASES}/latest"
    r = httpx.get(url, timeout=10, headers={"Accept": "application/vnd.github+json"})
    if r.status_code == 404:  # no stable version yet
        return None
    r.raise_for_status()
    releases = r.json() if beta else [r.json()]
    found = [u for u in map(read_release, releases) if u and u.build > current]
    return max(found, key=lambda u: u.build, default=None)


# -- downloading --------------------------------------------------------------------------


def check_writable(folder: Path) -> None:
    try:
        with tempfile.TemporaryFile(dir=folder):
            pass
    except OSError as e:
        raise UpdateError(
            f"Windows ne laisse pas écrire dans « {folder} ». "
            "Déplace le dossier de JellyPlayer ailleurs, par exemple dans Documents."
        ) from e


def download(
    update: Update, folder: Path, progress: Callable[[int], bool | None] | None = None
) -> Path:
    """Downloads, checks and unpacks the version. Returns the folder of the new app.
    `progress` gets a percentage and stops everything by returning False."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / ASSET
    digest, done = hashlib.sha256(), 0
    try:
        with (
            httpx.stream("GET", update.url, follow_redirects=True, timeout=30) as r,
            archive.open("wb") as out,
        ):
            r.raise_for_status()
            for chunk in r.iter_bytes(256 * 1024):
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                percent = min(100, done * 100 // update.size) if update.size else 0
                if progress and progress(percent) is False:
                    raise UpdateError("Mise à jour annulée.")
    except httpx.HTTPError as e:
        raise UpdateError("Le téléchargement n'a pas marché. Réessaie dans un moment.") from e
    if digest.hexdigest() != update.sha256:
        raise UpdateError("Le fichier reçu est abîmé. Réessaie dans un moment.")
    with zipfile.ZipFile(archive) as z:
        z.extractall(folder)
    archive.unlink()
    new = folder / "JellyPlayer"
    if not all((new / part).exists() for part in PARTS):
        raise UpdateError("Cette version est incomplète.")
    return new


# -- installing -----------------------------------------------------------------------------


def start(exe: Path, *args: str) -> None:
    """Starts another copy of the app, which must not use the files of this one."""
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    here = str(paths.bundle_dir()).lower()
    env["PATH"] = os.pathsep.join(
        p for p in env.get("PATH", "").split(os.pathsep) if not p.lower().startswith(here)
    )
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetDllDirectoryW(None)  # inherited otherwise
    subprocess.Popen([str(exe), *args], cwd=exe.parent, env=env, close_fds=True)


def hand_over(new: Path) -> None:
    """Starts the new version, which takes the place of this one once it is closed."""
    start(new / EXE, INSTALL_FLAG, str(Path(sys.executable).parent))


def install(new: Path, target: Path, wait: float = CLOSE_SECONDS) -> None:
    """Puts the files of `new` in `target`; on a failure the old version is back."""
    moved: list[str] = []
    deadline = time.monotonic() + wait
    try:
        for part in PARTS:
            old = target / (part + OLD)
            _remove(old)
            while (target / part).exists():
                try:
                    (target / part).rename(old)
                    moved.append(part)
                except PermissionError:  # still open
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(0.3)
        shutil.copytree(new / "_internal", target / "_internal")
        shutil.copy2(new / EXE, target / EXE)
    except OSError:
        for part in moved:
            _remove(target / part)
            (target / (part + OLD)).rename(target / part)
        raise


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def run_installer(target: Path) -> int:
    """The new version, started from its download folder by `hand_over`."""
    code = 0
    try:
        install(Path(sys.executable).parent, target)
        log.info("Mise à jour installée dans %s", target)
    except OSError as e:
        log.error("Mise à jour non installée : %s", e)
        code = 1
    start(target / EXE)  # the new version, or the old one after a failure
    return code


def clean() -> None:
    """At the next start: what the update left behind."""
    leftovers = [Path(sys.executable).parent / (part + OLD) for part in PARTS]
    for path in (*leftovers, staging_dir()):
        try:
            _remove(path)
        except OSError:
            pass  # still used by the installer: next time
