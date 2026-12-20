#!/bin/sh
# Install JellyPlayer from the sources on macOS or Linux (Raspberry Pi / CM4).
#
#   macOS:  libmpv and yt-dlp from Homebrew, an app in ~/Applications.
#   Linux:  libmpv and yt-dlp from apt, an entry in the applications menu.
# Python 3.12 and the Python packages go into .venv (uv downloads Python if needed).
#
# Run from the project folder:  sh scripts/install_unix.sh
set -eu

cd "$(dirname "$0")/.."
ROOT=$(pwd)
OS=$(uname -s)

say() { printf '\n==> %s\n' "$1"; }

case "$OS" in
  Darwin)
    if ! command -v brew >/dev/null 2>&1; then
      echo "Homebrew est nécessaire : https://brew.sh" >&2
      exit 1
    fi
    say "libmpv et yt-dlp (Homebrew)"
    brew install mpv yt-dlp uv
    ;;
  Linux)
    say "libmpv, yt-dlp et bibliothèques Qt (apt, mot de passe sudo demandé)"
    sudo apt-get update
    # libxcb-cursor0: Qt's X11 backend (mpv draws into an X11 window, through XWayland)
    sudo apt-get install -y libmpv2 yt-dlp curl libxcb-cursor0 libxkbcommon-x11-0 \
      libgl1 libegl1 libfontconfig1 libdbus-1-3
    if ! command -v uv >/dev/null 2>&1; then
      say "uv (installe Python 3.12 dans le projet)"
      curl -LsSf https://astral.sh/uv/install.sh | sh
      PATH="$HOME/.local/bin:$PATH"
    fi
    ;;
  *)
    echo "Système non pris en charge : $OS" >&2
    exit 1
    ;;
esac

say "Python 3.12 et dépendances (.venv)"
uv venv --python 3.12 .venv
# Runtime packages only (the test and build tools stay on the PC).
grep -E '^(PySide6|python-mpv|httpx|platformdirs)==' requirements.txt > .venv/runtime.txt
uv pip install --python .venv/bin/python -r .venv/runtime.txt

say "Vérification"
.venv/bin/python -c "import jellyplayer.player as p; p.load_mpv(); print('libmpv OK')"

if [ "$OS" = Darwin ]; then
  APP="$HOME/Applications/JellyPlayer.app"
  say "Application : $APP"
  mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
  cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>JellyPlayer</string>
  <key>CFBundleIdentifier</key><string>ch.jellyplayer.desktop</string>
  <key>CFBundleExecutable</key><string>JellyPlayer</string>
  <key>CFBundleIconFile</key><string>jellyplayer.icns</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
  cat > "$APP/Contents/MacOS/JellyPlayer" <<RUN
#!/bin/sh
cd "$ROOT" && exec "$ROOT/.venv/bin/python" -m jellyplayer
RUN
  chmod +x "$APP/Contents/MacOS/JellyPlayer"
  # Icon: the PNG converted to .icns with the system's tools.
  ICONSET=$(mktemp -d)/jellyplayer.iconset
  mkdir -p "$ICONSET"
  for s in 16 32 128 256; do
    sips -z $s $s assets/jellyplayer.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  done
  iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/jellyplayer.icns" || true
  echo "Lancer JellyPlayer depuis le Launchpad ou ~/Applications."
else
  DESKTOP="$HOME/.local/share/applications/jellyplayer.desktop"
  say "Menu des applications : $DESKTOP"
  mkdir -p "$(dirname "$DESKTOP")"
  cat > "$DESKTOP" <<ENTRY
[Desktop Entry]
Type=Application
Name=JellyPlayer
Comment=Lecteur Jellyfin (Direct Play)
Exec=sh -c 'cd "$ROOT" && exec .venv/bin/python -m jellyplayer'
Icon=$ROOT/assets/jellyplayer.png
Terminal=false
Categories=AudioVideo;Video;Player;
ENTRY
  echo "JellyPlayer est dans le menu (Son et vidéo), ou : .venv/bin/python -m jellyplayer"
fi
