# media-player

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

## CLI

```powershell
.venv\Scripts\python -m jellyplayer.cli login --server http://jellyfin.local
.venv\Scripts\python -m jellyplayer.cli libs
.venv\Scripts\python -m jellyplayer.cli ls <parentId>
.venv\Scripts\python -m jellyplayer.cli search <titre>
.venv\Scripts\python -m jellyplayer.cli play <id ou "titre"> [--fs] [--resume | --from-start]
```

Tests : `.venv\Scripts\pytest -q` — lint : `.venv\Scripts\ruff check .`
(les tests de l'UI tournent sans écran ni serveur : Qt en mode `offscreen`, faux serveur
dans `tests/fakes.py`, mpv remplacé par un faux lecteur).

## Avancement

- [x] **Phase 1** — socle + CLI. Validée : AV1, H.264 et HEVC lus en Direct Play avec
  décodage matériel (d3d11va) et 0 image perdue ; le Tableau de bord affiche JellyPlayer.
- [x] **Phase 2** — reporting (start / progress toutes les 10 s et sur pause, seek ou
  changement de piste / stopped) + reprise. Validée : arrêt à 2:24:08 sur PC, reprise
  proposée à 2:24:08 dans VidHub.
- [ ] **Phase 3** — UI PySide6. **Code terminé, à valider sur le PC** : login (token seul
  enregistré), accueil (Reprendre, À suivre, ajouts récents par bibliothèque), grilles avec
  filtre, tri et chargement par pages, fiches (version, audio, sous-titres y compris
  externes, Lire / Reprendre / Depuis le début, vu / non vu), séries (saisons en onglets,
  épisodes avec progression, bouton « Lire / Reprendre SxxEyy »), recherche globale,
  historique (←, Alt+←, bouton « précédent » de la souris), cache d'images disque
  (`%LOCALAPPDATA%\JellyPlayer\cache`, purgé au-delà de 500 Mo). Session expirée →
  retour au login.
  À valider : lecture lancée depuis une fiche, piste audio / sous-titre choisis appliqués
  dans mpv, position et « vu » à jour dans l'UI après fermeture de mpv.
- [ ] Phase 4 — pistes auto VF/VO + épisode suivant + réglages.
- [ ] Phase 5 — packaging PyInstaller.

## Notes techniques (découvertes en route)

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
- **Rangées de l'accueil** : la molette fait défiler la page ; une rangée défile avec ses
  flèches ‹ › (au survol), Maj+molette, la molette inclinable ou le pavé tactile.
- Le serveur n'est joignable que depuis le réseau local : une session distante ne peut ni
  le contacter ni lancer mpv ; les tests (`respx`) n'ont pas besoin du serveur.
