"""Home page: « Reprendre », « À suivre », then the latest items of each library."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from jellyplayer.ui.grid import POSTER, THUMB, CardKind, CardView, ItemsModel

Item = dict[str, Any]

# Libraries shown in the UI (others: music, books, photos, live TV are not videos).
HIDDEN_COLLECTIONS = {"music", "books", "photos", "livetv"}


def video_libraries(views: list[Item]) -> list[Item]:
    return [v for v in views if v.get("CollectionType") not in HIDDEN_COLLECTIONS]


class Section(QWidget):
    item_activated = Signal(object)
    see_all = Signal()

    def __init__(
        self,
        session: Any,
        title: str,
        kind: CardKind,
        *,
        hide_when_empty: bool = False,
        with_see_all: bool = False,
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
        if with_see_all:
            button = QPushButton("Tout voir ›")
            button.setObjectName("Link")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(self.see_all)
            head.addWidget(button)
        head.addStretch(1)
        lay.addLayout(head)
        self.status = QLabel("Chargement…")
        self.status.setObjectName("Muted")
        lay.addWidget(self.status)
        self.model = ItemsModel(session.images, kind, parent=self)
        self.view = CardView(self.model, horizontal=True)
        self.view.item_activated.connect(self.item_activated)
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


class HomePage(QScrollArea):
    item_activated = Signal(object)
    library_requested = Signal(object)  # view

    def __init__(self, session: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        self.setWidget(body)
        self._layout = QVBoxLayout(body)
        self._layout.setContentsMargins(28, 20, 16, 28)
        self._layout.setSpacing(12)
        self._layout.addStretch(1)  # sections are inserted above it

        self.resume = self._add_section("Reprendre", THUMB, hide_when_empty=True)
        self.next_up = self._add_section("À suivre", THUMB, hide_when_empty=True)
        self.libraries: list[tuple[Item, Section]] = []
        self.verticalScrollBar().setSingleStep(40)

    def _add_section(self, title: str, kind: CardKind, **kw: Any) -> Section:
        section = Section(self.session, title, kind, **kw)
        section.item_activated.connect(self.item_activated)
        self._layout.insertWidget(self._layout.count() - 1, section)
        return section

    def _load(self, section: Section, fn: Callable[[], list[Item]]) -> None:
        self.session.run(fn, section.set_items, section.set_error, owner=section)

    def set_libraries(self, views: list[Item]) -> None:
        for _view, section in self.libraries:
            section.deleteLater()
        self.libraries = []
        for view in video_libraries(views):
            section = self._add_section(
                f"Ajouts récents — {view.get('Name', '')}", POSTER, with_see_all=True
            )
            section.see_all.connect(lambda v=view: self.library_requested.emit(v))
            self.libraries.append((view, section))
        self._load_libraries()

    def _load_libraries(self) -> None:
        client = self.session.client
        for view, section in self.libraries:
            view_id = view["Id"]
            self._load(section, lambda vid=view_id: client.latest(vid, limit=24))

    def refresh(self, _item_id: str | None = None) -> None:
        client = self.session.client
        self._load(self.resume, lambda: client.resume_items(limit=24))
        self._load(self.next_up, lambda: client.next_up(limit=24))
        self._load_libraries()
