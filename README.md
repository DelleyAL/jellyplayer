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

## CLI

```powershell
.venv\Scripts\python -m jellyplayer.cli login --server http://jellyfin.local
.venv\Scripts\python -m jellyplayer.cli libs
.venv\Scripts\python -m jellyplayer.cli ls <parentId>
.venv\Scripts\python -m jellyplayer.cli search <titre>
.venv\Scripts\python -m jellyplayer.cli play <id ou "titre"> [--fs] [--resume | --from-start]
```

Tests : `.venv\Scripts\pytest -q` — lint : `.venv\Scripts\ruff check .`

## Avancement

- [x] **Phase 1** — socle + CLI. Validée : AV1, H.264 et HEVC lus en Direct Play avec
  décodage matériel (d3d11va) et 0 image perdue ; le Tableau de bord affiche JellyPlayer.
- [x] **Phase 2** — reporting (start / progress toutes les 10 s et sur pause, seek ou
  changement de piste / stopped) + reprise. Validée : arrêt à 2:24:08 sur PC, reprise
  proposée à 2:24:08 dans VidHub.
- [ ] **Phase 3** — UI PySide6. En cours : méthodes d'API ajoutées et testées (`resume_items`,
  `next_up`, `latest`, `seasons`, `episodes`, `set_played`, `image_url`, `get_bytes`,
  `subtitle_url`). Reste : `jellyplayer/ui/` (theme, login, main_window, grid, details),
  cache d'images, lecture lancée depuis l'UI dans un thread, `__main__.py` qui lance l'UI.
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
- Le serveur n'est joignable que depuis le réseau local : une session distante ne peut ni
  le contacter ni lancer mpv ; les tests (`respx`) n'ont pas besoin du serveur.
