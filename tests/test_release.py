"""scripts/release.py: the number, the notes, and whether there is anything to publish."""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

import jellyplayer

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release", ROOT / "scripts" / "release.py")
assert spec and spec.loader
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "jellyplayer/__init__.py", 'VERSION = "0.5"\n', "First")
    return tmp_path


def git(repo: Path, *args: str) -> None:
    who = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false")
    subprocess.run(["git", *who, *args], cwd=repo, check=True, capture_output=True)


def commit(repo: Path, name: str, text: str, message: str) -> None:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)


def test_number_goes_up_with_each_commit(repo: Path) -> None:
    assert release.version(repo) == "0.5.1"
    commit(repo, "web/a.js", "1", "Second")
    assert release.version(repo) == "0.5.2"


def test_only_changes_of_the_apps_are_published(repo: Path) -> None:
    assert release.changed(repo) and release.last_release(repo) == ""
    git(repo, "tag", "v0.5.9")
    git(repo, "tag", "v0.5.10")
    assert release.last_release(repo) == "v0.5.10"
    for name in ("README.md", "web/tests/a.test.js", "tests/test_a.py", "scripts/release.py"):
        commit(repo, name, "x", "Not in the apps")
        assert not release.changed(repo), name
    commit(repo, "android-tv/app/Main.java", "x", "TV")
    assert release.changed(repo)


def test_notes_are_the_titles_of_the_pull_requests(repo: Path) -> None:
    assert release.notes("", repo)
    git(repo, "tag", "v0.5.1")
    git(repo, "switch", "-qc", "topic")
    commit(repo, "web/a.js", "1", "Detail")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "topic", "-m", "Merge pull request #8 from x/topic",
        "-m", "Garder la langue à l'épisode suivant")  # fmt: skip
    commit(repo, "README.md", "x", "Only the doc")
    commit(repo, "jellyplayer/b.py", "x", "Direct change")
    assert release.notes("v0.5.1", repo) == (
        "- Direct change\n- Garder la langue à l'épisode suivant"
    )


def test_apps_read_the_same_version() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", jellyplayer.__version__)
    gradle = (ROOT / "android-tv" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    assert 'gradleProperty("appVersion")' in gradle


def test_both_apps_look_for_the_files_that_are_published() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    js = (ROOT / "web" / "js" / "update.js").read_text(encoding="utf-8")
    from jellyplayer import update

    assert update.ASSET in ci
    assert (asset := re.search(r'ASSET = "([^"]+)"', js)) and asset[1] in ci
    assert update.RELEASES in js
