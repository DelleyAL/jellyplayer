"""« Mettre à jour »: the question, the download, then the app closes and comes back."""

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QMessageBox, QProgressDialog, QWidget

from jellyplayer import update
from jellyplayer.ui import workers

log = logging.getLogger(__name__)


class Installer(QObject):
    """Downloads one version, with a progress window. `ready` once it can take over."""

    ready = Signal()
    _progress = Signal(int)

    def __init__(self, found: update.Update, parent: QWidget) -> None:
        super().__init__(parent)
        self.found = found
        self._stop = threading.Event()
        self.box = QProgressDialog("Téléchargement…", "Annuler", 0, 100, parent)
        self.box.setWindowTitle(f"Mise à jour {found.version}")
        self.box.setWindowModality(Qt.WindowModality.WindowModal)
        self.box.setAutoClose(False)
        self.box.setAutoReset(False)
        self.box.setMinimumDuration(0)
        self.box.canceled.connect(self._stop.set)
        self._progress.connect(self.box.setValue)
        self._shown = -1

    def start(self) -> None:
        self.box.show()
        workers.run(self._work, self._done, self._failed, owner=self)

    def _tell(self, percent: int) -> bool:
        if percent != self._shown:
            self._shown = percent
            self._progress.emit(percent)
        return not self._stop.is_set()

    def _work(self) -> Path:
        update.check_writable(Path(sys.executable).parent)
        return update.download(self.found, update.staging_dir(), self._tell)

    def _done(self, new: Path) -> None:
        stopped = self._stop.is_set()
        self.box.close()
        if stopped:
            return
        try:
            update.hand_over(new)
        except OSError as e:
            self._explain(e)
            return
        self.ready.emit()

    def _failed(self, exc: Exception) -> None:
        stopped = self._stop.is_set()
        self.box.close()
        if not stopped:
            self._explain(exc)

    def _explain(self, exc: Exception) -> None:
        log.warning("Mise à jour : %s", exc)
        known = isinstance(exc, update.UpdateError)
        text = str(exc) if known else "La mise à jour n'a pas marché. Réessaie dans un moment."
        QMessageBox.warning(self.box.parentWidget(), "Mise à jour", text)


def ask(found: update.Update, parent: QWidget) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle("Mise à jour")
    kind = " (bêta)" if found.beta else ""
    box.setText(f"JellyPlayer {found.version}{kind} est disponible.")
    box.setInformativeText(f"{found.notes}\n\nL'appli se ferme puis se rouvre toute seule.".strip())
    yes = box.addButton("Installer maintenant", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Plus tard", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is yes
