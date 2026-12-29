# Mise à jour automatique de l'appli téléphone

Marche à suivre pour une session Claude Code ouverte **sur le serveur Jellyfin** (Linux).
À la fin, chaque pull request fusionnée dans `main` est en ligne sur
l'adresse de l'appli téléphone en moins de 5 minutes, sans rien lancer depuis le PC.

Principe : le serveur va lui-même chercher `main` sur GitHub avec une clé **en lecture seule**
(GitHub n'entre jamais dans le réseau de la maison). Le script
[`scripts/web_autoupdate.sh`](../scripts/web_autoupdate.sh) copie `web/` dans le dossier du site,
comme le fait `python scripts/publish_home.py --web` depuis le PC. Un minuteur systemd le lance
toutes les 5 minutes.

## Règles pour Claude

- Ne toucher qu'à ce que décrit cette page : ni Jellyfin, ni Nginx Proxy Manager, ni les autres
  conteneurs ou fichiers du serveur.
- Dire ce que fait chaque commande `sudo` avant de la lancer.
- Ne jamais afficher ni copier la **clé privée** (`~/.ssh/jellyplayer_deploy`). Seule la clé
  publique (`.pub`) est montrée au propriétaire.
- Si une vérification ne donne pas le résultat attendu, s'arrêter et expliquer au lieu de
  contourner.
- Lancer tout en tant que l'utilisateur qui publie déjà le site (celui que `publish_home.py`
  utilise), noté `<utilisateur>` ici, sauf les étapes marquées `sudo`.

## 1. Vérifier le serveur

```sh
git --version            # 2.29 ou plus : le dépôt est au format SHA-256
docker ps --format '{{.Names}}  {{.Image}}'
docker inspect <conteneur de l'appli> --format '{{json .Mounts}}'
```

Attendu : un conteneur nginx sert un dossier du serveur, noté `<dossier du site>` ici (celui où
`publish_home.py --web` écrit, sous-dossier `app`), et `<utilisateur>` peut y écrire
(`ls -ld <dossier du site>/app`). Il ira dans `JELLYPLAYER_APP` à l'étape 5.

## 2. Créer la clé en lecture seule

```sh
ssh-keygen -t ed25519 -N "" -C "jellyplayer (lecture)" -f ~/.ssh/jellyplayer_deploy
cat >> ~/.ssh/config <<'EOF'

Host github-jellyplayer
  HostName github.com
  User git
  IdentityFile ~/.ssh/jellyplayer_deploy
  IdentitiesOnly yes
EOF
chmod 600 ~/.ssh/config
cat ~/.ssh/jellyplayer_deploy.pub
```

Montrer la ligne `ssh-ed25519 …` au propriétaire et **attendre** qu'il l'ait ajoutée.

## 3. Le propriétaire ajoute la clé (sur le PC)

```sh
gh repo deploy-key add jellyplayer_deploy.pub --repo DelleyAL/media-player --title "serveur Jellyfin (lecture)"
```

Ou sur GitHub : Settings › Deploy keys › Add deploy key, **sans** cocher « Allow write access ».

## 4. Cloner le dépôt

```sh
ssh -o StrictHostKeyChecking=accept-new -T github-jellyplayer   # attendu : « successfully authenticated »
mkdir -p ~/.cache/jellyplayer
git clone --bare git@github-jellyplayer:DelleyAL/media-player.git ~/.cache/jellyplayer/repo.git
```

## 5. Installer le script et le minuteur

```sh
git -C ~/.cache/jellyplayer/repo.git fetch -q origin main
git -C ~/.cache/jellyplayer/repo.git show FETCH_HEAD:scripts/web_autoupdate.sh > ~/.cache/jellyplayer/web_autoupdate.sh
chmod 755 ~/.cache/jellyplayer/web_autoupdate.sh
JELLYPLAYER_APP=<dossier du site>/app ~/.cache/jellyplayer/web_autoupdate.sh   # attendu : « Appli téléphone mise à jour : <commit> »
```

Puis, avec `sudo`, créer `/etc/systemd/system/jellyplayer-web-update.service` :

```ini
[Unit]
Description=JellyPlayer : met en ligne l'appli téléphone si main a changé
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
User=<utilisateur>
Environment=JELLYPLAYER_APP=<dossier du site>/app
ExecStart=/home/<utilisateur>/.cache/jellyplayer/web_autoupdate.sh
```

et
`/etc/systemd/system/jellyplayer-web-update.timer` :

```ini
[Unit]
Description=JellyPlayer : regarde main toutes les 5 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
```

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now jellyplayer-web-update.timer
```

## 6. Vérifier

```sh
systemctl list-timers jellyplayer-web-update.timer   # prochain passage dans moins de 5 min
journalctl -u jellyplayer-web-update -n 20           # pas d'erreur
cat ~/.cache/jellyplayer/repo.git/deployed            # le commit en ligne
git -C ~/.cache/jellyplayer/repo.git rev-parse FETCH_HEAD
curl -s <adresse de l'appli téléphone>/js/player.js | head -3
```

Le commit de `deployed` est le dernier de `main`, et la page répond. Dire au propriétaire de
recharger l'appli sur le téléphone (la fermer puis la rouvrir).

## Au quotidien

- Une PR fusionnée est en ligne au plus 5 minutes après. Le journal :
  `journalctl -u jellyplayer-web-update`.
- `publish_home.py --web` depuis le PC marche toujours (pour essayer une branche) ; la version de
  `main` revient au prochain changement de `main`.
- **Revenir en arrière** tout de suite : dans `<dossier du site>`,
  `mv app app.bad && mv app.old app`. Pour de bon : annuler la PR sur
  GitHub (« Revert »), qui sera mise en ligne à son tour.
- Le script lui-même ne se met pas à jour tout seul : s'il change dans le dépôt, refaire le
  début de l'étape 5.
- **Tout retirer** : `sudo systemctl disable --now jellyplayer-web-update.timer`, supprimer les
  deux fichiers de `/etc/systemd/system`, `~/.cache/jellyplayer` et la clé de déploiement sur
  GitHub.
