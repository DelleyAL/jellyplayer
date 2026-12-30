# Changelog

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/).

## [Non publié]

### Retiré
- Plus aucune adresse ni donnée personnelle dans le dépôt : `publish_home.py` lit les siennes
  dans `scripts/home.local.json` (non commité) ; le relais pour la box TV n'est plus fourni ;
  adresse proposée par défaut : `http://jellyfin.local`.

### Ajouté
- Téléphone : mise à jour automatique possible sur le serveur, au plus 5 minutes après chaque
  changement de `main` (`scripts/web_autoupdate.sh`, marche à suivre dans `docs/mise-a-jour-auto.md`).
- PC, téléphone et TV (0.4.2) : en enchaînant deux épisodes, le générique d'ouverture placé au tout début
  est passé tout seul (une fois ; revenir en arrière permet de le voir).
- Profils (PC, téléphone, box TV 0.4.0) : un par personne, c'est-à-dire un compte Jellyfin, avec
  ses reprises, ses vus, sa liste, sa langue et sa page d'accueil. « Qui regarde ? » s'affiche à
  l'ouverture dès qu'il y en a deux ; le nom en haut permet de changer, sans mot de passe.
- Connexion par code (Quick Connect) : la TV affiche un code, à taper sur un téléphone déjà
  connecté dans ••• › Connecter une TV (ou Réglages).
- Téléphone : la barre du bas reste petite ; toucher l'icône de la page en cours, à gauche, l'ouvre ;
  la recherche, à droite, s'ouvre directement (masquée dans les réglages).
