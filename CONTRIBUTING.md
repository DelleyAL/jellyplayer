# Contribuer

Les règles du projet (stack, API Jellyfin, lecture, conventions) sont dans [`CLAUDE.md`](CLAUDE.md).
Les points essentiels :

## Mise en place

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\fetch_libmpv.ps1   # pour lancer l'appli
powershell -ExecutionPolicy Bypass -File scripts\fetch_ytdlp.ps1    # bandes-annonces
```

## Avant chaque commit

```powershell
.venv\Scripts\ruff check .
.venv\Scripts\pytest -q            # ~30 s, sans serveur ni libmpv
node --test web/tests/*.test.js    # si web/ change
```

La CI (GitHub Actions) relance les deux à chaque push et pull request, puis construit
`JellyPlayer.exe` sur `main`.

## Règles

- Code et identifiants en anglais, textes de l'interface en français.
- Type hints partout. `api.py` ne dépend pas de Qt.
- Tout le HTTP hors du thread de l'interface ; les callbacks de mpv remontent vers Qt
  uniquement par des `Signal`.
- Jamais de token dans les journaux ni dans les tests. Pas de mot de passe enregistré.
- Le serveur ne doit jamais transcoder : on lit toujours `/Videos/{id}/stream?static=true`.
- Tests : faux client Jellyfin (`tests/fakes.py`), faux mpv (`tests/fakes_mpv.py`),
  `respx` pour `api.py`, Qt en mode `offscreen`.
- Petits commits, un par étape logique, message à l'impératif en anglais.

## Chaque pull request

Elle laisse le projet propre et complet : ménage du dossier, documentation à jour, rien à
moitié fait. Le détail est dans [`CLAUDE.md`](CLAUDE.md), la liste à cocher dans le modèle de
pull request. `tests/test_docs.py` vérifie que les liens de la documentation marchent et que
chaque fichier de `web/js/` est décrit dans `docs/ARCHITECTURE.md`.

## Le dépôt est privé

`main` n'est pas encore protégé : GitHub ne le permet pas pour un dépôt privé sur un compte
gratuit. Le jour où le dépôt devient public, poser la règle décrite dans
[`docs/mise-en-public.md`](docs/mise-en-public.md) (pull request obligatoire, CI verte, pas de
force-push).

## Publier une version

1. Mettre à jour `version` dans `pyproject.toml` et `jellyplayer/__init__.py`, et
   `CHANGELOG.md`.
2. `git tag v0.2.0` puis `git push origin v0.2.0` : le workflow *Release* teste, construit
   et publie `JellyPlayer-v0.2.0-windows-x64.zip` sur GitHub.
