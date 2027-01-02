# How it works inside

## Three apps, the same rules

| App | Code | Playback |
| --- | --- | --- |
| PC (Windows, Mac, Linux) | `jellyplayer/`, Python and PySide6 | libmpv, original file |
| Phone, tablet, browser | `web/`, JavaScript without dependency or build step | the browser's player; MKV: video copied to HLS by the server, converted only if the browser refuses it |
| Android TV box | `android-tv/`, Java; its interface is `web/`, copied into the app | ExoPlayer, libVLC as a fallback, original file |

Track names and the VF / VO choice exist in Python (`ui/labels.py`, `tracks.py`) and in JavaScript
(`web/js/labels.js`): `tests/test_web_parity.py` checks that both give the same result. A rule changed on
one side must be changed on the other.

The next sections are about the PC app; [the web version](#web-version) and [the TV app](#tv-app) are
further down.

## Overview (PC)

```
UI (PySide6, main thread)
 ├─ ui/workers.py     HTTP requests in a QThreadPool, results brought back by Signals
 └─ ui/playback.py    one thread per playback: PlaybackInfo, mpv loop, reporting
       └─ player.py   libmpv (python-mpv); its callbacks run in mpv's thread
api.py                Jellyfin HTTP client (httpx), no Qt
seerr.py              Seerr HTTP client and the state of the requests, no Qt
catalogue.py          the categories suggested in « Demandes »
```

In `ui/`: `main_window.py` is the window (sign-in, « Qui regarde ? », or the app), `shell.py` the app
once signed in (top bar, page history, playback), then one file per page (`home.py`, `grid.py`,
`details.py`, `requests.py`, `player_page.py`, `settings.py`…). `cards.py` draws the posters, the same everywhere.

Rule: mpv's callbacks never touch Qt; they push events into a queue emptied by the loop of
`player.play()`, or emit `Signal`s. No network call in the interface's thread. Closing the app closes mpv
and sends the final position.

## Jellyfin API

- Authentication only through the header
  `Authorization: MediaBrowser Client=…, Device=…, DeviceId=…, Version=…, Token=…`. Sign-in with
  `POST /Users/AuthenticateByName`; only the token and the user's Id are stored.
- `httpx` erases the query string of a URL as soon as it gets `params=` (even empty): `_request` only
  passes `params` when there are some.
- Connection errors (DNS, refused) are tried again twice: nothing has been sent.

## Profiles

A profile is a Jellyfin account. `config.py` keeps the token and the settings of each (language, home…);
there is never a password. Changing the profile closes the session and its window
(`MainWindow._end_session`), then opens another one. The web version does the same (`profiles.js`,
`login.js`).

## Requests (Seerr)

`seerr.py` on the PC, `web/js/seerr.js` on the phone and the TV: same rules, compared by
`tests/test_web_parity.py`. The pages are `ui/requests.py` and `web/js/requests.js`; the
suggestions, `ui/discover.py` and `web/js/discover.js`.

- Sign-in: Seerr starts a Quick Connect, and the app approves the code at once with the person's Jellyfin
  session. The session is a cookie; it is only used by the person and for the address it was made for.
  Signing in with somebody else's cookie would give *their* session to the new person: never send it.
- Seerr answers 403 both without a session and without the right to do something: `/auth/me` tells which.
  Its errors are never `JellyfinError`s, which could sign the person out of Jellyfin.
- Seerr allows no call from another site (no CORS). The PC asks it directly; the TV through
  `JellyNative.seerr` (`Seerr.java`, which keeps the cookie and only asks `/api/v1/`); the phone through
  its own web server, at `/seerr` (`web/nginx.conf`), looked for at the start.
- The suggestions are the rows of Seerr's own first page (`catalogue.py`, `catalogue.js`). The key of a
  category is its path under `/discover`. Everywhere there `language` is the language of the answer,
  except for `/discover/movies` and `/discover/tv`, where it keeps only the titles made in that language:
  not sent to these two, whose titles come in the language of the Seerr account.
- Seerr only names the pictures: they come from `image.tmdb.org`.

## Playback

- URL: `/Videos/{id}/stream?static=true&mediaSourceId=…`, always the original file. `PlaybackInfo` only
  serves to get the sources, the streams and the `PlaySessionId`.
- mpv gets the minimal header `Authorization: MediaBrowser Token="…"` through `http-header-fields` (a
  comma-separated list: the header must not contain any).
- Reporting: `POST /Sessions/Playing` when loaded, `/Sessions/Playing/Progress` every 10 s and at each
  pause, seek or track change, `/Sessions/Playing/Stopped` at the end. The end of the file counts as
  watched.

### Embedded player

- mpv draws in a native QWidget (`wid`) of the player page (`ui/player_page.py`).
- Embedded, mpv does not go full screen by itself: its `fullscreen` property is observed and the Qt
  window follows.
- On Windows, the embedded mpv window gets neither mouse nor keyboard: the QWidget forwards them
  (`mouse`, `keydown` / `keyup`, `keypress`), which keeps mpv's shortcuts. The left click is not
  forwarded: the app uses it (pause, double click = full screen), and mpv would detect the double click
  itself, which would cancel the full screen.
- mpv's native window covers every widget of the page: the controls, the skip button and the next
  episode card are small `Tool` windows without frame or focus, placed above the video. A translucent
  window does not draw the background of its style sheet: it paints it itself.
- The controls (`ui/player_controls.py`) replace mpv's OSC. mpv sends them `time-pos`, `pause`,
  `volume`… through property observers; the commands go without waiting (`command_async`).

### Tracks

- mpv's Ids (`aid` / `sid`, numbered per type) differ from Jellyfin's `Index` (global). Jellyfin numbers
  the **external** subtitles first: for an embedded track, `Index = ff-index + number of external
  streams` (checked on the type; otherwise matched by rank). See `tracks.py` and `tests/test_tracks.py`.
- The subtitle menu has **one line per language**: its best track (`best_subtitle`: full before forced, text
  before image, hearing-impaired then commentary last). « Aucun » shows the French forced track, that
  is only the parts in another language (`off_subtitle`), whatever the audio; its entry then has the index
  of that track. French because it is the language of the app. Another audio takes the automatic
  subtitles that go with it (`subtitle_for`). The TV's native player knows none of this: the page sends
  its subtitle menu and, with each audio track, its subtitles.
- Tracks chosen by hand (title page, menu or mpv's own keys) are kept per series: `tracks.memo` keeps the
  language, title and kind of the audio and of the subtitles (`null`: « Aucun », see `subtitle_memo`), and
  `choose_streams` looks for the same language (`kept`) before applying VF / VO. They are stored on the server, in the user's
  display preferences (`/DisplayPreferences/{seriesId}?client=JellyPlayer`, `CustomPrefs.tracks`), so
  each profile has its own and every device follows. Same format in `api.py` and `web/js/api.js`; on the
  web and the TV, see `seriesChoice` (`web/js/player.js`), and the native player gives the chosen tracks
  back through `jellyNativeDone`. Without an answer from the server, playback goes on with the usual rule.
- In a browser, image subtitles are never chosen without asking (the server would convert the video): a
  text track of the same language is taken if there is one (`autoSubtitle`).
- External subtitles: `/Videos/{id}/{source}/Subtitles/{index}/Stream.{srt|ass|…}`, loaded with
  `sub-add` and found again by their file name (`external-filename`).
- Changing the **audio** track makes mpv read the file again from the current position (it does not cache
  the tracks that are not chosen, and no option allows it): about 1 s with a slow server.
- For an **embedded** subtitle, mpv even reads again from 10 s before the position. `SubtitlePrefetch`
  therefore downloads the text subtitles 10 s after the start and loads them as local files, preferred by
  `mpv_track_id`: the change is instant. The first time, the server extracts them by reading the whole
  file (hence a 10 min timeout), then keeps them in its cache.

### Opening, recap and credits

`segments.py` turns into zones the server's segments (`/MediaSegments`, given by a plugin such as Intro
Skipper) or, failing that, the chapters named "Credits", "Ending", "Générique"… in the last 20 % of the
episode. The player tells when each zone starts and ends from mpv's `time-pos` observer.

Episode started from the previous one: an opening that starts in the first 30 seconds is skipped once,
without asking (`PlayRequest.skip_intro`). On the web and the TV, `skipButtons` (`web/js/labels.js`) marks
this segment `auto` and the player, HTML or native, skips it.

## Window

- The app's bar replaces the one of Windows (`ui/titlebar.py`): a frameless window for Qt, which keeps
  Windows' styles (shadow, rounded corners, snap, animations). `WM_NCCALCSIZE` makes the whole window
  "client", `WM_NCHITTEST` puts resize borders back. Qt removes these styles when leaving full screen:
  they are put back at each state change.
- The first size and position are computed on the screen under the mouse (free area, without the
  taskbar), to stay inside the screen at 150 %.

## Executable

PyInstaller in folder mode (`JellyPlayer.spec`, `scripts/build.ps1`) with `vendor/libmpv-2.dll` and the
icon. `paths.py` finds these files from the sources or from the executable's `_internal` folder. Before
`import mpv`, the `vendor` folder is added to the DLL folders and at the head of `PATH`.

## Web version

JavaScript modules loaded as is by the browser, from `web/js/app.js`:

| File | Role |
| --- | --- |
| `app.js` | start, page to show for the address (`#/home`, `#/item/<id>`…) |
| `state.js` | what the pages share: settings kept on the device, client, current page |
| `shell.js` | top bar, bottom bar (phone: folded; iPad: always open, `ROOMY` is the only rule), « Médias » |
| `login.js`, `home.js`, `hero.js`, `grids.js`, `details.js`, `settings.js` | the pages |
| `player.js`, `profile.js` | playback, and what the browser can read; another audio track than the one the browser plays in the file (the default track, else the first one: `fileAudioIndex`, not `DefaultAudioStreamIndex`, which the server aligns on the requested track) goes through the server's stream (sound converted, video copied). `PlaybackInfo` always gets `MediaSourceId`, otherwise the server ignores the requested tracks; the menu shows the track really sent (`playedAudioIndex`) |
| `actions.js` | playing a title, quick menu of a poster, « Surprends-moi » |
| `ui.js` | posters, rows, menus, messages |
| `nav.js` | remote and keyboard: cursor and scrolling. `nextTo` takes the nearest element, middle to middle, but ↑ and ↓ never jump over one that lies straight in the way |
| `requests.js`, `discover.js`, `seerr.js`, `catalogue.js` | « Demandes »: the pages, the suggestions and their categories, the client of Seerr, the list of the categories |
| `api.js`, `labels.js`, `profiles.js`, `update.js` | Jellyfin client, texts and tracks, profiles, update of the TV app |

- `state.js` imports no page: no circular dependency. The pages call `app.route()` and `app.start()`,
  filled in by `app.js` at the start.
- Pages change with `history.pushState`, never with `location.hash`: in the Home Screen app (iOS 27), a
  change of `hash` reloads the whole page.
- From one episode to the next, `app.playNext` replaces the address and remembers the episode the player was
  opened on (`session.followed`): « Retour » turns the page of that one into the page of the last episode
  (`returnFromPlayer`). On the PC, `Shell._follow` replaces the page under the player.
- A browser may refuse what `canPlayType` announced. `load` (`player.js`) then opens the stream again at the
  same place in the next mode (`nextMode`, `profile.js`): the original file, the video copied to HLS, the video
  converted to H.264 and AAC (`AllowVideoStreamCopy: false`). The same goes for an error while playing, and for
  sound without picture after 1 s. A lost connection changes nothing. The mode that works is kept for the
  other tracks of the title. The PC (mpv) and the TV (`Engine`) never need it.
- Safari on iPad (seen on 27.2) refuses any video, even converted, that has an English `<track>` while it
  opens. There, `giveSubtitles` (`player.js`) adds the subtitles once the video has played for 1 s; elsewhere
  they are there from the start.
- `css/app.css` serves the three screens: `body.tv` for the box, `body.ios` for phone and tablet. The
  order matters: a rule further down replaces a similar one above.

## TV app

- `MainActivity` shows `web/` in a WebView and gives it `window.JellyNative` (start playback, update…).
  The pictures go through it: the page is `https`, the server `http`.
- « Épisode suivant » closes `PlayerActivity`, and the page asks the server for the next episode before opening
  another one. Meanwhile `MainActivity` covers the page with a black « Chargement… » screen, put up in
  `onActivityResult` (before the page can be seen) or by the page (`showLoading`), and removed when the next player
  covers it, on Back, or when the page has an error to show.
- `PlayerActivity` plays the film. `Engine` has two versions: `ExoEngine` (default) and `VlcEngine`. If no
  picture comes, the app tries the next mode and remembers the one that works, per film or series. If the
  chosen audio track cannot be played, `playingAudio()` gives the one really played: it is the one shown
  in the menu and sent to Jellyfin.
- The keyboard of the box opens as soon as a field has the focus, and then takes the arrows. Every field is
  therefore read-only until OK is pressed on it (`keyboardOnOk`, `nav.js`). The validation key of the keyboard
  goes on to the next field of the form; from the last one, it sends the form and the keyboard closes.
- `HevcHeaders` fixes on the fly the header of HEVC videos with 16 B-frames: the Swisscom box's decoder
  gives no picture otherwise.
- `Scrub` and `Previews`: moving in the film with the remote, and small pictures.
- `Seerr` asks Seerr for the page: see [Requests](#requests-seerr).
- `Updater` downloads a version, checks its SHA-256 and hands it to Android, which refuses an app signed
  with another key.

## Versions and updates

`ci.yml` publishes a beta (a GitHub pre-release) for each change of `main` that touches the PC or TV app;
`promote.yml` makes one stable, without building again. `scripts/release.py` gives the number (`VERSION` +
number of commits), the notes (titles of the pull requests), and says whether there is anything to
publish.

The apps ask GitHub's API directly (`jellyplayer/update.py`, `web/js/update.js`): `releases/latest` for the
stable channel, the last ten releases for the beta one. They compare the last number of the tag, and check
the file against the `digest` given by GitHub. The repository must be public: the apps have no token.

A running Windows program cannot replace its own files. The new version is unpacked in
`%LOCALAPPDATA%\JellyPlayer\update` and started from there with `--install-update <folder>`: it waits until
the `_internal` folder can be renamed (the old app is closed), copies itself, and opens the app again. On a
failure, the old version is put back. Only `JellyPlayer.exe` and `_internal` are replaced.

The phone app has no version to install: `scripts/web_autoupdate.sh` can put it online on your server at
each change of `main` ([phone-auto-update.md](phone-auto-update.md)).

## Tests

- `tests/fakes.py`: fake Jellyfin client in memory (films, series, episodes), and a fake Seerr.
- `tests/fakes_mpv.py`: fake python-mpv module that replays a scenario of events.
- `respx` simulates the server for `api.py`, and GitHub for `update.py`.
- Qt `offscreen` (`tests/conftest.py`).
- `web/tests/`: `node --test`. `android-tv/app/src/test/`: `gradlew testDebugUnitTest`.
