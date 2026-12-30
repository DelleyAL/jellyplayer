# Fonctionnement interne

## Trois applis, les mêmes règles

| Appli | Code | Lecture |
| --- | --- | --- |
| PC (Windows, Mac, Linux) | `jellyplayer/`, Python et PySide6 | libmpv, fichier original |
| Téléphone, tablette, navigateur | `web/`, JavaScript sans dépendance ni étape de construction | lecteur du navigateur ; MKV : vidéo copiée en HLS par le serveur |
| Box Android TV | `android-tv/`, Java ; son interface est `web/`, copiée dans l'appli | ExoPlayer, libVLC en secours, fichier original |

Les noms de pistes et le choix VF / VO existent en Python (`ui/labels.py`, `tracks.py`) et en
JavaScript (`web/js/labels.js`) : `tests/test_web_parity.py` vérifie que les deux donnent le
même résultat. Une règle modifiée d'un côté doit l'être de l'autre.

Les sections suivantes décrivent l'appli PC ; [la version web](#version-web) et
[l'appli TV](#appli-tv) sont plus bas.

## Vue d'ensemble (PC)

```
UI (PySide6, thread principal)
 ├─ ui/workers.py     requêtes HTTP dans un QThreadPool, résultats renvoyés par Signals
 └─ ui/playback.py    un thread par lecture : PlaybackInfo, boucle mpv, reporting
       └─ player.py   libmpv (python-mpv) ; ses callbacks tournent dans le thread de mpv
api.py                client HTTP Jellyfin (httpx), sans dépendance Qt
```

Dans `ui/` : `main_window.py` est la fenêtre (connexion, « Qui regarde ? », ou l'appli),
`shell.py` l'appli une fois connecté (barre du haut, historique des pages, lecture), puis un
fichier par page (`home.py`, `grid.py`, `details.py`, `player_page.py`, `settings.py`…).
`cards.py` dessine les affiches, partout les mêmes.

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

## Profils

Un profil est un compte Jellyfin. `config.py` garde pour chacun son jeton et ses réglages
(langue, accueil…) ; il n'y a jamais de mot de passe. Changer de profil ferme la session et
sa fenêtre (`MainWindow._end_session`), puis en ouvre une autre. La version web fait de même
(`profiles.js`, `login.js`).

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
- Langue choisie à la main : `PlayRequest.audio_like` garde la piste choisie (fiche, menu ou touche
  `#` de mpv, si ce n'est pas le choix automatique) et passe à l'épisode suivant, où
  `same_language_audio` cherche la même langue avant d'appliquer VF / VO. Sur le web et la TV, c'est
  `audioLike` (`web/js/player.js`) ; le lecteur natif rend la piste choisie par `jellyNativeDone`.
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

Épisode lancé depuis le précédent : une intro qui commence dans les 30 premières secondes est
passée une fois, sans demander (`PlayRequest.skip_intro`). Sur le web et la TV, `skipButtons`
(`web/js/labels.js`) marque ce segment `auto` et le lecteur, HTML ou natif, le passe.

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

## Version web

Des modules JavaScript chargés tels quels par le navigateur, à partir de `web/js/app.js` :

| Fichier | Rôle |
| --- | --- |
| `app.js` | démarrage, page à afficher selon l'adresse (`#/home`, `#/item/<id>`…) |
| `state.js` | ce que les pages partagent : réglages gardés sur l'appareil, client, page en cours |
| `shell.js` | barre du haut, barre du bas (téléphone), « Médias » |
| `login.js`, `home.js`, `hero.js`, `grids.js`, `details.js`, `settings.js` | les pages |
| `player.js`, `profile.js` | lecture, et ce que le navigateur sait lire ; une autre piste audio que celle que le navigateur lit dans le fichier (la piste par défaut, sinon la première : `fileAudioIndex`, pas `DefaultAudioStreamIndex`, que le serveur aligne sur la piste demandée) passe par le flux du serveur (son converti, vidéo copiée). `PlaybackInfo` reçoit toujours `MediaSourceId`, sinon le serveur ignore les pistes demandées ; le menu montre la piste réellement envoyée (`playedAudioIndex`) |
| `actions.js` | lire un titre, menu rapide d'une affiche, « Surprends-moi » |
| `ui.js` | affiches, rangées, menus, messages |
| `nav.js` | télécommande et clavier : curseur et défilement |
| `api.js`, `labels.js`, `profiles.js`, `update.js` | client Jellyfin, textes et pistes, profils, mise à jour TV |

- `state.js` n'importe aucune page : pas de dépendance circulaire. Les pages appellent
  `app.route()` et `app.start()`, que `app.js` remplit au démarrage.
- On change de page avec `history.pushState`, jamais avec `location.hash` : dans l'appli de
  l'écran d'accueil (iOS 27), un changement de `hash` recharge toute la page.
- `css/app.css` sert aux trois écrans : `body.tv` pour la box, `body.ios` pour téléphone et
  tablette. L'ordre compte : une règle plus bas remplace une règle semblable plus haut.

## Appli TV

- `MainActivity` affiche `web/` dans une WebView et lui donne `window.JellyNative`
  (lancer la lecture, mettre à jour…). Les images passent par elle : la page est en `https`,
  le serveur en `http`.
- `PlayerActivity` lit le film. `Engine` a deux versions : `ExoEngine` (par défaut) et
  `VlcEngine`. Si aucune image n'arrive, l'appli passe au mode suivant et retient celui qui
  marche, par film ou par série. Si la piste audio choisie n'est pas lisible, `playingAudio()`
  donne celle que le lecteur joue vraiment : c'est elle que le menu affiche et que Jellyfin reçoit.
- `HevcHeaders` corrige à la volée l'en-tête des vidéos HEVC à 16 images B : le décodeur de la
  box Swisscom ne rend sinon aucune image.
- `Scrub` et `Previews` : déplacement dans le film avec la télécommande et petites images.
- `Updater` télécharge la version annoncée par `tv.json` et vérifie sa somme SHA-256.

## Où tournent les applis

`scripts/publish_home.py` envoie par SSH l'appli téléphone sur le serveur Jellyfin et l'appli TV
(avec `tv.json`, lu par « Mettre à jour ») là où la box la trouve. Les adresses et dossiers sont
dans `scripts/home.local.json`, propre à chacun et jamais commité.
Sur le serveur, `scripts/web_autoupdate.sh` peut aussi mettre l'appli téléphone à jour toute
seule à chaque changement de `main` ([docs/mise-a-jour-auto.md](mise-a-jour-auto.md)).

## Tests

- `tests/fakes.py` : faux client Jellyfin en mémoire (films, séries, épisodes).
- `tests/fakes_mpv.py` : faux module python-mpv qui rejoue un scénario d'évènements.
- `respx` simule le serveur pour `api.py`.
- Qt en mode `offscreen` (`tests/conftest.py`).
- `web/tests/` : `node --test`. `android-tv/app/src/test/` : `gradlew testDebugUnitTest`.
