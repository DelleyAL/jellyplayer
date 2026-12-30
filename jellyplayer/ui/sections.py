"""A titled, horizontally scrolling row of cards (home page, details pages)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from jellyplayer.ui.cards import CardKind, CardView, ItemsModel

Item = dict[str, Any]


class Section(QWidget):
    item_activated = Signal(object)
    see_all = Signal()
    quick = Signal(object, bool)  # ✓ or ✕ on the poster of a request

    def __init__(
        self,
        session: Any,
        title: str,
        kind: CardKind,
        *,
        hide_when_empty: bool = False,
        with_see_all: bool = False,
        context: str = "default",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.hide_when_empty = hide_when_empty
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        head = QHBoxLayout()
        self.title = QLabel(title)
        self.title.setObjectName("SectionTitle")
        head.addWidget(self.title)
        head.addStretch(1)
        if with_see_all:
            button = QPushButton("Tout voir ›")
            button.setObjectName("SeeAll")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(self.see_all)
            head.addWidget(button)
        lay.addLayout(head)
        self.status = QLabel("Chargement…")
        self.status.setObjectName("Muted")
        lay.addWidget(self.status)
        self.model = ItemsModel(session.images, kind, context=context, parent=self)
        self.view = CardView(self.model, horizontal=True)
        self.view.item_activated.connect(self.item_activated)
        self.view.quick.connect(self.quick)
        self.view.hide()
        lay.addWidget(self.view)

    def set_items(self, items: list[Item]) -> None:
        self.model.set_items(items)
        if items:
            self.status.hide()
            self.view.show()
            self.show()
        elif self.hide_when_empty:
            self.hide()
        else:
            self.view.hide()
            self.status.setText("Rien pour l'instant.")
            self.status.show()

    def set_error(self, exc: Exception) -> None:
        self.view.hide()
        self.status.setText(f"Impossible de charger : {exc}")
        self.status.show()
