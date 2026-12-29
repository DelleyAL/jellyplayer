# JellyPlayer

[![CI](https://github.com/DelleyAL/jellyplayer/actions/workflows/ci.yml/badge.svg)](https://github.com/DelleyAL/jellyplayer/actions/workflows/ci.yml)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)
![Windows · Mac · Linux · Web · Android TV](https://img.shields.io/badge/plateformes-Windows%20·%20Mac%20·%20Linux%20·%20Web%20·%20Android%20TV-0078d4.svg)

Lecteur [Jellyfin](https://jellyfin.org) pour PC, téléphone, tablette et box Android TV. Sur PC
([libmpv](https://mpv.io)) et sur la box TV, il lit **tout en Direct Play** : le fichier original
est envoyé tel quel, le serveur ne transcode jamais. Sur iPhone et iPad, la vidéo est copiée
telle quelle ([détails](#iphone-et-ipad-version-web)).

Le lecteur web de Jellyfin fait transcoder le serveur dès que le navigateur ne connaît pas
un format (HEVC, AV1, DTS, TrueHD, sous-titres PGS…). Sur un serveur modeste, ça saccade.
JellyPlayer décode tout sur l'appareil et reste synchronisé avec le serveur : position, « vu » et reprise sont partagés avec les autres applications Jellyfin.

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Installation](#installation)
- [Mode d'emploi](#mode-demploi)
- [Raccourcis](#raccourcis)
- [Données enregistrées](#données-enregistrées)
- [Dépannage](#dépannage)
- [Outil en ligne de commande](#outil-en-ligne-de-commande)
- [Mac et Raspberry Pi (CM4)](#mac-et-raspberry-pi-cm4)
- [iPhone et iPad (version web)](#iphone-et-ipad-version-web)
- [Swisscom TV box (Android TV)](#swisscom-tv-box-android-tv)
- [Développement](#développement)

## Fonctionnalités

**Lecture**
- Direct Play de tous les formats que lit mpv (H.264, HEVC, AV1, HDR, DTS, TrueHD, ASS,
  PGS…), décodage matériel, cache de lecture de 512 Mo.
- Vidéo intégrée à la fenêtre, plein écran, contrôles propres à l'application : barre de
  progression (partie déjà chargée, temps au survol), ±10 s, volume (mémorisé), pistes,
  épisode suivant.
- Vitesse de lecture (0,75× à 2×) et minuteur de sommeil (15 à 90 min, ou fin du film).
- Reprise : « Reprendre à hh:mm:ss » ou « Depuis le début ».
- Synchronisation avec le serveur : début, progression toutes les 10 s (et à chaque pause,
  déplacement ou changement de piste) et position finale. La lecture apparaît en « Direct
  Play » dans le tableau de bord de Jellyfin.

**Langues et sous-titres**
- Choix automatique des pistes : **VO** (audio d'origine) ou **VF** (audio français, sinon
  anglais) ; sous-titres aucun ou automatiques (français forcés en VF, français complets en
  VO).
- Pistes modifiables sur chaque fiche avant la lecture, et pendant la lecture. Noms en
  français construits par l'appli (« Français — forcé », « Anglais — SDH », « Espagnol
  (Amérique latine) », « Anglais — 7.1 DTS-HD »…), français et anglais en tête, les autres
  langues sous « Autres langues… » quand il y en a beaucoup.
- Sous-titres externes (.srt, .ass…) pris en charge. Les sous-titres texte intégrés sont
  préchargés pour changer de sous-titre instantanément.

**Bibliothèque**
- Accueil : une bannière de titres non vus (image de fond, logo, notes, résumé, Lire /
  Plus d'infos) qui défile toutes les 8 s sur un fond teinté par le film, puis « Reprendre la
  lecture », « À suivre », « Mes médias », « Ma liste », les ajouts récents de chaque
  bibliothèque, « Parce que vous avez regardé… » et 4 rangées de genres tirées au hasard.
  Rangées et ordre au choix dans les réglages.
- **Ma liste** (les favoris Jellyfin, communs à tous les appareils) et **Surprends-moi** (un
  titre pas encore vu, au hasard).
- Clic droit sur une affiche (appui long sur téléphone) : lire, ma liste, vu / non vu, oublier
  la position.
- Grilles de posters avec filtre (texte, vu / non vu / en cours), tri (nom, date d'ajout, année, note) et chargement au fil
  du défilement ; images en cache sur le disque.
- Recherche globale (films, séries, épisodes).
- Fiches : accroche, synopsis, année, durée, notes (★ public, 🍅 Rotten Tomatoes),
  genres cliquables, réalisation, distribution avec photos (un clic : ses autres titres),
  « Vous pourriez aussi aimer », version, pistes audio et sous-titres, Lire / Reprendre /
  Depuis le début, marquer vu / non vu.
- Bandes-annonces YouTube lues dans le lecteur intégré (via yt-dlp), VF en premier ; rien
  n'est envoyé au serveur Jellyfin et le jeton n'est jamais transmis à YouTube.
- Petites animations : fondu entre les pages, affiches qui grossissent au survol, images
  qui apparaissent en fondu.

**Séries**
- Saisons et épisodes, avec la progression de chacun.
- Au début du générique de fin : carte « Épisode suivant » avec un compte à rebours de 10 s.
- Bouton « Passer le générique » / « Passer le récap » (avec le plugin serveur
  [Intro Skipper](https://github.com/intro-skipper/intro-skipper)).

**Fenêtre**
- Thème sombre, barre de titre intégrée (ancrage Windows, coins arrondis).
- Interface jamais bloquée : tout le réseau est fait en arrière-plan.

## Installation

Il faut Windows 10 ou 11 (64 bits) et un serveur Jellyfin accessible depuis le PC.

### Version prête à l'emploi

Quand une version est publiée, récupérer `JellyPlayer-vX.Y.Z-windows-x64.zip` dans les
[releases](https://github.com/DelleyAL/jellyplayer/releases), le décompresser où l'on veut
et lancer `JellyPlayer.exe`. Python n'est pas nécessaire. Chaque build de la CI est aussi
téléchargeable 7 jours depuis l'onglet Actions.

### Depuis les sources

Il faut [Python 3.12](https://www.python.org/downloads/). Dans PowerShell, depuis le dossier
du projet :

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\fetch_libmpv.ps1   # télécharge vendor\libmpv-2.dll
powershell -ExecutionPolicy Bypass -File scripts\fetch_ytdlp.ps1    # vendor\yt-dlp.exe (bandes-annonces)
.venv\Scripts\python -m jellyplayer
```

Pour construire `JellyPlayer.exe` et un raccourci sur le Bureau :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1           # -NoShortcut : sans raccourci
```

Le résultat est le dossier `dist\JellyPlayer` (environ 240 Mo, libmpv comprise). Il faut
relancer le script après chaque modification du code.

## Mode d'emploi

### Se connecter

Au premier lancement, indiquer l'adresse du serveur (par exemple
`http://jellyfin.local` ou `http://192.0.2.10:8096`), le nom d'utilisateur et le mot de
passe. Seul un jeton de connexion est enregistré, jamais le mot de passe.

### Profils

Un profil par personne : c'est un compte Jellyfin, avec ses reprises, ses vus, sa liste, sa
langue et sa page d'accueil. Pareil sur PC, téléphone et TV.

1. Créer le compte dans Jellyfin (Tableau de bord → Utilisateurs → **+**), sans droits
   d'administrateur. Pour un enfant : limite d'âge dans l'onglet Contrôle parental.
2. L'ajouter une fois sur chaque appareil : menu **☰ → Ajouter un profil…** sur PC,
   **Réglages → Profils** sur téléphone et TV.

Dès qu'il y a deux profils, « Qui regarde ? » s'affiche à l'ouverture ; ensuite, un clic sur le
nom en haut change de profil, sans mot de passe.

**Sur la TV, sans taper de mot de passe** : choisir **Se connecter avec un code**, puis taper ce
code sur un téléphone déjà connecté, dans **••• → Connecter une TV** (ou Réglages). Un administrateur peut
accepter la TV pour n'importe quel compte, les autres seulement pour eux-mêmes. (C'est le
« Quick Connect » de Jellyfin, à laisser activé dans Tableau de bord → Général.)

### Parcourir

- Les bibliothèques sont dans la barre du haut ; **Tout voir ›** ouvre une rangée de
  l'accueil en grille.
- Dans une grille : le champ **Filtrer…** et le menu de tri, la flèche ↑/↓ inverse l'ordre.
- Une rangée de l'accueil défile avec ses flèches ‹ › (au survol), Maj+molette ou le pavé
  tactile.
- **Ctrl+F** : rechercher. Le bouton **←** de la barre, Alt+← ou le bouton « précédent »
  de la souris : revenir en arrière.

### Lire

Sur la fiche d'un film ou d'un épisode, choisir si besoin la version, l'audio et les
sous-titres (pré-remplis selon les réglages), puis **▶ Lire**, **Reprendre** ou **Depuis le
début**.

Pendant la lecture, bouger la souris pour faire apparaître les contrôles ; ils se masquent
après 3 s (jamais en pause). Le bouton **Audio et sous-titres** (en bas à droite) change de
piste, le bouton **…** règle la vitesse et le minuteur. Un changement d'audio fige l'image environ une seconde, le temps que le serveur
renvoie le fichier depuis la bonne position : « Changement de langue… » s'affiche
pendant ce temps.

**← Retour**, `q`, Alt+← ou le bouton « précédent » de la souris arrêtent la lecture ; la
position est envoyée au serveur.

### Séries

À l'arrivée du générique de fin, la carte **Épisode suivant** lance la suite après 10 s :
**Lire maintenant** (Entrée) ou **Annuler** (Échap, pour regarder le générique). Sans
repère de générique, la carte apparaît à la fin de l'épisode. Passer à l'épisode suivant
marque le précédent comme vu.

Quand on enchaîne deux épisodes, un générique d'ouverture placé au tout début (dans les 30
premières secondes) est passé tout seul, sur PC, téléphone et TV. Revenir en arrière permet de
le regarder. Un épisode ouvert depuis sa fiche, ou repris en cours, garde le bouton.

Pour que la carte arrive au bon moment et que le bouton **Passer le générique** apparaisse,
installer le plugin Intro Skipper sur le serveur et laisser sa tâche d'analyse tourner
une fois. À défaut, JellyPlayer utilise les chapitres nommés « Générique », « Credits »…

### Réglages

Menu **☰ → Réglages…** :

| Réglage | Choix |
| --- | --- |
| Audio | VO (audio d'origine) ou VF (audio français, sinon anglais) |
| Sous-titres | Aucun, ou automatiques (français forcés en VF, français complets en VO) |
| Accueil | Rangées à afficher (cocher) et leur ordre (glisser) |
| Plein écran | Lancer la lecture en plein écran |
| Séries | Proposer l'épisode suivant (compte à rebours de 10 s) |
| Décodage matériel | Automatique (auto-safe), d3d11va, nvdec ou désactivé |

## Raccourcis

**Souris (pendant la lecture)**

| Action | Effet |
| --- | --- |
| Clic sur la vidéo | Pause / lecture |
| Double-clic | Plein écran |
| Molette | Volume |
| Clic sur la barre de progression, ou glisser | Aller à cet endroit |

**Clavier (pendant la lecture)**

| Touche | Effet |
| --- | --- |
| Espace, `p` | Pause / lecture |
| ← / → | Reculer / avancer de 5 s |
| ↓ / ↑ | Reculer / avancer d'1 min |
| `f` | Plein écran |
| Échap | Quitter le plein écran ; annuler l'épisode suivant |
| Entrée | Épisode suivant, ou passer le générique quand le bouton est affiché |
| `m` | Couper le son |
| `9` / `0` | Volume − / + |
| `#` | Piste audio suivante |
| `j` / `J` | Sous-titre suivant / précédent ; `v` les masque |
| `z` / `Z` | Décaler les sous-titres de −0,1 / +0,1 s |
| `[` / `]` | Ralentir / accélérer |
| `,` / `.` | Image précédente / suivante |
| `s` | Capture d'écran |
| `q` | Arrêter la lecture |

**Partout**

| Touche | Effet |
| --- | --- |
| Ctrl+F | Rechercher |
| Alt+←, bouton « précédent » de la souris | Retour |

## Données enregistrées

| Quoi | Où |
| --- | --- |
| Serveur, profils (jetons de connexion), réglages | `%APPDATA%\JellyPlayer\config.json` |
| Cache des images (purgé au-delà de 500 Mo) | `%LOCALAPPDATA%\JellyPlayer\cache` |
| Journal | `%LOCALAPPDATA%\JellyPlayer\logs\jellyplayer.log` |

Le mot de passe et le jeton ne sont jamais écrits dans le journal. La version installée
et celle lancée depuis les sources partagent ces fichiers.

## Dépannage

- **« Serveur injoignable » par intermittence** : souvent un problème de nom (DNS, VPN
  comme Tailscale). Vérifier avec `ping` ; au besoin, fixer le nom dans
  `C:\Windows\System32\drivers\etc\hosts`. Un reverse proxy qui route par nom d'hôte
  renvoie 404 si l'on utilise l'adresse IP seule.
- **Vérifier le Direct Play** : dans Jellyfin, Tableau de bord → Activité : la session
  JellyPlayer doit indiquer « Direct Play », sans transcodage.
- **Image saccadée** : essayer un autre décodage matériel dans les Réglages (d3d11va ou
  nvdec), puis regarder le journal.
- **Changer de sous-titre prend un peu de temps** pendant les 10 premières secondes, ou la
  toute première fois qu'un fichier est lu : le serveur extrait alors les sous-titres
  (parfois plusieurs minutes pour un gros fichier), ensuite c'est instantané. Les
  sous-titres image (PGS) ne sont pas préchargés.
- **Pas de bouton « Passer le générique »** : le serveur n'a pas de segments pour cet
  épisode (voir [Séries](#séries)).

## Outil en ligne de commande

Pour tester sans l'interface (la vidéo s'ouvre dans une fenêtre mpv séparée) :

```powershell
.venv\Scripts\python -m jellyplayer.cli login --server http://jellyfin.local
.venv\Scripts\python -m jellyplayer.cli libs                    # bibliothèques et leurs Id
.venv\Scripts\python -m jellyplayer.cli ls <parentId>           # contenu d'un dossier
.venv\Scripts\python -m jellyplayer.cli search <titre>
.venv\Scripts\python -m jellyplayer.cli play <Id ou "titre"> [--fs] [--resume | --from-start]
.venv\Scripts\python -m jellyplayer.cli logout
```

## Mac et Raspberry Pi (CM4)

La même appli que sur Windows tourne sur macOS et sur Linux, Raspberry Pi 4 / Compute
Module 4 compris, toujours en Direct Play avec libmpv.

```sh
git clone https://github.com/DelleyAL/jellyplayer.git && cd jellyplayer
sh scripts/install_unix.sh
```

- **Mac** (Apple silicon ou Intel) : le script installe libmpv et yt-dlp avec
  [Homebrew](https://brew.sh), Python 3.12 dans `.venv`, et crée
  `~/Applications/JellyPlayer.app`. Sur Mac, mpv ne peut pas dessiner dans la fenêtre d'une
  autre appli : la vidéo passe par l'API de rendu de mpv dans un widget OpenGL
  (`jellyplayer/ui/mpv_gl.py`), décodée par VideoToolbox. Pour l'essayer sur un autre
  système : `JELLYPLAYER_RENDER=gl`.
- **Raspberry Pi / CM4** (Raspberry Pi OS 64 bits, version Trixie ou plus récente : Qt 6
  demande une glibc récente) : le script installe `libmpv2` et `yt-dlp` avec apt et ajoute
  JellyPlayer au menu (Son et vidéo). L'appli utilise `vo=gpu` et le décodeur matériel HEVC
  du Pi (`hwdec=auto`) ; sous Wayland elle passe par XWayland pour que mpv dessine dans sa
  fenêtre.

La fenêtre garde la barre de titre du système (boutons du Mac, gestionnaire de fenêtres sous
Linux) ; le reste est identique : accueil, fiches, pistes, reprise, épisode suivant…

## iPhone et iPad (version web)

Le dossier `web/` contient la même appli en page web, sans installation : accueil avec
bannière, rangées au choix, Ma liste, fiches, séries, recherche, reprise, épisode suivant, « Passer
le générique », mêmes noms de pistes et mêmes choix VF / VO que sur le PC. Elle se pilote
aussi au clavier ou à la télécommande (flèches, OK, Retour).

**Ce que fait le serveur.** Safari ne lit pas le MKV ni le DTS. Pour ces fichiers, le
serveur **copie la vidéo telle quelle** (HEVC compris) dans un flux HLS et ne convertit que
le son si besoin : c'est léger, rien à voir avec un transcodage vidéo. Le Tableau de bord
Jellyfin affiche alors « Direct Stream ». Seuls les sous-titres image (PGS) demandent de
réencoder la vidéo : l'appli ne les choisit jamais d'elle-même et prévient avant.

**Affiches sans texte.** Sur téléphone, la bannière utilise les affiches sans titre de TMDB :
l'appareil les télécharge directement depuis `image.tmdb.org`.

**Fin d'un épisode.** Pendant le générique, le bouton devient « Épisode suivant » (téléphone et TV) ;
l'épisode quitté compte comme vu. S'il reste plus de 30 s après le générique, il y a une scène à
voir : le bouton reste « Passer le générique de fin ». Dans le plein écran de l'iPhone, c'est le
lecteur d'Apple : aucun bouton de l'appli ne peut s'y afficher.

**Sur son propre serveur** : `python scripts/publish_home.py --web` envoie la page par SSH ; les
adresses et dossiers viennent de `scripts/home.local.json`, fichier personnel jamais commité
(modèle dans `scripts/publish_home.py`). Mise à jour automatique à chaque changement de `main` :
[docs/mise-a-jour-auto.md](docs/mise-a-jour-auto.md).

**Ailleurs**, à côté de Jellyfin :

```sh
docker build -t jellyplayer-web web/
docker run -d --name jellyplayer-web --restart unless-stopped -p 8097:80 jellyplayer-web
```

Puis, sur l'iPhone ou l'iPad : ouvrir `http://<serveur>:8097` dans Safari, se connecter,
puis **Partager → Sur l'écran d'accueil**. L'appli s'ouvre alors en plein écran, comme une
appli installée. Le serveur Jellyfin autorise déjà les appels depuis une autre adresse
(CORS), rien à régler de ce côté.

Tests de la partie web : `node --test web/tests/*.test.js`.

## Swisscom TV box (Android TV)

Le dossier `android-tv/` est une appli Android TV pour la Swisscom Box (Box 21, IP2000,
TV-Box 5 : Android TV 12 avec Google Play), et toute box Android TV ou Google TV.

- **Interface** : la version web ci-dessus, incluse dans l'appli et pilotée à la
  télécommande (flèches, OK, Retour).
- **Lecture** : native, avec ExoPlayer (et libVLC en secours), qui lit **le fichier original** comme sur le PC : HEVC,
  DTS, TrueHD, sous-titres PGS… décodés par la box, sans rien demander au serveur. Position,
  « vu » et reprise sont envoyés à Jellyfin (Direct Play), « Passer le générique » et
  l'épisode suivant fonctionnent aussi.
- **Télécommande pendant la lecture**, comme sur Netflix : OK = pause ; ← / → = −10 s / +30 s,
  les appuis s'additionnent (3 fois → = +1:30) ; touche maintenue = la barre avance de plus en
  plus vite. Pendant ce temps le film est en pause et une petite image montre l'endroit : OK lit à
  cet endroit, Retour annule. ↓ = boutons (audio, sous-titres, options), ↑ = retour à la barre.
- **Petites images de la barre** : ce sont les images « Trickplay » de Jellyfin. À activer sur le
  serveur (Bibliothèques > Films / Séries > extraction des images Trickplay) ; il les fabrique
  chaque nuit pour les nouveaux titres. Sans elles, seule l'heure s'affiche.
- **Lecteur vidéo** : l'appli trouve seule celui qui marche et le retient pour chaque film ou série.
  Pour en imposer un : Réglages > Lecteur vidéo.
- **Mettre à jour** : le bouton apparaît en haut de l'accueil et dans Réglages quand le serveur
  annonce une version plus récente (`/jellyplayer/tv.json`). La première fois, Android demande d'autoriser
  JellyPlayer à installer des applis. L'appli se ferme à la fin : la rouvrir.
- **Serveur sur un autre réseau** : la box doit pouvoir l'atteindre ; sinon il faut un relais
  (un nginx sur le réseau de la box qui transmet à Jellyfin), à installer soi-même.

**Construire l'APK** (Java 17+ et le SDK Android) :

```sh
cd android-tv
./gradlew assembleRelease     # app/build/outputs/apk/release/app-release.apk
./gradlew test                # tests du mapping des pistes
```

**Publier chez soi** : `python scripts/publish_home.py --tv --notes "Nouveautés"`
envoie `dist/JellyPlayer-TV.apk` sur le serveur qui sert `/jellyplayer/tv.json` et annonce la version à l'appli TV (« Mettre à jour »).

**Installer sur la box** : l'appli n'est pas sur Google Play. Activer les options pour
développeurs de la box (Paramètres → Système → À propos → cliquer 7 fois sur « Build »),
autoriser le débogage, puis depuis le PC : `adb connect <ip-de-la-box>` et
`adb install app-release.apk`. Elle apparaît ensuite dans les applis de la box.

## Développement

```powershell
.venv\Scripts\ruff check .     # lint
.venv\Scripts\pytest -q        # tests (~30 s), --cov pour la couverture
```

Les tests n'ont besoin ni du serveur ni de libmpv : faux client Jellyfin, faux mpv, Qt en
mode `offscreen`, `respx` pour le client HTTP.

```
jellyplayer/
  api.py        client HTTP Jellyfin (sans Qt)
  player.py     libmpv : lecture, évènements, reporting
  tracks.py     correspondance pistes mpv ↔ flux Jellyfin, choix VO / VF
  segments.py   intro, récap et générique (segments ou chapitres)
  config.py     configuration et réglages
  cli.py        outil en ligne de commande
  ui/           interface PySide6 (fenêtre, pages, lecteur, contrôles)
web/            version web (iPhone, iPad), aussi l'interface de l'appli TV
android-tv/     appli Android TV : lecteur natif
tests/          tests pytest de l'appli PC et des scripts
scripts/        libmpv, exécutable, icône, mise en ligne (publish_home.py)
```

- Fonctionnement interne : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Règles et conventions : [CONTRIBUTING.md](CONTRIBUTING.md)
- Historique des versions : [CHANGELOG.md](CHANGELOG.md)
- Rendre le dépôt public (et protéger `main`) : [docs/mise-en-public.md](docs/mise-en-public.md)

GitHub Actions lance le lint et les tests à chaque push et pull request, puis construit
l'exécutable sur `main`. Pousser un tag `vX.Y.Z` publie une release avec le zip.

### Issues corrigées par Claude

Le workflow `claude-issues.yml` confie les issues à Claude (secret de dépôt
`CLAUDE_CODE_OAUTH_TOKEN`, créé avec `claude setup-token`) :

- **issue ouverte par le propriétaire du dépôt** : Claude la corrige sur la branche
  `claude/issue-N` et ouvre une pull request ; la CI la teste ;
- **issue d'un autre utilisateur** : Claude la juge d'abord, sans droit d'écriture.
  Légitime : corrigée de la même façon. Douteuse ou abusive : rien n'est modifié, le
  propriétaire est mentionné et l'issue reçoit l'étiquette `à valider` ; ajouter
  l'étiquette `claude-fix` lance la correction ;
- **commentaire du propriétaire contenant `@claude`** sur une issue : Claude reprend le
  travail avec ces consignes.

Une demande est faite par défaut sur les trois applis (PC, téléphone, TV) ; le champ « Applis »
du formulaire permet d'en choisir une seule. La CI lance les tests des trois. La correction
tourne avec le modèle Claude Opus ; sa pull request contient « Fixes #N », qui ferme l'issue
à la fusion.

Claude ne pousse jamais sur `main` et ne fusionne rien : chaque pull request attend une
relecture.

## Licence

[MIT](LICENSE)
