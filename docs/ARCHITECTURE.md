# Fonctionnement interne

## Vue d'ensemble

```
UI (PySide6, thread principal)
 ├─ ui/workers.py     requêtes HTTP dans un QThreadPool, résultats renvoyés par Signals
 └─ ui/playback.py    un thread par lecture : PlaybackInfo, boucle mpv, reporting
       └─ player.py   libmpv (python-mpv) ; ses callbacks tournent dans le thread de mpv
api.py                client HTTP Jellyfin (httpx), sans dépendance Qt
```

Règle : les callbacks de mpv ne touchent jamais Qt ; ils poussent des évènements dans une
file que la boucle de `player.play()` vide, ou émettent des `Signal`. Aucun appel réseau
dans le thread de l'interface. Fermer l'application ferme mpv et envoie la position finale.

## API Jellyfin

- Authentification uniquement par l'en-tête
  `Authorization: MediaBrowser Client=…, Device=…, DeviceId=…, Version=…, Token=…`.
  Connexion par `POST /Users/AuthenticateByName` ; seuls le jeton et l'Id utilisateur sont
  enregistrés.
- `httpx` efface la query string d'une URL dès qu'on lui passe `params=` (même vide) :
  `_request` ne passe `params` que s'il y en a.
- Les erreurs de connexion (DNS, refus) sont réessayées deux fois : rien n'a été envoyé.

## Lecture

- URL : `/Videos/{id}/stream?static=true&mediaSourceId=…`, toujours le fichier original.
  `PlaybackInfo` sert seulement à obtenir les sources, les flux et le `PlaySessionId`.
- mpv reçoit l'en-tête minimal `Authorization: MediaBrowser Token="…"` par
  `http-header-fields` (une liste séparée par des virgules : l'en-tête ne doit pas en
  contenir).
- Reporting : `POST /Sessions/Playing` au chargement, `/Sessions/Playing/Progress` toutes
  les 10 s et à chaque pause, déplacement ou changement de piste, `/Sessions/Playing/Stopped`
  à la fin. Une fin de fichier compte comme vue.

### Lecteur intégré

- mpv dessine dans un QWidget natif (`wid`) de la page lecteur (`ui/player_page.py`).
- Intégré, mpv ne passe pas seul en plein écran : on observe sa propriété `fullscreen` et
  la fenêtre Qt suit.
- Sous Windows, la fenêtre de mpv intégrée ne reçoit ni souris ni clavier : le QWidget les
  transmet (`mouse`, `keydown` / `keyup`, `keypress`), ce qui garde les raccourcis de mpv.
  Le clic gauche n'est pas transmis : l'application l'utilise (pause, double-clic = plein
  écran), et mpv détecterait lui-même le double-clic, ce qui annulerait le plein écran.
- La fenêtre native de mpv recouvre tous les widgets de la page : les contrôles, le bouton
  « Passer » et la carte « Épisode suivant » sont de petites fenêtres `Tool` sans bordure
  ni focus, replacées au-dessus de la vidéo. Une fenêtre translucide ne dessine pas le fond
  de sa feuille de style : elle le peint elle-même.
- Les contrôles (`ui/player_controls.py`) remplacent l'OSC de mpv. mpv leur envoie
  `time-pos`, `pause`, `volume`… par des observateurs de propriétés ; les commandes partent
  sans attendre (`command_async`).

### Pistes

- Les Id de mpv (`aid` / `sid`, numérotés par type) diffèrent de l'`Index` Jellyfin
  (global). Jellyfin numérote les sous-titres **externes en premier** : pour une piste
  intégrée, `Index = ff-index + nombre de flux externes` (vérifié sur le type ; sinon
  correspondance par rang). Voir `tracks.py` et `tests/test_tracks.py`.
- Sous-titres externes : `/Videos/{id}/{source}/Subtitles/{index}/Stream.{srt|ass|…}`,
  chargés par `sub-add` et retrouvés par leur nom de fichier (`external-filename`).
- Changer de piste **audio** oblige mpv à relire le fichier depuis la position courante
  (il ne garde pas en cache les pistes non choisies, aucune option ne le permet) : environ
  1 s d'attente avec un serveur lent.
- Pour un sous-titre **intégré**, mpv relit même depuis 10 s avant la position.
  `SubtitlePrefetch` télécharge donc les sous-titres texte 10 s après le début et les
  charge comme fichiers locaux, choisis en priorité par `mpv_track_id` : le changement est
  instantané. La première fois, le serveur extrait les sous-titres en relisant tout le
  fichier (d'où un délai d'attente de 10 min), puis il les garde en cache.

### Intro, récap et générique

`segments.py` transforme en zones les segments du serveur (`/MediaSegments`, fournis par
un plugin comme Intro Skipper) ou, à défaut, les chapitres nommés « Credits », « Ending »,
« Générique »… situés dans les derniers 20 % de l'épisode. Le lecteur signale l'entrée et la
sortie de chaque zone depuis l'observateur `time-pos` de mpv.

## Fenêtre

- La barre de l'application remplace celle de Windows (`ui/titlebar.py`) : fenêtre sans
  cadre pour Qt, mais qui garde les styles Windows (ombre, coins arrondis, ancrage,
  animations). `WM_NCCALCSIZE` rend toute la fenêtre « client », `WM_NCHITTEST` remet des
  bords de redimensionnement. Qt retire ces styles en sortant du plein écran : ils sont
  remis à chaque changement d'état.
- Taille et position de départ calculées sur l'écran sous la souris (zone libre, barre
  des tâches exclue), pour rester dans l'écran à 150 %.

## Exécutable

PyInstaller en mode dossier (`JellyPlayer.spec`, `scripts/build.ps1`) avec
`vendor/libmpv-2.dll` et l'icône. `paths.py` trouve ces fichiers depuis les sources ou
depuis le dossier `_internal` de l'exécutable. Avant `import mpv`, le dossier `vendor` est
ajouté aux dossiers de DLL et en tête du `PATH`.

## Tests

- `tests/fakes.py` : faux client Jellyfin en mémoire (films, séries, épisodes).
- `tests/fakes_mpv.py` : faux module python-mpv qui rejoue un scénario d'évènements.
- `respx` simule le serveur pour `api.py`.
- Qt en mode `offscreen` (`tests/conftest.py`).

## Le dépôt est en SHA-256

Le dépôt git utilise le format d'objets SHA-256, que `actions/checkout` ne sait pas
récupérer : les workflows font un `git init --object-format=sha256` puis un `git fetch`
du commit avec le jeton du job.
