"""Réglages: language preference (VF / VO), fullscreen, hardware decoding, next episode."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from jellyplayer import config

HWDEC_CHOICES: list[tuple[str, str]] = [
    ("Automatique (recommandé)", "auto-safe"),
    ("Direct3D 11", "d3d11va"),
    ("NVIDIA (NVDEC)", "nvdec"),
    ("Désactivé (processeur)", "no"),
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

        self.vf = QRadioButton("VF — audio français, sous-titres forcés uniquement")
        self.vo = QRadioButton("VO — audio d'origine, sous-titres français")
        group = QButtonGroup(self)
        group.addButton(self.vf)
        group.addButton(self.vo)
        (self.vo if prefs.get("lang") == "vo" else self.vf).setChecked(True)
        langs = QVBoxLayout()
        langs.setSpacing(4)
        langs.addWidget(self.vf)
        langs.addWidget(self.vo)
        hint = QLabel(
            "Sans VF disponible, l'audio anglais (ou d'origine) est choisi avec les "
            "sous-titres français. Les pistes restent modifiables sur chaque fiche."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        langs.addWidget(hint)
        form.addRow("Langue", langs)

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
                "lang": "vo" if self.vo.isChecked() else "vf",
                "fullscreen": self.fullscreen.isChecked(),
                "autoplay_next": self.autoplay.isChecked(),
                "hwdec": self.hwdec.currentData(),
            }
        )
        self.cfg.save()

    def accept(self) -> None:
        self.apply()
        super().accept()
