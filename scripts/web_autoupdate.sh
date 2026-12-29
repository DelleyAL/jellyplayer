#!/bin/sh
# Runs on the Jellyfin server, every 5 minutes (systemd timer): when main changed on GitHub,
# puts web/ in the site, as `publish_home.py --web` does. Setup: docs/mise-a-jour-auto.md.
set -eu

REPO="${JELLYPLAYER_REPO:-$HOME/.cache/jellyplayer/repo.git}"  # bare clone, read-only key
APP="${JELLYPLAYER_APP:?JELLYPLAYER_APP: folder served by nginx}"
FILES="index.html manifest.webmanifest css js icons"           # the app, without its tests

git -C "$REPO" fetch -q origin main
commit=$(git -C "$REPO" rev-parse FETCH_HEAD)
[ "$(cat "$REPO/deployed" 2>/dev/null || true)" = "$commit" ] && exit 0

rm -rf "$APP.new"
mkdir -p "$APP.new"
# shellcheck disable=SC2086 # FILES is a list of names
git -C "$REPO" archive --format=tar "$commit:web" $FILES | tar xf - -C "$APP.new"
test -s "$APP.new/index.html"
chmod -R u=rwX,go=rX "$APP.new"  # nginx must be able to read the files

# Swap: the old version stays in app.old for a quick way back.
rm -rf "$APP.old"
if [ -d "$APP" ]; then mv "$APP" "$APP.old"; fi
mv "$APP.new" "$APP"
echo "$commit" > "$REPO/deployed"
echo "Appli téléphone mise à jour : $commit"
