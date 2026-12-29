"""Puts the phone app and the TV app on your own servers, over SSH.

    python scripts/publish_home.py --web
    python scripts/publish_home.py --tv --notes "What is new"

Addresses and folders come from scripts/home.local.json, personal and never committed
(.gitignore). Example:

    {
      "web": {"host": "<user>@<jellyfin server>", "site": "<folder served as the phone app>"},
      "tv": {"host": "<user>@<tv server>", "www": "<folder of tv.apk>",
             "site": "<folder of tv.json>", "apk_url": "http://<tv server>/<path>/tv.apk"}
    }

--web: the phone app, in <site>/app (the previous one stays in <site>/app.old).
--tv:  dist/JellyPlayer-TV.apk, always at the same address (apk_url), then tv.json, served as
       /jellyplayer/tv.json, which makes « Mettre à jour » appear in the TV app.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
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


def tv_manifest(gradle: str, apk: bytes, notes: str, url: str) -> dict[str, object]:
    code = re.search(r"versionCode = (\d+)", gradle)
    name = re.search(r'versionName = "([^"]+)"', gradle)
    if not code or not name:
        raise ValueError("version introuvable dans build.gradle.kts")
    return {
        "versionCode": int(code[1]),
        "versionName": name[1],
        "url": url,
        "sha256": hashlib.sha256(apk).hexdigest(),
        "notes": notes,
    }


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


def publish_tv(tv: dict[str, str], notes: str) -> None:
    host, www, site, url = needed(tv, "host", "www", "site", "apk_url")
    path = ROOT / "dist" / "JellyPlayer-TV.apk"
    gradle = (ROOT / "android-tv" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    manifest = tv_manifest(gradle, path.read_bytes(), notes, url)
    subprocess.run(["scp", "-q", *SSH, str(path), f"{host}:{www}/tv.new"], check=True)
    # The announcement comes last: never a version whose file is not there yet.
    ssh(
        host,
        f'[ "$(sha256sum {www}/tv.new | cut -d" " -f1)" = {manifest["sha256"]} ]'
        f" && chmod 644 {www}/tv.new && mv {www}/tv.new {www}/tv.apk"
        f" && mkdir -p {site} && cat > {site}/tv.json.new && chmod 644 {site}/tv.json.new"
        f" && mv {site}/tv.json.new {site}/tv.json",
        json.dumps(manifest, ensure_ascii=False, indent=1).encode(),
    )


def main() -> None:
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=raw)
    parser.add_argument("--web", action="store_true", help="appli téléphone")
    parser.add_argument("--tv", action="store_true", help="appli TV (dist/JellyPlayer-TV.apk)")
    parser.add_argument("--notes", default="", help="nouveautés affichées par l'appli TV")
    args = parser.parse_args()
    if not (args.web or args.tv):
        parser.error("indiquer --web, --tv ou les deux")
    home = settings()
    if args.web:
        publish_web(home.get("web", {}))
        print("Appli téléphone en ligne.")
    if args.tv:
        publish_tv(home.get("tv", {}), args.notes)
        print("Appli TV en ligne.")


if __name__ == "__main__":
    main()
