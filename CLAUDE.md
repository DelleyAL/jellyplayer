# JellyPlayer — lecteur Jellyfin pour PC, téléphone et TV

## Trois applis
PC (`jellyplayer/`), téléphone et tablette (`web/`), box Android TV (`android-tv/`, dont les pages sont `web/`). **Une demande vaut par défaut pour les trois**, avec le même comportement et les mêmes textes, sauf si elle en nomme une seule. Le détail de chacune est dans `docs/ARCHITECTURE.md` ; la suite de ce fichier décrit surtout l'appli PC.

## Objectif (PC)
Client Jellyfin desktop qui lit TOUT en **Direct Play via libmpv** : le fichier original est streamé, le serveur ne transcode jamais.
Pourquoi : le lecteur web Jellyfin fait transcoder le serveur dès que le navigateur ne gère pas un codec (HEVC, DTS, TrueHD, sous-titres PGS…). Le serveur est un vieux PC, donc ça saccade. VidHub (téléphone) lit le fichier original et marche parfaitement : on reproduit ce comportement.

## Contexte
- Serveur : Jellyfin en Docker sur un vieux PC Linux, accès local `http://jellyfin.local` (vérifier le port : 80 via reverse proxy ou 8096).
- Version serveur : la lire via `GET /System/Info/Public` au début de la phase 1.
- Films multi-audio : VF + VO dans le même MKV, sous-titres intégrés.
- PC : Windows 11, HP Omen 16 (RTX 3070 Ti). Shell : PowerShell.

## Stack (imposée)
- Python 3.12, `PySide6`, `python-mpv`, `httpx`, `platformdirs`, `pytest`, `respx`, `ruff`.
- venv dans `.venv`, dépendances dans `requirements.txt`.
- libmpv : `vendor/libmpv-2.dll`. Si absent : le récupérer dans la dernière release GitHub de `shinchiro/mpv-winbuild-cmake` (archive `mpv-dev-x86_64-v3-*.7z`), extraire seulement `libmpv-2.dll`.
- Avant `import mpv` : `os.add_dll_directory(vendor)` + ajouter `vendor` en tête de `PATH`.
- Packaging final : PyInstaller en mode one-folder, DLL incluse.

## Arborescence
```
jellyplayer/
  __main__.py     # python -m jellyplayer
  cli.py          # outil de test en ligne de commande (phase 1)
  config.py       # %APPDATA%\JellyPlayer\config.json : url, userId, token, deviceId, prefs
  api.py          # client HTTP Jellyfin, AUCUNE dépendance Qt
  seerr.py        # client HTTP Seerr (« Demandes »), aucune dépendance Qt
  catalogue.py    # catégories proposées dans « Demandes »
  player.py       # wrapper libmpv + reporting de lecture
  tracks.py       # mapping pistes mpv <-> MediaStreams Jellyfin
  update.py       # mise à jour de l'appli Windows depuis les releases GitHub
  ui/             # main_window.py (fenêtre), shell.py (appli connectée), une page par fichier, cards.py, theme.py
web/              # version web (iPhone, iPad), aussi l'interface de l'appli TV
android-tv/       # appli Android TV (box Swisscom), lecteur natif
scripts/          # libmpv, exécutable, icône, versions (release.py), appli téléphone (publish_home.py)
docs/ARCHITECTURE.md  # rôle de chaque partie, à tenir à jour
docs/phone-auto-update.md # mise à jour automatique de l'appli téléphone sur le serveur
tests/
vendor/           # libmpv-2.dll (non commité)
docs/openapi.json # spec du serveur (non commitée)
```

## API Jellyfin — règles strictes
- **Avant d'écrire api.py** : télécharger `GET /api-docs/openapi.json` dans `docs/` et vérifier chaque endpoint, paramètre et schéma dedans. Ne pas se fier à la mémoire ; en cas de 401/404, relire l'OpenAPI au lieu de deviner.
- **Auth** : uniquement le header
  `Authorization: MediaBrowser Client="JellyPlayer", Device="<hostname>", DeviceId="<uuid stable>", Version="<version>", Token="<token>"`.
  Les méthodes legacy sont supprimées dans les versions récentes : **pas** de `X-Emby-Token`, `X-Emby-Authorization`, `X-MediaBrowser-Token` ni `?api_key=`.
