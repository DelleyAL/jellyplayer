"""Puts the phone app on your own server, over SSH.

    python scripts/publish_home.py

The address and the folder come from scripts/home.local.json, personal and never committed
(.gitignore). Example:

    {"web": {"host": "<user>@<jellyfin server>", "site": "<folder served as the phone app>"}}

The app goes in <site>/app; the previous one stays in <site>/app.old. The PC and TV apps are
published on GitHub (.github/workflows/ci.yml).
"""

from __future__ import annotations

import io
import json
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = ROOT / "scripts" / "home.local.json"
SSH = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]
WEB_FILES = ("index.html", "manifest.webmanifest", "css", "js", "icons")


def settings(path: Path = SETTINGS) -> dict[str, dict[str, str]]:
    """The personal addresses and folders (scripts/home.local.json)."""
    if not path.exists():
        raise SystemExit(f"{path.name} manquant : le créer d'après l'exemple en tête de ce script")
    return json.loads(path.read_text(encoding="utf-8"))


def needed(part: dict[str, str], *keys: str) -> list[str]:
    missing = [k for k in keys if not part.get(k)]
    if missing:
        raise SystemExit(f"{SETTINGS.name} : il manque {', '.join(missing)}")
    return [part[k] for k in keys]


def web_archive() -> bytes:
    """The phone app, without its tests."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in WEB_FILES:
            tar.add(ROOT / "web" / name, arcname=name, filter=_readable)
    return buf.getvalue()


def _readable(info: tarfile.TarInfo) -> tarfile.TarInfo:
    """Same rights whatever the PC: the web server must be able to read the files."""
    info.mode = 0o755 if info.isdir() else 0o644
    info.uid = info.gid = 0
    info.uname = info.gname = "root"
    return info


def ssh(host: str, command: str, data: bytes | None = None) -> None:
    subprocess.run(["ssh", *SSH, host, command], input=data, check=True)


def publish_web(web: dict[str, str]) -> None:
    host, site = needed(web, "host", "site")
    new, app = f"{site}/app.new", f"{site}/app"
    ssh(
        host,
        f"rm -rf {new} && mkdir -p {new} && tar xzf - -C {new} && test -s {new}/index.html"
        f" && rm -rf {app}.old && if [ -d {app} ]; then mv {app} {app}.old; fi && mv {new} {app}",
        web_archive(),
    )


def main() -> None:
    publish_web(settings().get("web", {}))
    print("Appli téléphone en ligne.")


if __name__ == "__main__":
    main()