- Box TV (0.3.0) : bouton « Mettre à jour » dans l'appli, quand le serveur
  annonce une version plus récente (fichier vérifié avant l'installation).
- TV et téléphone : pendant le générique de fin, « Épisode suivant » lance l'épisode d'après et
  marque celui-ci comme vu ; « Passer le générique de fin » reste quand une scène suit.
- Appli téléphone sur le serveur Jellyfin ;
  `scripts/publish_home.py` envoie l'appli téléphone et l'appli TV.
- Box TV (0.3.1) : à l'ouverture, le curseur est sur « Reprendre » ; seul le bouton où il se trouve
  est blanc (bouton principal, réglages choisis, saison ouverte).
- Nouvelle présentation sur toutes les applis (téléphone, iPad, TV, PC), inspirée de VidHub :
  fond teinté par la couleur du film, bannière, « Reprendre la lecture » avec le temps et un
  bouton lecture, « Mes médias », notes sur les affiches ; barre flottante sur téléphone.
- « Ma liste » (les favoris Jellyfin), « Surprends-moi », menu rapide sur une affiche (appui
  long ou clic droit) : lire, ma liste, vu / non vu, oublier la position.
- Choix et ordre des rangées de l'accueil dans les réglages.
- Lecteur : vitesse (0,75× à 2×) et minuteur de sommeil (15 à 90 min, ou fin du film).
- Fiches : qualité du fichier (4K, HDR, HEVC, Atmos…) et heure de fin ; filtre vu / non vu /
  en cours dans les grilles.
- Version web pour iPhone et iPad (`web/`), à ajouter à l'écran d'accueil : même accueil,
  fiches, pistes et règles VF / VO ; la vidéo est copiée telle quelle par le serveur (HLS),
  seul le son est converti si besoin.
- Appli Android TV pour la Swisscom TV box (`android-tv/`) : interface web, lecture native
  du fichier original (Direct Play), télécommande.
- Box TV : menu « Image » pour choisir le lecteur vidéo ; journal de lecture (sans jeton)
  envoyé au serveur Jellyfin.
- Mac et Linux / Raspberry Pi CM4 : `scripts/install_unix.sh` ; sur Mac, vidéo dessinée par
  l'API de rendu de mpv (OpenGL).
- Accueil « vivant » : bannière de titres non vus, « Parce que vous avez regardé… »,
  rangées de genres.
- Fiches : accroche, note Rotten Tomatoes, genres cliquables, réalisation, distribution
  avec photos, « Vous pourriez aussi aimer » ; grilles par genre et par personne.
- Bandes-annonces YouTube dans le lecteur intégré (`vendor\yt-dlp.exe`,
  `scripts\fetch_ytdlp.ps1`).
- Animations : fondu des pages, survol des affiches, apparition des images.
- Intégration continue (GitHub Actions) : ruff, tests sous Windows avec couverture,
  construction de `JellyPlayer.exe` ; workflow de release sur tag ; Dependabot.
- Tests de la boucle de lecture (faux mpv) et de la CLI.
- Licence MIT.

### Modifié
- `docs/mise-en-public.md` : quoi faire le jour où le dépôt devient public, dont la règle qui
  protège `main`.
- Nouveau dépôt `DelleyAL/jellyplayer`, historique nettoyé, au format git habituel (SHA-1) : les
  workflows utilisent `actions/checkout`.
- Issues corrigées par Claude : faites par défaut sur le PC, le téléphone et la TV ; les tests de
  l'appli TV tournent aussi dans la CI.
- Issues corrigées par Claude : modèle Opus, vérification des cas d'échec sur les autres applis
  avant de les dire non touchées, et « Fixes #N » dans la pull request pour fermer l'issue.
- Grand ménage, sans changement visible : code inutilisé retiré, un fichier par page dans la
  version web et l'appli PC, documentation à jour.
- Box TV (0.2.2) : déplacer la barre met le film en pause et montre une petite image de l'endroit
  (images « Trickplay » de Jellyfin) ; le film ne bouge qu'avec OK, Retour annule.
- Box TV (0.2.2) : le bouton « Image » du lecteur est remplacé par Réglages > Lecteur vidéo,
  « Automatique » par défaut. Dans les réglages, la télécommande garde sa place après un choix.
- Box TV (0.2.1) : la barre du lecteur se déplace avec la télécommande, comme sur Netflix. Les
  appuis sur ← / → s'additionnent (−10 s / +30 s), la touche maintenue accélère, une bulle montre
  où le film va reprendre ; OK valide, Retour annule. Avant, le deuxième appui changeait de bouton.
- Noms des pistes audio et sous-titres en français, sans codec ni « Par défaut » ; autres
  langues regroupées sous « Autres langues… ».
- Changement de sous-titre instantané : les sous-titres texte intégrés sont préchargés
  comme fichiers locaux.
- Pause immédiate au clic sur la vidéo ; « Changement de langue… » pendant le changement
  de piste audio.

### Corrigé
- Téléphone : à l'épisode suivant (et en lançant un titre), la langue affichée est toujours celle
  entendue. Le serveur ignorait la piste demandée, car l'appli ne précisait pas le fichier : le
  menu disait « Japonais » et le son était en anglais.
- PC, téléphone et TV : une langue audio choisie à la main (fiche ou lecteur) est gardée pour les
  épisodes suivants, avant le réglage VF / VO. Si un épisode ne l'a pas, le réglage décide et le menu
  montre la piste réellement lue.
- Téléphone : la langue audio choisie sur la fiche (par exemple le japonais) est bien celle
  entendue, plus seulement celle affichée dans le menu : la piste du fichier est comparée à celle
  que le navigateur lit, et non à celle que renvoie le serveur. Si elle reste illisible, un message
  le dit et le menu montre la langue réellement jouée (PC et TV n'avaient pas le problème).
- Téléphone : choisir une autre langue audio (avant la lecture ou dans le lecteur) joue bien cette
  langue, au lieu de la piste par défaut du fichier ; le serveur ne convertit que le son.
- Box TV : si la langue audio choisie n'est pas lisible par la box, un message le dit et le menu
  Audio affiche la langue vraiment jouée (avant, il affichait la langue choisie).
- Box TV (0.4.1) : des appuis rapides sur ↑ ou ↓ ne font plus sauter la page en arrière ; un seul
  mouvement continu suit la télécommande, et l'accueil demande beaucoup moins de travail à la box.
- Box TV (0.4.0) : depuis la bannière, ↑ monte toujours à la barre du haut (parfois le curseur
  passait sur le bouton voisin et y restait).
- La piste « commentaires du réalisateur » n'est plus choisie quand le film a une autre piste
  (VF sur PC, web et TV), ni ses sous-titres.
- PC : des réglages abîmés (`config.json` coupé) n'empêchent plus l'appli de s'ouvrir ; le
  fichier est mis de côté et l'appli redemande la connexion. Un titre sans nom n'arrête plus
  sa fiche.
- PC : durées et notes arrondies comme sur les autres applis ; « Reste » affiché aussi pour
  la dernière minute.
- Box TV : lecture par ExoPlayer (libVLC en secours), écran noir et image figée corrigés ;
  si aucune image n'arrive, l'appli passe seule au mode suivant et retient celui qui marche
  par film ou par série.
- Box TV : HEVC encodé avec 16 images B (animes) : en-tête corrigé à la volée, le décodeur de
  la box Swisscom ne rendait aucune image.
- Box TV : affiches visibles, page à la bonne taille, barre du haut accessible à la
  télécommande, titre sélectionné mieux mis en évidence.
- Thème clair : boutons de la fenêtre visibles.
- Double-clic sur la vidéo : passe de nouveau en plein écran.

## [0.1.0] - 2026-12-18

Première version complète (phases 1 à 5) : lecture en Direct Play via libmpv, reporting et
reprise synchronisés avec le serveur, interface PySide6 (accueil, bibliothèques, fiches,
séries), pistes automatiques VF / VO, épisode suivant, « Passer le générique », contrôles
du lecteur, exécutable PyInstaller.
