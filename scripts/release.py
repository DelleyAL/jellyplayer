"""What a release needs, for .github/workflows (needs the whole history and the tags).

    python scripts/release.py plan           version=0.5.146 and release=true or false
    python scripts/release.py notes [TAG]    what changed since the release TAG
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# What ends up in the PC app or in the TV app: nothing is published for the rest.
APPS = (
    "jellyplayer", "web", "android-tv", "assets", "requirements.txt", "JellyPlayer.spec",
    "scripts/*.ps1", ":!web/tests", ":!android-tv/app/src/test", ":!web/Dockerfile",
    ":!web/nginx.conf",
)  # fmt: skip


def git(*args: str, root: Path = ROOT) -> str:
    done = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, encoding="utf-8", check=True
    )
    return done.stdout.strip()


def version(root: Path = ROOT) -> str:
    """The number written in the PC app, then the number of commits: it only ever goes up."""
    text = (root / "jellyplayer" / "__init__.py").read_text(encoding="utf-8")
    base = re.search(r'^VERSION = "(\d+\.\d+)"', text, re.M)
    if not base:
        raise SystemExit("VERSION introuvable dans jellyplayer/__init__.py")
    return f"{base[1]}.{git('rev-list', '--count', 'HEAD', root=root)}"


def last_release(root: Path = ROOT) -> str:
    """The newest release already made, stable or beta."""
    tags = [t for t in git("tag", "--merged", "HEAD", "-l", "v*", root=root).split() if t]
    return max(tags, key=lambda t: int(t.rpartition(".")[2]), default="")


def changed(root: Path = ROOT) -> bool:
    last = last_release(root)
    return not last or bool(git("diff", "--name-only", last, "HEAD", "--", *APPS, root=root))


def notes(since: str, root: Path = ROOT) -> str:
    """One line per change: the title of each pull request."""
    if not since:
        return "First release on GitHub."
    log = git("log", "--first-parent", "--format=%s%x1f%b%x1e", f"{since}..HEAD",
              "--", *APPS, root=root)  # fmt: skip
    lines = []
    for entry in filter(None, (e.strip() for e in log.split("\x1e"))):
        subject, _, body = entry.partition("\x1f")
        merged = subject.startswith("Merge pull request") and body.strip()
        lines.append("- " + (body.strip().splitlines()[0] if merged else subject))
    return "\n".join(lines)


def main(args: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    if args == ["plan"]:
        print(f"version={version()}\nrelease={str(changed()).lower()}")
    elif args[:1] == ["notes"] and len(args) <= 2:
        print(notes(args[1] if len(args) == 2 else last_release()))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
