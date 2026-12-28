"""Puts the phone app on the Jellyfin server and the TV app on the Home Assistant (over SSH).

    python scripts/publish_home.py --web utilisateur@192.0.2.20
    python scripts/publish_home.py --tv root@192.0.2.10 --notes "What is new"

--web: the phone app, at http://jellyplayer.local (container « jellyplayer »)
--tv:  dist/JellyPlayer-TV.apk, always at the same address (:8123/local/tv.apk), then
       tv.json, which makes « Mettre à jour » appear in the TV app.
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
WEB_SITE = "/srv/nas/jellyplayer"
SITE = "/app_configs/local_jellyfin_relay"
WWW = "/config/www"
APK_URL = "http://192.0.2.10:8123/local/tv.apk"
SSH = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]
WEB_FILES = ("index.html", "manifest.webmanifest", "css", "js", "icons")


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


def tv_manifest(gradle: str, apk: bytes, notes: str) -> dict[str, object]:
    code = re.search(r"versionCode = (\d+)", gradle)
    name = re.search(r'versionName = "([^"]+)"', gradle)
    if not code or not name:
        raise ValueError("version introuvable dans build.gradle.kts")
    return {
        "versionCode": int(code[1]),
        "versionName": name[1],
        "url": APK_URL,
        "sha256": hashlib.sha256(apk).hexdigest(),
        "notes": notes,
    }


def ssh(host: str, command: str, data: bytes | None = None) -> None:
    subprocess.run(["ssh", *SSH, host, command], input=data, check=True)


def publish_web(host: str) -> None:
    new, app = f"{WEB_SITE}/app.new", f"{WEB_SITE}/app"
    ssh(
        host,
        f"rm -rf {new} && mkdir -p {new} && tar xzf - -C {new} && test -s {new}/index.html"
        f" && rm -rf {app}.old && if [ -d {app} ]; then mv {app} {app}.old; fi && mv {new} {app}",
        web_archive(),
    )


def publish_tv(host: str, notes: str) -> None:
    path = ROOT / "dist" / "JellyPlayer-TV.apk"
    gradle = (ROOT / "android-tv" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    manifest = tv_manifest(gradle, path.read_bytes(), notes)
    subprocess.run(["scp", "-q", *SSH, str(path), f"{host}:{WWW}/tv.new"], check=True)
    # The announcement comes last: never a version whose file is not there yet.
    ssh(
        host,
        f'[ "$(sha256sum {WWW}/tv.new | cut -d" " -f1)" = {manifest["sha256"]} ]'
        f" && chmod 644 {WWW}/tv.new && mv {WWW}/tv.new {WWW}/tv.apk"
        f" && mkdir -p {SITE} && cat > {SITE}/tv.json.new && chmod 644 {SITE}/tv.json.new"
        f" && mv {SITE}/tv.json.new {SITE}/tv.json",
        json.dumps(manifest, ensure_ascii=False, indent=1).encode(),
    )


def main() -> None:
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=raw)
    parser.add_argument("--web", metavar="HOST", help="utilisateur@<serveur Jellyfin>")
    parser.add_argument("--tv", metavar="HOST", help="root@<Home Assistant>")
    parser.add_argument("--notes", default="", help="nouveautés affichées par l'appli TV")
    args = parser.parse_args()
    if not (args.web or args.tv):
        parser.error("indiquer --web, --tv ou les deux")
    if args.web:
        publish_web(args.web)
        print("Appli téléphone en ligne.")
    if args.tv:
        publish_tv(args.tv, args.notes)
        print("Appli TV en ligne.")


if __name__ == "__main__":
    main()
