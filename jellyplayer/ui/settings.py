"""Réglages: language preference (VF / VO), fullscreen, hardware decoding, next episode."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from jellyplayer import __version__, config, update
from jellyplayer.api import normalize_url
from jellyplayer.seerr import guess_address
from jellyplayer.ui.labels import HOME_ROWS, home_rows

HWDEC_CHOICES: list[tuple[str, str]] = [
    ("Automatique (recommandé)", "auto-safe"),
    ("Direct3D 11", "d3d11va"),
    ("NVIDIA (NVDEC)", "nvdec"),
    ("Désactivé (processeur)", "no"),
]

THEME_CHOICES: list[tuple[str, str]] = [
    ("Système", "system"),
    ("Sombre", "dark"),
    ("Clair", "light"),
]


class SettingsDialog(QDialog):
    def __init__(self, cfg: config.Config, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Réglages")
        self.setMinimumWidth(520)
        prefs = cfg.prefs

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(14)
        title = QLabel("Réglages")
        title.setObjectName("SettingsTitle")
        lay.addWidget(title)

        form = QFormLayout()
        form.setSpacing(12)

        self.vo = QRadioButton("VO — audio d'origine")
        self.vf = QRadioButton("VF — audio français (sinon anglais)")
        group = QButtonGroup(self)
        group.addButton(self.vo)
        group.addButton(self.vf)
        (self.vf if prefs.get("lang") == "vf" else self.vo).setChecked(True)
        langs = QVBoxLayout()
        langs.setSpacing(4)
        langs.addWidget(self.vo)
        langs.addWidget(self.vf)
        form.addRow("Audio", langs)

        self.subtitles = QComboBox()
        self.subtitles.addItem("Aucun", "none")
        self.subtitles.addItem(
            "Automatiques (en français quand le son ne l'est pas)", "auto"
        )
        self.subtitles.setCurrentIndex(max(self.subtitles.findData(prefs.get("subtitles")), 0))
        subs = QVBoxLayout()
        subs.setSpacing(4)
        subs.addWidget(self.subtitles)
        hint = QLabel(
            "Les passages dans une autre langue que le film restent sous-titrés en français. "
            "Les pistes restent modifiables sur chaque fiche, et dans la vidéo (# et j)."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        subs.addWidget(hint)
        form.addRow("Sous-titres", subs)

        self.theme = QComboBox()
        for label, value in THEME_CHOICES:
            self.theme.addItem(label, value)
        self.theme.setCurrentIndex(max(self.theme.findData(prefs.get("theme")), 0))
        form.addRow("Thème", self.theme)

        self.rows = QListWidget()
        self.rows.setObjectName("HomeRows")
        self.rows.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        names = dict(HOME_ROWS)
        for row_id, on in home_rows(prefs.get("home")):
            if row_id == "requests" and not prefs.get("seerr"):
                continue
            entry = QListWidgetItem(names[row_id])
            entry.setData(Qt.ItemDataRole.UserRole, row_id)
            # No drop on a row, only between two rows: a drop on a row would replace it.
            entry.setFlags((entry.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                           & ~Qt.ItemFlag.ItemIsDropEnabled)
            entry.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            self.rows.addItem(entry)
        self.rows.setFixedHeight(self.rows.sizeHintForRow(0) * self.rows.count() + 10)
        rows = QVBoxLayout()
        rows.setSpacing(4)
        rows.addWidget(self.rows)
        rows_hint = QLabel("Cocher les rangées à afficher, les glisser pour changer l'ordre.")
        rows_hint.setObjectName("Muted")
        rows.addWidget(rows_hint)
        form.addRow("Accueil", rows)

        self.seerr = QLineEdit(str(prefs.get("seerr") or ""))
        self.seerr.setPlaceholderText(guess_address(cfg.server_url))
        seerr = QVBoxLayout()
        seerr.setSpacing(4)
        seerr.addWidget(self.seerr)
        seerr_hint = QLabel("Adresse de Seerr, pour demander un film ou une série. "
                            "Vide : pas de demandes.")
        seerr_hint.setObjectName("Muted")
        seerr_hint.setWordWrap(True)
        seerr.addWidget(seerr_hint)
        form.addRow("Demandes", seerr)

        self.fullscreen = QCheckBox("Lancer la lecture en plein écran")
        self.fullscreen.setChecked(bool(prefs.get("fullscreen")))
        form.addRow("Affichage", self.fullscreen)

        self.autoplay = QCheckBox("Proposer l'épisode suivant (compte à rebours de 10 s)")
        self.autoplay.setChecked(bool(prefs.get("autoplay_next", True)))
        form.addRow("Séries", self.autoplay)

        self.hwdec = QComboBox()
        for label, value in HWDEC_CHOICES:
            self.hwdec.addItem(label, value)
        current = self.hwdec.findData(prefs.get("hwdec") or "auto-safe")
        self.hwdec.setCurrentIndex(max(current, 0))
        form.addRow("Décodage matériel", self.hwdec)

        self.beta = QCheckBox("Recevoir les versions bêta (plus récentes, moins testées)")
        self.beta.setChecked(bool(prefs.get("beta")))
        self.beta.setVisible(update.supported())
        version = QVBoxLayout()
        version.setSpacing(4)
        version.addWidget(QLabel(__version__))
        version.addWidget(self.beta)
        form.addRow("Version", version)

        lay.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("Primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def apply(self) -> None:
        """Copy the choices into the config and save it."""
        self.cfg.prefs.update(
            {
                "lang": "vf" if self.vf.isChecked() else "vo",
                "subtitles": self.subtitles.currentData(),
                "theme": self.theme.currentData(),
                "fullscreen": self.fullscreen.isChecked(),
                "autoplay_next": self.autoplay.isChecked(),
                "home": [
                    {
                        "id": entry.data(Qt.ItemDataRole.UserRole),
                        "on": entry.checkState() == Qt.CheckState.Checked,
                    }
                    for entry in (self.rows.item(i) for i in range(self.rows.count()))
                ],
                "seerr": normalize_url(self.seerr.text()),
                "hwdec": self.hwdec.currentData(),
                "beta": self.beta.isChecked(),
            }
        )
        self.cfg.save()

    def accept(self) -> None:
        self.apply()
        super().accept()
