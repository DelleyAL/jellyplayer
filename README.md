# JellyPlayer

[![CI](https://github.com/DelleyAL/jellyplayer/actions/workflows/ci.yml/badge.svg)](https://github.com/DelleyAL/jellyplayer/actions/workflows/ci.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)
![Windows · Mac · Linux · Web · Android TV](https://img.shields.io/badge/platforms-Windows%20·%20Mac%20·%20Linux%20·%20Web%20·%20Android%20TV-0078d4.svg)

A [Jellyfin](https://jellyfin.org) player for PC, phone, tablet and Android TV boxes. On PC
([libmpv](https://mpv.io)) and on the TV box, it plays **everything in Direct Play**: the original
file is sent as is, the server never transcodes. On iPhone and iPad, the video is copied as is
whenever they can read it ([details](#iphone-and-ipad-web-version)).

Jellyfin's web player makes the server transcode as soon as the browser does not know a format
(HEVC, AV1, DTS, TrueHD, PGS subtitles…). On a modest server, playback stutters. JellyPlayer decodes
everything on the device and stays in sync with the server: position, watched marks and resume are
shared with the other Jellyfin apps.

> **The interface is in French only for now.** The labels quoted « like this » below are the ones
> shown in the app.

## Contents

- [Features](#features)
- [Installation](#installation)
- [Updates: stable and beta](#updates-stable-and-beta)
- [User guide](#user-guide)
- [Shortcuts](#shortcuts)
- [Stored data](#stored-data)
- [Troubleshooting](#troubleshooting)
- [Command-line tool](#command-line-tool)
- [Mac and Raspberry Pi (CM4)](#mac-and-raspberry-pi-cm4)
- [iPhone and iPad (web version)](#iphone-and-ipad-web-version)
- [Android TV](#android-tv)
- [Development](#development)

## Features

**Playback**
- Direct Play of every format mpv reads (H.264, HEVC, AV1, HDR, DTS, TrueHD, ASS, PGS…), hardware
  decoding, 512 MB playback cache.
- Video inside the window, full screen, the app's own controls: progress bar (loaded part, time on
  hover), ±10 s, volume (remembered), tracks, next episode.
- Playback speed (0.75× to 2×) and sleep timer (15 to 90 min, or end of the film).
- Resume: « Reprendre à hh:mm:ss » or « Depuis le début ».
- Sync with the server: start, progress every 10 s (and at each pause, seek or track change) and
  final position. Playback shows as "Direct Play" in Jellyfin's dashboard.

**Languages and subtitles**
- The audio and the subtitles chosen by hand in an episode (or no subtitles) are kept for the whole
  series, for each profile and on every device. If an episode does not have them, the automatic choice
  takes over and the menu shows the track really played.
- Automatic choice of the tracks: **VO** (original audio) or **VF** (French audio, else English);
  no subtitles, or automatic ones (full French when the audio is not French).
- One line per language in the subtitle menu. « Aucun » still shows, in French, the parts in another
  language than the film's, when the file has them; « Français » shows everything.
- Tracks can be changed on each title's page before playback, and during playback. The app builds
  readable names (« Français », « Anglais — SDH », « Anglais — 7.1 DTS-HD »…), French and
  English first, the others under « Autres langues… » when there are many.
- External subtitles (.srt, .ass…). Embedded text subtitles are preloaded, so changing them is
  instant.

**Library**
- Home: a banner of unwatched titles on a background tinted by the film, then resume, next up,
  libraries, my list, latest items, "because you watched…" and 4 random genre rows. The rows and
  their order are chosen in the settings.
- **« Ma liste »** (Jellyfin's favourites, shared by all devices) and **« Surprends-moi »** (a random
  unwatched title).
- Right click on a poster (long press on a phone): play, my list, watched, forget the position.
- Poster grids with filter (text, watched, unwatched, in progress), sorting (name, date added, year,
  rating) and loading while scrolling; pictures are cached on disk.
- Global search (films, series, episodes).
- Title pages: tagline, overview, year, length, ratings (★ audience, 🍅 Rotten Tomatoes), clickable
  genres, director, cast with photos, similar titles, version, audio and subtitle tracks.
- YouTube trailers in the built-in player (yt-dlp), French ones first; nothing is sent to the
  Jellyfin server and the token never goes to YouTube.

**Requests** (with [Seerr](https://github.com/seerr-team/seerr), optional)
- « Demandes »: search for films and series that are not in the library, ask for them (season by
  season), and follow them: « En attente », « Acceptée », ⬇ 63 %, « Disponible ».
- Suggestions, as on the first page of Seerr: films and series of the moment, popular, upcoming, by
  genre, studio or network. « Tout voir » opens a category, with everything in it.
- Seerr decides who may do what: its administrator accepts or refuses the requests of the others, on
  the « Demandes » page, on the page of the title, or with ✓ and ✕ on the posters of the home page.
- Nobody types a password: each profile signs in to Seerr by itself (Jellyfin's Quick Connect).

**Series**
- Seasons and episodes, with the progress of each.
- When the end credits start: a « Épisode suivant » card with a 10 s countdown.
- « Passer le générique » / « Passer le récap » buttons (with the
  [Intro Skipper](https://github.com/intro-skipper/intro-skipper) server plugin).

## Installation

Download the files from the [releases](https://github.com/DelleyAL/jellyplayer/releases).

**Windows 10 or 11 (64 bits)**: unzip `JellyPlayer-windows-x64.zip` in a folder of your own, such as
Documents (not `Program Files`, where Windows would refuse the updates), and start
`JellyPlayer.exe`. The program is not signed: Windows may ask for a confirmation the first time.

**Android TV**: install `JellyPlayer-TV.apk` ([how](#android-tv)).

**iPhone, iPad, browser**: the [web version](#iphone-and-ipad-web-version), on your own server.

### From the sources

With [Python 3.12](https://www.python.org/downloads/), in PowerShell, from the project's folder:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\fetch_libmpv.ps1   # vendor\libmpv-2.dll
powershell -ExecutionPolicy Bypass -File scripts\fetch_ytdlp.ps1    # vendor\yt-dlp.exe (trailers)
.venv\Scripts\python -m jellyplayer
```

To build `dist\JellyPlayer\JellyPlayer.exe` (about 240 MB with libmpv) and a Desktop shortcut:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1           # -NoShortcut: no shortcut
```

## Updates: stable and beta

The Windows and TV apps look at the releases on GitHub when they open. When there is a newer version,
« Mettre à jour » appears at the top: one click downloads, checks and installs it.

| Channel | What it is |
| --- | --- |
| **Stable** (default) | A beta that has been used for a while and works |
| **Beta** | Published automatically after every change: newer, less tested |

To get the betas: « Réglages », then « Recevoir les versions bêta » on PC or « Versions bêta » on TV.
Going back to stable never installs an older version: the app waits for the next stable one.

The web version has no channel: it follows the server it is installed on
([automatic update](docs/phone-auto-update.md)). From the sources (Mac, Linux): `git pull`.

## User guide

### Signing in

At the first start, give the address of the server (such as `http://jellyfin.local` or
`http://192.0.2.10:8096`), the user name and the password. Only a sign-in token is stored, never the
password.

### Profiles

One profile per person: it is a Jellyfin account, with its own resume positions, watched marks, list,
language and home page. The same on PC, phone and TV.

1. Create the account in Jellyfin (Dashboard → Users → **+**), without administrator rights. For a
   child: age limit in the Parental control tab.
2. Add it once on each device: **☰ → « Ajouter un profil… »** on PC, **« Réglages » → « Profils »** on
   phone and TV.

With two profiles or more, « Qui regarde ? » is shown at the start; afterwards, a click on the name at
the top changes the profile, without a password.

**On the TV, without typing a password**: choose **« Se connecter avec un code »**, then type this code
on a phone that is already signed in, in **••• → « Connecter une TV »** (or the settings). An
administrator can let the TV in for any account, the others only for themselves. (This is Jellyfin's
Quick Connect, to be left on in Dashboard → General.)

### Browsing

- The libraries are in the top bar; **« Tout voir › »** opens a row of the home page as a grid.
- In a grid: the **« Filtrer… »** field and the sort menu; the ↑/↓ arrow reverses the order.
- A home row scrolls with its ‹ › arrows (on hover), Shift+wheel or the touchpad.
- **Ctrl+F**: search. The **←** button, Alt+← or the mouse's back button: go back.

### Playing

On the page of a film or an episode, choose the version, the audio and the subtitles if needed (filled
in from the settings), then **« ▶ Lire »**, **« Reprendre »** or **« Depuis le début »**.

During playback, move the mouse to show the controls; they hide after 3 s (never when paused).
**« Audio et sous-titres »** (bottom right) changes the track, the **…** button sets the speed and the
timer. Changing the audio freezes the picture for about a second, while the server sends the file from
the right position again.

**« ← Retour »**, `q`, Alt+← or the mouse's back button stop playback; the position is sent to the
server.

### Series

When the end credits start, the **« Épisode suivant »** card starts the next one after 10 s:
**« Lire maintenant »** (Enter) or **« Annuler »** (Esc, to watch the credits). Without a credits marker,
the card appears at the end of the episode. Going to the next episode marks the previous one as
watched.

When two episodes are played in a row, an opening placed in the first 30 seconds is skipped by itself.
Going back lets you watch it. An episode opened from its page, or resumed, keeps the button.

For the card to come at the right time and for **« Passer le générique »** to appear, install the Intro
Skipper plugin on the server and let its analysis task run once. Otherwise, JellyPlayer uses the
chapters named "Générique", "Credits"…

### Settings

Menu **☰ → « Réglages… »**:

| Setting | Choices |
| --- | --- |
| Audio | VO (original audio) or VF (French audio, else English) |
| Sous-titres | None, or automatic (forced French with VF, full French with VO) |
| Thème | System, dark or light |
| Accueil | Rows to show (tick) and their order (drag) |
| Demandes | Address of Seerr; empty: no requests (see [Requests](#requests)) |
| Affichage | Start playback in full screen |
| Séries | Offer the next episode (10 s countdown) |
| Décodage matériel | Automatic (auto-safe), d3d11va, nvdec or off |
| Version | The installed version; receive the betas |

### Requests

1. In Jellyfin, Quick Connect must be on (it is by default), and Seerr must use this Jellyfin.
2. Give the address of Seerr: on the PC in **Réglages → Demandes**; on the TV in **Réglages → Demandes
   (Seerr)**, once per device (OK on the address to change it, then **Activer les demandes**).
3. On the phone, the web server must pass Seerr on: see the commented part of
   [web/nginx.conf](web/nginx.conf). The app then finds it by itself.

To validate the requests of the others, leave « Auto-Approve » off for them in Seerr (Users).

## Shortcuts

**Mouse (during playback)**

| Action | Effect |
| --- | --- |
| Click on the video | Pause / play |
| Double click | Full screen |
| Wheel | Volume |
| Click or drag on the progress bar | Go there |

**Keyboard (during playback)**

| Key | Effect |
| --- | --- |
| Space, `p` | Pause / play |
| ← / → | Back / forward 5 s |
| ↓ / ↑ | Back / forward 1 min |
| `f` | Full screen |
| Esc | Leave full screen; cancel the next episode |
| Enter | Next episode, or skip the opening when the button is shown |
| `m` | Mute |
| `9` / `0` | Volume − / + |
| `#` | Next audio track |
| `j` / `J` | Next / previous subtitle; `v` hides them |
| `z` / `Z` | Shift the subtitles by −0.1 / +0.1 s |
| `[` / `]` | Slower / faster |
| `,` / `.` | Previous / next frame |
| `s` | Screenshot |
| `q` | Stop playback |

**Everywhere**

| Key | Effect |
| --- | --- |
| Ctrl+F | Search |
| Alt+←, mouse back button | Back |

## Stored data

| What | Where |
| --- | --- |
| Server, profiles (sign-in tokens, Seerr session), settings | `%APPDATA%\JellyPlayer\config.json` |
| Picture cache (trimmed above 500 MB) | `%LOCALAPPDATA%\JellyPlayer\cache` |
| Log | `%LOCALAPPDATA%\JellyPlayer\logs\jellyplayer.log` |

The password and the token are never written in the log. The installed app and the one started from the
sources share these files. An update does not touch them.

## Troubleshooting

- **« Serveur injoignable » now and then**: often a name problem (DNS, a VPN such as Tailscale). Check
  with `ping`; if needed, set the name in `C:\Windows\System32\drivers\etc\hosts`. A reverse proxy that
  routes by host name answers 404 to the bare IP address.
- **Checking Direct Play**: in Jellyfin, Dashboard → Activity: the JellyPlayer session must say
  "Direct Play", without transcoding.
- **Stuttering picture**: try another hardware decoding in the settings (d3d11va or nvdec), then look
  at the log.
- **Changing the subtitles takes a while** in the first 10 seconds, or the very first time a file is
  played: the server is extracting them (sometimes several minutes for a big file); afterwards it is
  instant. Picture subtitles (PGS) are not preloaded.
- **No « Passer le générique » button**: the server has no segments for this episode
  (see [Series](#series)).

## Command-line tool

To test without the interface (the video opens in a separate mpv window):

```powershell
.venv\Scripts\python -m jellyplayer.cli login --server http://jellyfin.local
.venv\Scripts\python -m jellyplayer.cli libs                    # libraries and their Ids
.venv\Scripts\python -m jellyplayer.cli ls <parentId>           # contents of a folder
.venv\Scripts\python -m jellyplayer.cli search <title>
.venv\Scripts\python -m jellyplayer.cli play <Id or "title"> [--fs] [--resume | --from-start]
.venv\Scripts\python -m jellyplayer.cli logout
```

## Mac and Raspberry Pi (CM4)

The Windows app also runs on macOS and Linux, Raspberry Pi 4 / Compute Module 4 included, still in
Direct Play with libmpv.

```sh
git clone https://github.com/DelleyAL/jellyplayer.git && cd jellyplayer
sh scripts/install_unix.sh
```

- **Mac** (Apple silicon or Intel): the script installs libmpv and yt-dlp with
  [Homebrew](https://brew.sh), Python 3.12 in `.venv`, and creates `~/Applications/JellyPlayer.app`.
  On a Mac, mpv cannot draw in another app's window: the video goes through mpv's render API in an
  OpenGL widget (`jellyplayer/ui/mpv_gl.py`), decoded by VideoToolbox. To try it on another system:
  `JELLYPLAYER_RENDER=gl`.
- **Raspberry Pi / CM4** (Raspberry Pi OS 64 bits, Trixie or newer: Qt 6 needs a recent glibc): the
  script installs `libmpv2` and `yt-dlp` with apt and adds JellyPlayer to the menu. The app uses
  `vo=gpu` and the Pi's HEVC hardware decoder (`hwdec=auto`); under Wayland it goes through XWayland so
  that mpv draws in its window.

The window keeps the system's title bar; the rest is the same.

## iPhone and iPad (web version)

The `web/` folder is the same app as a web page, with nothing to install: home, my list, title pages,
series, search, resume, next episode, same track names and same VF / VO choices as on PC. It also works
with a keyboard or a remote (arrows, OK, Back).

**What the server does.** Safari reads neither MKV nor DTS. For these files, the server **copies the
video as is** (HEVC included) into an HLS stream and only converts the sound if needed: this is light,
nothing like a video transcode. Jellyfin's dashboard then says "Direct Stream". Only picture subtitles
(PGS) need the video to be encoded again: the app never picks them by itself and warns first.

**When the device cannot read the video** (10-bit H.264, for instance), the app tries by itself the original
file, then the copied video, and as a last resort asks the server to convert it to H.264. A message says so:
on a modest server, playback may then stutter.

**Bottom bar.** On an iPad it always shows all its tabs. On a phone, or in a narrow Split View, it rests as
two round buttons: the current tab, which opens the bar, and the search.

**Posters without text.** On a phone, the banner uses TMDB's textless posters: the device downloads them
straight from `image.tmdb.org`.

**End of an episode.** During the credits, the button becomes « Épisode suivant » (phone and TV); the
episode left counts as watched, and « Retour » from the new one shows its own page. If more than 30 s
remain after the credits, there is a scene to see: the button stays « Passer le générique de fin ». The
iPhone's full screen is Apple's player: no button of the app can be shown there.

**On your own server**: `python scripts/publish_home.py` sends the page over SSH; the address and the
folder come from `scripts/home.local.json`, a personal file that is never committed (example in
`scripts/publish_home.py`). Automatic update at each change of `main`:
[docs/phone-auto-update.md](docs/phone-auto-update.md).

**Elsewhere**, next to Jellyfin:

```sh
docker build -t jellyplayer-web web/
docker run -d --name jellyplayer-web --restart unless-stopped -p 8097:80 jellyplayer-web
```

Then, on the iPhone or iPad: open `http://<server>:8097` in Safari, sign in, then **Share → Add to Home
Screen**. The app then opens in full screen. Jellyfin already allows calls from another address (CORS).

## Android TV

The `android-tv/` folder is an app for Android TV and Google TV boxes, made on a Swisscom Box (Android
TV 12).

- **Interface**: the web version above, included in the app and driven by the remote. In a
  field, OK opens the keyboard.
- **Playback**: native, with ExoPlayer (and libVLC as a fallback), which reads **the original file** as
  on PC: HEVC, DTS, TrueHD, PGS… decoded by the box, with nothing asked of the server.
- **Remote during playback**: OK = pause; ← / → = −10 s / +30 s, the presses add up (3 times → = +1:30);
  a held key moves faster and faster. Meanwhile the film is paused and a small picture shows the place:
  OK plays from there, Back cancels. ↓ = buttons (audio, subtitles, options), ↑ = back to the bar.
- **Small pictures of the bar**: Jellyfin's Trickplay pictures, to be turned on in the server's
  libraries. Without them, only the time is shown.
- **Video player**: the app finds the one that works by itself and remembers it for each film or series.
  To force one: « Réglages » > « Lecteur vidéo ».
- **Updating**: see [Updates](#updates-stable-and-beta). The first time, Android asks to allow
  JellyPlayer to install apps. The app closes at the end: open it again.

**Installing**: the app is not on Google Play. Turn on the box's developer options (Settings → System →
About → press "Build" 7 times), allow debugging, then from a PC: `adb connect <address of the box>` and
`adb install JellyPlayer-TV.apk`.

**Building** (Java 17+ and the Android SDK):

```sh
cd android-tv
./gradlew assembleRelease     # app/build/outputs/apk/release/app-release.apk
```

An app you build is signed with your own key: Android will not update it with the releases from here.

## Development

```powershell
.venv\Scripts\ruff check .        # lint
.venv\Scripts\pytest -q           # tests, --cov for the coverage
node --test web/tests/*.test.js   # tests of the web version
```

The tests need neither a server nor libmpv: fake Jellyfin client, fake mpv, Qt `offscreen`.

```
jellyplayer/
  api.py        Jellyfin HTTP client (no Qt)
  player.py     libmpv: playback, events, reporting
  tracks.py     mpv tracks ↔ Jellyfin streams, VO / VF choice
  segments.py   opening, recap and credits (segments or chapters)
  config.py     configuration and settings
  update.py     updates of the Windows app
  cli.py        command-line tool
  ui/           PySide6 interface (window, pages, player, controls)
web/            web version (iPhone, iPad), also the interface of the TV app
android-tv/     Android TV app: native player
tests/          pytest tests of the PC app and of the scripts
scripts/        libmpv, build, icon, releases, sending the web version
```

- How it works inside: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Rules, conventions and releases: [CONTRIBUTING.md](CONTRIBUTING.md)
- What changed: [CHANGELOG.md](CHANGELOG.md)

## License

JellyPlayer's own code is under the [MIT license](LICENSE). The released files also contain other
projects, each under its own license, among which
[mpv / libmpv](https://github.com/mpv-player/mpv) and FFmpeg (GPL),
[Qt for Python](https://doc.qt.io/qtforpython/) (LGPL), [yt-dlp](https://github.com/yt-dlp/yt-dlp)
(Unlicense), [libVLC](https://www.videolan.org/vlc/libvlc.html) (LGPL),
[AndroidX Media3](https://github.com/androidx/media) (Apache 2.0) and
[Jellyfin's FFmpeg module](https://github.com/jellyfin/jellyfin-androidx-media) (GPL-3).
JellyPlayer is not affiliated with the Jellyfin project.