- **Login** : `POST /Users/AuthenticateByName` `{"Username": ..., "Pw": ...}` → `AccessToken`, `User.Id`. Stocker token + userId, **jamais le mot de passe**. Bouton « Se déconnecter » → `POST /Sessions/Logout`.
- Endpoints probables (à confirmer dans l'OpenAPI) :
  `/UserViews`, `/Items` (ParentId, userId, SortBy, Fields, Recursive, IncludeItemTypes, SearchTerm), `/Items/{id}`, `/UserItems/Resume`, `/Shows/NextUp`, `/Shows/{id}/Seasons`, `/Shows/{id}/Episodes`, `/Items/{id}/PlaybackInfo`, `/Items/{id}/Images/Primary`, `/Sessions/Playing`, `/Sessions/Playing/Progress`, `/Sessions/Playing/Stopped`, `/UserPlayedItems/{id}`.
- Temps : 1 s = 10 000 000 ticks.

## Lecture — le cœur du projet
- URL : `{server}/Videos/{itemId}/stream?static=true&mediaSourceId={mediaSourceId}` → fichier original.
- Ignorer `SupportsDirectPlay` / `TranscodingUrl` renvoyés par PlaybackInfo : on lit toujours le stream statique. PlaybackInfo sert seulement à obtenir `MediaSources`, `MediaStreams` et `PlaySessionId`.
- Auth côté mpv : option `http-header-fields`. C'est une liste séparée par des virgules → utiliser le header minimal **sans virgule** : `Authorization: MediaBrowser Token="<token>"`. Le valider d'abord avec `curl -I`. Repli si refusé : paramètre `&ApiKey=<token>` (pas `api_key`).
- Options mpv : `vo=gpu-next`, `hwdec=auto-safe`, `cache=yes`, `demuxer-max-bytes=512MiB`, `demuxer-readahead-secs=60`, `osc=yes`, `input-default-bindings=yes`, `input-vo-keyboard=yes`, `keep-open=no`, plein écran réglable.
- mpv est **intégré dans la fenêtre principale** (option `wid` sur un QWidget natif, page « lecteur » comme Netflix) ; le plein écran est piloté par Qt en suivant la propriété `fullscreen` de mpv. La CLI garde une fenêtre mpv séparée.
- Reprise : si `UserData.PlaybackPositionTicks > 0`, proposer « Reprendre à hh:mm:ss » / « Depuis le début » (option mpv `start`).
- Reporting (pour que la position et le « vu » se synchronisent avec VidHub et le web) :
  - `POST /Sessions/Playing` au démarrage (`ItemId`, `MediaSourceId`, `PlaySessionId`, `PlayMethod="DirectPlay"`, `PositionTicks`, `AudioStreamIndex`, `SubtitleStreamIndex`).
  - `POST /Sessions/Playing/Progress` toutes les 10 s, plus à chaque pause, seek ou changement de piste (`IsPaused` inclus).
  - `POST /Sessions/Playing/Stopped` à la fermeture de mpv, avec la position finale.
- Pistes : les ID mpv (`aid`/`sid`, numérotés par type) ≠ `Index` Jellyfin (global). Utiliser le champ `ff-index` de `track-list` (= index ffprobe = `Index` Jellyfin pour les pistes intégrées). Sous-titres externes : les traiter à part (`sub-add` avec l'URL de livraison du sous-titre). Tests unitaires obligatoires dans `tests/test_tracks.py`.
- Langues (préférence réglable, défaut VF) :
  - VF : audio `fre,fra,fr` puis `eng,en` ; sous-titres = uniquement les forcés FR, sinon aucun.
  - VO : audio d'origine ; sous-titres FR complets.
  - Appliquer après l'événement `file-loaded` en lisant `track-list`.
- Fin d'un épisode → proposer le suivant (compte à rebours de 10 s, annulable).
- Threading : les callbacks python-mpv tournent dans le thread de mpv → remonter vers Qt **uniquement** par des `Signal`. Tout le HTTP hors du thread UI (`QThreadPool`). Le reporting périodique peut utiliser un `QTimer` qui lit `time_pos` et `pause`.

## UI (PySide6, thème sombre)
- Login : URL du serveur, utilisateur, mot de passe ; test de connexion avec message d'erreur clair.
- Accueil : rangées « Reprendre » et « À suivre », puis une rangée par bibliothèque.
- Grille de posters avec cache disque des images (`%LOCALAPPDATA%\JellyPlayer\cache`), recherche, tri.
- Fiche : synopsis, année, durée, pistes audio et sous-titres disponibles, choix de piste avant lecture, Lire / Reprendre, marquer vu/non vu.
- Séries : saisons → épisodes, avec la progression affichée.
- L'UI ne doit jamais geler : chargement asynchrone et placeholders.

## Phases — s'arrêter à la fin de chaque phase et attendre validation
1. **Socle + CLI.** venv, requirements, libmpv, OpenAPI, `config.py`, `api.py`, `cli.py` avec `login`, `libs`, `ls <parentId>`, `play <itemId>`.
   Critère : un film HEVC multi-audio se lit sans saccade et le Tableau de bord Jellyfin affiche **Direct Play** (pas de transcodage).
2. **Reporting + reprise.** Critère : arrêter à 20 min sur PC, la reprise est proposée à 20 min dans VidHub.
3. **UI PySide6** complète (login, accueil, grilles, fiches, séries).
4. **Pistes auto + épisode suivant + réglages** (VF/VO, plein écran, hwdec).
5. **Packaging** : `dist\JellyPlayer\JellyPlayer.exe` + raccourci Bureau, instructions dans README.md.

## Conventions
- Dépôt public : code, commentaires, documentation, changelog, commits et PR **en anglais** ; textes de l'UI en français. Seul ce fichier reste en français.
- Versions : chaque fusion dans `main` publie une bêta, « Make a beta stable » (Actions) la rend stable. Ne jamais changer un numéro à la main (détails dans `CONTRIBUTING.md`). Le titre d'une PR est affiché aux utilisateurs dans les nouveautés.
- Type hints partout ; `ruff check` et `pytest` doivent passer avant de déclarer une phase terminée.
- `api.py` testé avec `respx` (mock httpx) : les tests ne demandent pas le serveur.
- Ne jamais logger le token. `.gitignore` : `.venv/`, `vendor/*.dll`, `docs/openapi.json`, `dist/`, `build/`, `config.json`.
- Commandes :
  - lancer : `.venv\Scripts\python -m jellyplayer`
  - CLI : `.venv\Scripts\python -m jellyplayer.cli <commande>`
  - tests : `.venv\Scripts\pytest -q`
  - lint : `.venv\Scripts\ruff check .`
- Petits commits, un par étape logique.

## Pull requests — à chaque fois, avant de l'ouvrir
Le projet doit être propre et complet après chaque PR, pas seulement après un grand ménage.
1. **Ménage du dossier** : pas de code, de style ni de fichier devenu inutile ; pas de fichier temporaire ni de capture dans le commit ; pas de fichier fourre-tout (un rôle par fichier) ; dossiers de construction vidés. Demander avant de supprimer un fichier personnel ou une branche.
2. **Documentation à jour** : `README.md` (ce que voit l'utilisateur), `docs/ARCHITECTURE.md` (modules et choix techniques), `CHANGELOG.md` (« Unreleased »), et l'arborescence ci-dessus.
3. **Complet** : la fonction marche sur les trois applis (PC, web, TV), ou la PR dit laquelle manque et pourquoi ; tests ajoutés ; rien laissé à moitié.
4. **Vérifié** : `ruff`, `pytest`, `node --test web/tests/*.test.js` et, si `android-tv/` ou `web/` change, `gradlew testDebugUnitTest assembleDebug`.

La liste à cocher est dans `.github/pull_request_template.md`.
