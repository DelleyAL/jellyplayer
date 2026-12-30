<!-- The title is shown to users in the notes of the next version. -->

## What and why

## Clean

- [ ] No useless code, style or file left; one role per file
- [ ] No temporary file, screenshot or secret in the commits

## Documentation

- [ ] `README.md` if users see a change
- [ ] `docs/ARCHITECTURE.md` if a module or a technical choice changes
- [ ] `CHANGELOG.md`, "Unreleased" part

## Complete

- [ ] Done on the three apps (PC, web, TV), or explained here
- [ ] Tests added or updated; nothing half done

## Checked

- [ ] `.venv\Scripts\ruff check .`
- [ ] `.venv\Scripts\pytest -q`
- [ ] `node --test web/tests/*.test.js` if `web/` changes
- [ ] `gradlew testDebugUnitTest assembleDebug` if `android-tv/` or `web/` changes
- [ ] Tried in the app (Direct Play) if the player or the interface changes
