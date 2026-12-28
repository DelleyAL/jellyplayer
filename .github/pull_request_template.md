## Quoi et pourquoi

## Ménage

- [ ] Plus de code, de style ni de fichier inutile ; un rôle par fichier
- [ ] Aucun fichier temporaire, capture ou secret dans les commits

## Documentation

- [ ] `README.md` si l'utilisateur voit un changement
- [ ] `docs/ARCHITECTURE.md` si un module ou un choix technique change
- [ ] `CHANGELOG.md`, partie « Non publié »

## Complet

- [ ] Fait sur toutes les applis concernées (PC, web, TV), ou expliqué ici
- [ ] Tests ajoutés ou mis à jour ; rien laissé à moitié

## Vérifié

- [ ] `.venv\Scripts\ruff check .`
- [ ] `.venv\Scripts\pytest -q`
- [ ] `node --test web/tests/*.test.js` si `web/` change
- [ ] `gradlew testDebugUnitTest assembleDebug` si `android-tv/` ou `web/` change
- [ ] Testé dans l'appli (lecture en Direct Play) si le lecteur ou l'interface change
