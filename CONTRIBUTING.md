# Contributing

Issues and pull requests are welcome, in English or in French. The detailed rules (stack, Jellyfin
API, playback, conventions) are in [`CLAUDE.md`](CLAUDE.md), the owner's working notes, in French.
The main points are below.

## Setting up

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\fetch_libmpv.ps1   # to start the app
powershell -ExecutionPolicy Bypass -File scripts\fetch_ytdlp.ps1    # trailers
```

## Before each commit

```powershell
.venv\Scripts\ruff check .
.venv\Scripts\pytest -q            # no server, no libmpv
node --test web/tests/*.test.js    # if web/ changes
```

## Rules

- Code, comments, documentation, commits and pull requests in English; texts of the interface in
  French.
- A change is made on the three apps (PC, web, TV) unless it is about one only.
- Type hints everywhere. `api.py` does not depend on Qt.
- All HTTP off the interface's thread; mpv's callbacks reach Qt only through `Signal`s.
- Never a token in the logs or in the tests. No password stored.
- The server must never transcode: always read `/Videos/{id}/stream?static=true`.
- No private address and no personal e-mail (`tests/test_no_private_data.py`): use `192.0.2.x`.
- Small commits, one per logical step, message in the imperative.

## Pull requests

`main` is protected: every change goes through a pull request with a green CI. A pull request leaves
the project clean and complete: no leftovers, documentation up to date, nothing half done (the
checklist is in the template). **Its title is what users read** in the notes of the next version:
write what changes for them.

`tests/test_docs.py` checks that the links of the documentation work and that each file of `web/js/` is
described in `docs/ARCHITECTURE.md`.

## Versions

A version is `VERSION` (`jellyplayer/__init__.py`) followed by the number of commits, such as `0.5.146`:
the same for the PC and TV apps, and it only ever goes up. Nothing has to be raised by hand, except
`VERSION` (and `pyproject.toml`) for a big step.

- **Beta**: each merge into `main` that changes the PC or TV app is built and published by
  [`ci.yml`](.github/workflows/ci.yml) as a GitHub pre-release.
- **Stable**: GitHub › Actions › **Make a beta stable** › Run workflow. Empty, it takes the newest beta;
  otherwise give its tag. The files are the ones of the beta, nothing is built again.
- **A bad version**: fix it with a new one, apps never go back. If a stable version is really broken,
  delete its release on GitHub so that nobody else gets it.

The TV app is signed with the key kept in the repository's `TV_KEYSTORE` secret (an Android
`debug.keystore`, in base64). Keep a copy of this file: without it, the boxes refuse every update and the
app has to be uninstalled first.
