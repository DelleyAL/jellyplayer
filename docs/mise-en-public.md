# Rendre le dépôt public

Le dépôt est privé pour l'instant. Sur un compte GitHub gratuit, un dépôt privé ne peut pas
protéger `main` : la règle ci-dessous est à poser **le jour où il devient public** (ou dès qu'il
passe sur GitHub Pro).

## Avant

- `pytest -q tests/test_no_private_data.py` passe : aucune adresse du réseau de la maison ni
  e-mail personnel dans les fichiers.
- GitHub › Settings › Emails : « Keep my email private » et « Block command line pushes that
  expose my email » cochés.

## Rendre public

GitHub › Settings du dépôt › Danger Zone › Change visibility › Public, ou :

```sh
gh repo edit DelleyAL/jellyplayer --visibility public --accept-visibility-change-consequences
```

## Juste après : protéger `main`

La règle « Protéger main » :

- toute modification passe par une pull request (aucune relecture exigée : un seul
  développeur) ;
- les quatre tests de la CI doivent être verts avant la fusion : `Lint (ruff)`,
  `Tests (Windows, Python 3.12)`, `Web app tests (node --test)`, `TV app tests (Gradle)` ;
- ni force-push ni suppression de `main`.

L'automatisation des issues n'est pas gênée : elle travaille sur des branches `claude/…` et
ouvre des pull requests. Dependabot non plus.

```sh
gh api -X POST repos/DelleyAL/jellyplayer/rulesets --input - <<'EOF'
{
  "name": "Protéger main",
  "target": "branch",
  "enforcement": "active",
  "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
  "rules": [
    {"type": "deletion"},
    {"type": "non_fast_forward"},
    {"type": "pull_request", "parameters": {
      "required_approving_review_count": 0,
      "dismiss_stale_reviews_on_push": false,
      "require_code_owner_review": false,
      "require_last_push_approval": false,
      "required_review_thread_resolution": false}},
    {"type": "required_status_checks", "parameters": {
      "strict_required_status_checks_policy": false,
      "required_status_checks": [
        {"context": "Lint (ruff)"},
        {"context": "Tests (Windows, Python 3.12)"},
        {"context": "Web app tests (node --test)"},
        {"context": "TV app tests (Gradle)"}]}}
  ]
}
EOF
```

Vérifier : `gh api repos/DelleyAL/jellyplayer/rulesets` liste « Protéger main », et un
`git push origin main` direct est refusé. Si un job de la CI change de nom (`name:` dans
`.github/workflows/ci.yml`), mettre la règle à jour, sinon plus aucune pull request ne peut
être fusionnée.

## Ensuite

- Supprimer l'ancien dépôt privé d'avant le nettoyage de l'historique, et sa sauvegarde locale :
  ils contiennent encore les anciennes adresses.
