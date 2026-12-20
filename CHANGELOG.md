# Changelog

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/).

## [Non publié]

### Ajouté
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
- Noms des pistes audio et sous-titres en français, sans codec ni « Par défaut » ; autres
  langues regroupées sous « Autres langues… ».
- Changement de sous-titre instantané : les sous-titres texte intégrés sont préchargés
  comme fichiers locaux.
- Pause immédiate au clic sur la vidéo ; « Changement de langue… » pendant le changement
  de piste audio.

### Corrigé
- Double-clic sur la vidéo : passe de nouveau en plein écran.

## [0.1.0] - 2026-12-18

Première version complète (phases 1 à 5) : lecture en Direct Play via libmpv, reporting et
reprise synchronisés avec le serveur, interface PySide6 (accueil, bibliothèques, fiches,
séries), pistes automatiques VF / VO, épisode suivant, « Passer le générique », contrôles
du lecteur, exécutable PyInstaller.
