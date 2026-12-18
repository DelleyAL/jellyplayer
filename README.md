# media-player

[![CI](https://github.com/DelleyAL/media-player/actions/workflows/ci.yml/badge.svg)](https://github.com/DelleyAL/media-player/actions/workflows/ci.yml)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)
![Windows](https://img.shields.io/badge/plateforme-Windows-0078d4.svg)

JellyPlayer : lecteur Jellyfin pour PC (Windows) qui lit tout en Direct Play via libmpv.
Spécification complète et règles : voir `CLAUDE.md`.

## Installation (Windows, PowerShell)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\fetch_libmpv.ps1   # -> vendor\libmpv-2.dll
curl.exe -o docs\openapi.json http://jellyfin.local/api-docs/openapi.json
```

## Lancer l'application

```powershell
.venv\Scripts\python -m jellyplayer
```

## Version installable (JellyPlayer.exe)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

- construit `dist\JellyPlayer\JellyPlayer.exe` (PyInstaller, un dossier d'environ 240 Mo,
  libmpv incluse ; Python n'est pas nécessaire pour le lancer) ;
- crée le raccourci **JellyPlayer** sur le Bureau (`-NoShortcut` pour ne pas le créer).

Relancer le script après chaque modification du code. Le dossier `dist\JellyPlayer` peut
être copié ailleurs (le raccourci pointe vers celui du projet). Les réglages et la
connexion restent dans `%APPDATA%\JellyPlayer\config.json` et sont partagés avec la
version lancée depuis les sources. Journal : `%LOCALAPPDATA%\JellyPlayer\logs\jellyplayer.log`.
L'icône est dessinée par `scripts\make_icon.py` (→ `assets\jellyplayer.ico`).

## CLI

```powershell
.venv\Scripts\python -m jellyplayer.cli login --server http://jellyfin.local
.venv\Scripts\python -m jellyplayer.cli libs
.venv\Scripts\python -m jellyplayer.cli ls <parentId>
.venv\Scripts\python -m jellyplayer.cli search <titre>
.venv\Scripts\python -m jellyplayer.cli play <id ou "titre"> [--fs] [--resume | --from-start]
```

Tests : `.venv\Scripts\pytest -q` (couverture : `--cov`) — lint : `.venv\Scripts\ruff check .`
(les tests de l'UI tournent sans écran ni serveur : Qt en mode `offscreen`, faux serveur
dans `tests/fakes.py`, mpv remplacé par un faux lecteur).

## Avancement

- [x] **Phase 1** — socle + CLI. Validée : AV1, H.264 et HEVC lus en Direct Play avec
  décodage matériel (d3d11va) et 0 image perdue ; le Tableau de bord affiche JellyPlayer.
- [x] **Phase 2** — reporting (start / progress toutes les 10 s et sur pause, seek ou
  changement de piste / stopped) + reprise. Validée : arrêt à 2:24:08 sur PC, reprise
  proposée à 2:24:08 dans VidHub.
- [x] **Phase 3** — UI PySide6. Validée : login (token seul enregistré), accueil (Reprendre,
  À suivre, ajouts récents par bibliothèque), grilles avec filtre, tri et chargement par
  pages, fiches (version, audio, sous-titres y compris externes, Lire / Reprendre / Depuis le
  début, vu / non vu), séries, recherche globale, historique (←, Alt+←, bouton « précédent »
  de la souris), cache d'images disque (`%LOCALAPPDATA%\JellyPlayer\cache`, purgé au-delà
  de 500 Mo), lecture intégrée à la fenêtre (page lecteur, plein écran, OSC de mpv).
- [x] **Phase 4** — validée le 18.12.2026 (reste à tester le bouton « Passer le générique »
  et les repères d'Intro Skipper après l'analyse du serveur) :
  - pistes automatiques (`tracks.choose_streams`). Par défaut : **VO** (piste `IsOriginal`,
    sinon la première non française) **sans sous-titres**. Réglable : VF (audio français,
    sinon anglais) et sous-titres « automatiques » (VF : français forcés seulement ; VO :
    français complets, SDH en dernier ; « forcé » reconnu aussi dans le titre de la piste).
    Les listes de la fiche sont pré-remplies avec ce choix et restent modifiables ;
  - **au début du générique de fin** → carte « Épisode suivant » par-dessus la vidéo,
    compte à rebours de 10 s, « Lire maintenant » (ou Entrée) / « Annuler » (ou Échap :
    on continue à regarder). Passer à la suite marque l'épisode comme vu. Sans repère de
    générique, la carte s'affiche à la fin de l'épisode. Le plein écran est conservé ;
  - **« Passer le générique » / « Passer le récap »** : bouton en bas à droite de la vidéo
    (ou Entrée) pendant le générique de début ou le récapitulatif, à partir des segments
    du plugin Intro Skipper. **À tester** quand l'analyse du serveur sera faite : sans
    segment, le bouton n'apparaît jamais ;
  - menu ☰ → **Réglages** : VO / VF, sous-titres aucun / automatiques, plein écran au lancement, épisode suivant automatique,
    décodage matériel (auto-safe, d3d11va, nvdec, désactivé).
- [x] **Phase 5** — packaging. Validée : `JellyPlayer.exe` lancé depuis le raccourci du Bureau,
  lecture en Direct Play (`scripts\build.ps1`, journal dans un fichier, icône, barre de
  titre intégrée).

## Notes techniques (découvertes en route)

- **Générique de fin** (`jellyplayer/segments.py`) : le serveur n'a pas de segments
  « Outro » (il faut un plugin de détection comme Intro Skipper ; s'il est installé, ils
  sont utilisés en priorité). Sinon on prend un chapitre nommé « Credits », « Ending »,
  « Générique », « ED »… situé dans les derniers 20 % de l'épisode (un « Credits » au
  milieu est suivi d'un épilogue). Les épisodes sans chapitres nommés (The Bear, Breaking
  Bad, Game of Thrones…) gardent la carte en fin de fichier.
- **Zones** : `segments.py` transforme segments et chapitres en zones (intro, récap,
  générique de fin) ; le lecteur signale l'entrée et la sortie de chaque zone depuis
  l'observateur `time-pos` de mpv.
- **Fenêtres par-dessus la vidéo** : la fenêtre native de mpv recouvre tous les widgets Qt
  de la page ; le bouton « Passer » et la carte du générique sont donc de petites fenêtres
  `Tool` sans bordure, sans focus, replacées en bas à droite de la vidéo. Une fenêtre
  translucide ne dessine pas le fond de sa feuille de style : la carte le peint elle-même.

- **Index des pistes** : Jellyfin numérote les sous-titres **externes en premier**, donc
  pour les pistes intégrées `Index Jellyfin = ff-index mpv + nombre de pistes externes`
  (et non `ff-index` seul comme le suppose CLAUDE.md). Voir `jellyplayer/tracks.py`.
- **httpx** efface la query string d'une URL dès qu'on passe `params=` (même vide) :
  `_request` ne passe `params` que s'il y en a, `get_bytes` découpe l'URL.
- **Sous-titres externes** : URL `/Videos/{id}/{sourceId}/Subtitles/{index}/Stream.{srt|ass…}`
  (pas d'auth requise), à charger dans mpv avec `sub-add`.
- **DNS** : `jellyfin.local` est fixé dans le fichier hosts du PC (192.0.2.30) car le
  split DNS Tailscale pour `.jellyfin.local` échouait par intermittence. Le reverse proxy route
  par nom d'hôte : l'IP seule renvoie 404.
- **UI et threads** : tout le HTTP passe par `ui/workers.py` (QThreadPool, résultats
  renvoyés au thread UI par Signals) ; la lecture complète (PlaybackInfo, boucle mpv,
  reporting) tourne dans un thread dédié (`ui/playback.py`). Fermer l'application ferme
  mpv et envoie la position finale.
- **Pistes choisies dans la fiche** : appliquées à l'événement `file-loaded`
  (`player.apply_tracks`) ; les sous-titres externes sont chargés avec `sub-add` et
  retrouvés par leur URL (`external-filename`) pour le reporting.
- **Lecteur intégré** : la vidéo s'affiche dans la fenêtre de l'application (`ui/player_page.py`) :
  mpv dessine dans un QWidget natif (`wid`). En mode intégré mpv ne peut pas passer seul en
  plein écran : on observe sa propriété `fullscreen` (f, double-clic, Échap) et la fenêtre Qt
  suit. Sous Windows, une fenêtre mpv intégrée ne reçoit **ni souris ni clavier** : le
  QWidget les transmet à mpv (`mouse`, `keydown`/`keyup`, `keypress`), ce qui fait marcher
  l'OSC (barre, volume, pistes) et les raccourcis. Pas de logo mpv au chargement
  (`force-window=no`, `osc-idlescreen=no`) : un spinner Qt s'affiche jusqu'à la vidéo.
  « ← Retour », `q`, Alt+← ou le bouton précédent de la souris arrêtent la lecture.
- **Contrôles du lecteur** (`ui/player_controls.py`) : ils remplacent l'OSC de mpv dans
  l'appli (la CLI garde l'OSC). Barre de progression (partie chargée, temps au survol,
  glisser pour se déplacer), lecture/pause, ±10 s, volume (retenu d'une lecture à
  l'autre), temps, épisode suivant, menu Audio / Sous-titres (noms Jellyfin), plein écran ;
  en plein écran, bande du haut avec « Retour » et le titre. Ce sont des fenêtres `Tool`
  translucides au-dessus de la vidéo, qui apparaissent quand la souris bouge et se masquent
  après 3 s de lecture (jamais en pause). Clic sur la vidéo = pause immédiate (un double-clic l'annule et
  passe en plein écran, comme YouTube). **Changer de piste audio** oblige mpv à relire le
  fichier sur le serveur depuis la position courante (les pistes non choisies ne sont pas
  gardées en cache, et aucune option ne le permet) : environ 1,2 s de gel ici, dont
  0,4 s avant le premier octet. « Changement de langue… » s'affiche pendant ce temps.
  Pour les **sous-titres** intégrés, mpv relit même depuis 10 s avant la position (0,6 s ou
  plus avant l'affichage) : 10 s après le début de la lecture, les sous-titres texte sont
  téléchargés (`/Videos/{id}/{source}/Subtitles/{index}/Stream.srt`) et chargés dans mpv
  comme fichiers locaux (`SubtitlePrefetch`), qui sont choisis en priorité : le
  changement est alors instantané. La première fois, le serveur extrait les sous-titres en
  relisant tout le fichier (plus de 30 s pour 1,6 Go), d'où un délai d'attente de 10 min ;
  ensuite il les garde en cache (0,4 s). Les sous-titres image (PGS) restent intégrés. mpv transmet `time-pos`, `pause`, `volume`… par `on_property` ; les commandes
  partent sans attendre (`command_async`).
- **Barre de titre** (`ui/titlebar.py`) : la barre de l'appli remplace celle de Windows.
  La fenêtre est sans cadre pour Qt mais garde les styles Windows (ombre, coins arrondis,
  Aero Snap, animations) ; `WM_NCCALCSIZE` rend toute la fenêtre « client », `WM_NCHITTEST`
  remet des bords de redimensionnement de 5 px à l'intérieur. Glisser la barre déplace la
  fenêtre (`startSystemMove`, donc snap natif), double-clic = agrandir. Qt retire ces
  styles en sortant du plein écran : ils sont remis à chaque changement d'état.
- **Rangées de l'accueil** : la molette fait défiler la page ; une rangée défile avec ses
  flèches ‹ › (au survol), Maj+molette, la molette inclinable ou le pavé tactile.
- **Fenêtre** : taille et position calculées sur l'écran sous la souris (zone libre, barre de
  titre comprise) : à 150 % sur l'écran du portable, une fenêtre fixe de 1360×860 sortait
  par le haut et ne pouvait plus être déplacée.
- Le serveur n'est joignable que depuis le réseau local : une session distante ne peut ni
  le contacter ni lancer mpv ; les tests (`respx`) n'ont pas besoin du serveur.

## Intégration continue

GitHub Actions (`.github/workflows/`) :
- **CI**, à chaque push et pull request : `ruff check`, puis les tests sous Windows avec la
  couverture (résultats JUnit et `coverage.xml` en artefacts) ; sur `main`, construction de
  `dist\JellyPlayer` (libmpv téléchargée) publiée en artefact pendant 7 jours ;
- **Release**, sur un tag `v*` : tests, construction et zip joint à une release GitHub ;
- **Dependabot** : mises à jour mensuelles des dépendances Python et des actions.

Voir [CONTRIBUTING.md](CONTRIBUTING.md) et [CHANGELOG.md](CHANGELOG.md).

## Licence

[MIT](LICENSE).
