# Automatic update of the phone app

How to make a Linux server fetch the web version by itself. At the end, each pull request merged into
`main` is online on your phone app's address in less than 5 minutes.

The server looks at `main` on GitHub (GitHub never enters your network).
[`scripts/web_autoupdate.sh`](../scripts/web_autoupdate.sh) copies `web/` into the folder of the site, as
`python scripts/publish_home.py` does from a PC. A systemd timer starts it every 5 minutes.

Below, `<site>` is the folder served by your web server (nginx for example), and `<user>` the account
that may write in it. The app goes in `<site>/app`.

## 1. Clone the repository

```sh
mkdir -p ~/.cache/jellyplayer
git clone --bare https://github.com/DelleyAL/jellyplayer.git ~/.cache/jellyplayer/repo.git
```

## 2. Install the script

```sh
git -C ~/.cache/jellyplayer/repo.git show main:scripts/web_autoupdate.sh > ~/.cache/jellyplayer/web_autoupdate.sh
chmod 755 ~/.cache/jellyplayer/web_autoupdate.sh
JELLYPLAYER_APP=<site>/app ~/.cache/jellyplayer/web_autoupdate.sh   # « Appli téléphone mise à jour : <commit> »
```

## 3. Start it every 5 minutes

With `sudo`, create `/etc/systemd/system/jellyplayer-web-update.service`:

```ini
[Unit]
Description=JellyPlayer: puts the phone app online when main has changed
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
User=<user>
Environment=JELLYPLAYER_APP=<site>/app
ExecStart=/home/<user>/.cache/jellyplayer/web_autoupdate.sh
```

and `/etc/systemd/system/jellyplayer-web-update.timer`:

```ini
[Unit]
Description=JellyPlayer: looks at main every 5 minutes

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

## 4. Check

```sh
systemctl list-timers jellyplayer-web-update.timer   # next run in less than 5 min
journalctl -u jellyplayer-web-update -n 20           # no error
cat ~/.cache/jellyplayer/repo.git/deployed           # the commit online
```

Then close the app on the phone and open it again.

## Afterwards

- **Going back** at once: in `<site>`, `mv app app.bad && mv app.old app`. For good: revert the pull
  request on GitHub.
- The script does not update itself: if it changes in the repository, do step 2 again.
- **Removing everything**: `sudo systemctl disable --now jellyplayer-web-update.timer`, then delete the
  two files of `/etc/systemd/system` and `~/.cache/jellyplayer`.
