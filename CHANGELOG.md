# Changelog

Based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The notes of each version are on the
[releases](https://github.com/DelleyAL/jellyplayer/releases) page.

## [Unreleased]

### Removed
- `publish_home.py --tv` and `tv.json`: the TV app is updated from GitHub.
- No personal address or data in the repository: `publish_home.py` reads its own in
  `scripts/home.local.json` (not committed); the relay for the TV box is no longer provided; default
  address: `http://jellyfin.local`.

### Added
- PC, phone and TV: « Demandes », films and series that are not in the library, requested through
  [Seerr](https://github.com/seerr-team/seerr): search, state of each request, and « Accepter » /
  « Refuser » for those who may decide, also on the posters of the home page. Suggestions as on
  the first page of Seerr (films and series of the moment, popular, upcoming, by genre, studio or
  network), each category opening on everything in it. No password to type. Off
  until the address of Seerr is given in the settings; the phone needs a relay (`web/nginx.conf`).
- PC, phone and TV: the audio and subtitles chosen by hand are kept for the whole series, for each
  profile and on every device.
- PC and TV: updates from the GitHub releases, with a stable and a beta channel. The Windows app has its
  « Mettre à jour » button, as the TV app does. A beta is published at each change of `main`; one click
  makes it stable. Both apps now have the same version number.
- Phone: automatic update on the server, at most 5 minutes after each change of `main`
  (`scripts/web_autoupdate.sh`, `docs/phone-auto-update.md`).
- PC, phone and TV (0.4.2): when two episodes are played in a row, an opening placed at the very start is
  skipped by itself (once; going back shows it).
- Profiles (PC, phone, TV 0.4.0): one per person, that is a Jellyfin account, with its own resume
  positions, watched marks, list, language and home page. « Qui regarde ? » is shown at the start when
  there are two or more; the name at the top changes the profile, without a password.
- Sign-in with a code (Quick Connect): the TV shows a code, to be typed on a phone already signed in.
- Phone: the bottom bar stays small; the icon of the current page, on the left, opens it; the search, on
  the right, opens at once.
- TV (0.3.0): « Mettre à jour » button in the app (file checked before installing).
- TV and phone: during the end credits, « Épisode suivant » starts the next one and marks this one as
  watched; « Passer le générique de fin » stays when a scene follows.
- Phone app on the Jellyfin server; `scripts/publish_home.py` sends it.
- TV (0.3.1): at the start, the cursor is on « Reprendre »; only the button under it is white.
- New look on all the apps, inspired by VidHub: background tinted by the film, banner, resume row with
  the time and a play button, ratings on the posters; floating bar on phones.
- « Ma liste » (Jellyfin's favourites), « Surprends-moi », quick menu on a poster (long press or right
  click).
- Choice and order of the home rows in the settings.
- Player: speed (0.75× to 2×) and sleep timer (15 to 90 min, or end of the film).
- Title pages: quality of the file (4K, HDR, HEVC, Atmos…) and end time; watched / unwatched / in
  progress filter in the grids.
- Web version for iPhone and iPad (`web/`): same home, pages, tracks and VF / VO rules; the video is
  copied as is by the server (HLS), only the sound is converted if needed.
- Android TV app for the Swisscom box (`android-tv/`): web interface, native playback of the original
  file (Direct Play), remote.
- TV: playback log (without token) sent to the Jellyfin server.
- Mac and Linux / Raspberry Pi CM4: `scripts/install_unix.sh`; on Mac, video drawn by mpv's render API
  (OpenGL).
- Home: banner of unwatched titles, "because you watched…", genre rows.
- Title pages: tagline, Rotten Tomatoes rating, clickable genres, director, cast with photos, similar
  titles; grids per genre and per person.
- YouTube trailers in the built-in player (`vendor\yt-dlp.exe`, `scripts\fetch_ytdlp.ps1`).
- Animations: page fade, posters on hover, pictures fading in.
- Continuous integration (GitHub Actions): ruff, tests on Windows with coverage, build of
  `JellyPlayer.exe`; Dependabot.
- Tests of the playback loop (fake mpv) and of the command-line tool.
- MIT license.

### Changed
- PC, phone and TV: the subtitle menu has one line per language. « Français » subtitles
  everything; « Aucun » only the parts in another language, in French, whatever the audio (when the file
  has them). The automatic subtitles follow when the audio is changed.
- The documentation, the changelog and the issue and pull request templates are in English. The interface
  stays in French.
- Public repository, `main` protected by a pull request and a green CI.
- The tests of the TV app also run in the CI.
- Big cleanup, without visible change: unused code removed, one file per page in the web version and the PC
  app, documentation up to date.
- TV (0.2.2): moving the bar pauses the film and shows a small picture of the place (Jellyfin's Trickplay
  pictures); the film only moves with OK, Back cancels.
- TV (0.2.2): the player's « Image » button is replaced by « Réglages » > « Lecteur vidéo », automatic by
  default. In the settings, the remote keeps its place after a choice.
- TV (0.2.1): the player's bar moves with the remote. Presses on ← / → add up (−10 s / +30 s), a held key
  goes faster, a bubble shows where the film will resume.
- Names of the audio and subtitle tracks in French, without codec or "default"; other languages grouped
  under « Autres langues… ».
- Instant subtitle change: embedded text subtitles are preloaded as local files.
- Immediate pause when clicking on the video; « Changement de langue… » while the audio track changes.

### Fixed
- iPad: films and episodes with English subtitles play again. Safari refused the whole video; the subtitles
  now come 1 second after the start.
- iPad, iPhone and browser: a video the device cannot read no longer stops on « Lecture impossible dans ce
  navigateur », or plays its sound without a picture. The app tries the copied video, then the one converted by
  the server. When nothing works, the resume position is kept.
- TV: « Activer les demandes », in the settings, can be reached with the arrows. The remote jumped over it.
  Phone and TV: after « Activer » or « Désactiver les demandes », the settings stay at the same place instead of
  going back to the top.
- TV: in every field (sign-in, search, requests, address of Seerr), the keyboard opens with OK only. It opened by
  itself and kept the arrows. Its validation key goes on to the next field, or closes it.
- TV and phone: « Épisode suivant » goes straight to the next episode, on a black screen while it loads: the
  title page is no longer seen in between. PC, phone and TV: « Retour » then shows the page of the
  episode being watched, not of the first one played.
- iPad: the bottom bar always shows all its tabs, instead of two buttons in the middle of the screen; one press
  changes tab. Phone on its side: the two buttons are near the edges. Short messages show above the bar.
- Phone: at the next episode (and when starting a title), the language shown is always the one heard. The
  server ignored the requested track, because the app did not say which file: the menu said « Japonais »
  and the sound was English.
- PC, phone and TV: an audio language chosen by hand (title page or player) is kept for the next episodes,
  before the VF / VO setting. If an episode does not have it, the setting decides and the menu shows the
  track really played.
- Phone: the audio language chosen on the title page is the one heard, no longer only the one shown in the
  menu. If it cannot be played, a message says so and the menu shows the language really played.
- Phone: choosing another audio language plays it, instead of the file's default track; the server only
  converts the sound.
- TV: if the box cannot play the chosen audio language, a message says so and the audio menu shows the one
  really played.
- TV (0.4.1): quick presses on ↑ or ↓ no longer make the page jump back; the home page asks much less work
  of the box.
- TV (0.4.0): from the banner, ↑ always goes to the top bar.
- The director's commentary track is no longer chosen when the film has another track, nor its subtitles.
- PC: damaged settings (`config.json` cut short) no longer prevent the app from opening; the file is put
  aside and the app asks to sign in again. A title without a name no longer stops its page.
- PC: lengths and ratings rounded as on the other apps; remaining time also shown for the last minute.
- TV: playback with ExoPlayer (libVLC as a fallback), black screen and frozen picture fixed; if no picture
  comes, the app tries the next mode by itself and remembers the one that works per film or series.
- TV: HEVC encoded with 16 B-frames (anime): header fixed on the fly, the Swisscom box's decoder gave no
  picture.
- TV: visible posters, page at the right size, top bar reachable with the remote, selected title easier to
  see.
- Light theme: visible window buttons.
- Double click on the video: goes full screen again.

## [0.1.0] - 2026-12-18

First complete version: Direct Play with libmpv, reporting and resume in sync with the server, PySide6
interface (home, libraries, title pages, series), automatic VF / VO tracks, next episode, skip button,
player controls, PyInstaller executable.
