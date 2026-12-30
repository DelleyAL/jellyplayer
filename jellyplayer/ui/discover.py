"""What « Demandes » suggests, like the first page of Seerr: rows of films, series, genres, studios
and networks, and the page of each one with everything in it."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from jellyplayer.catalogue import ROWS
from jellyplayer.seerr import Discovered, is_tiles
from jellyplayer.ui.cards import POSTER, TILE, CardView, ItemsModel
from jellyplayer.ui.request_cards import category_card, request_card, tile_cards
from jellyplayer.ui.sections import Section

Item = dict[str, Any]


def follow_states(session: Any, model: ItemsModel) -> None:
    """A title requested or decided elsewhere shows its new state here too."""
    session.title_changed.connect(
        lambda title: model.update_item({k: v for k, v in request_card(title).items()
                                         if k in ("Id", "State")}))


class DiscoverRows(QWidget):
    """One row for each category, each loaded on its own."""

    item_activated = Signal(object)

    def __init__(self, session: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.sections: dict[str, Section] = {}
        seerr = session.seerr
        for key, title in ROWS if seerr is not None else []:
            tiles = is_tiles(key)
            section = Section(session, title, TILE if tiles else POSTER, hide_when_empty=True,
                              with_see_all=True)
            section.item_activated.connect(self.item_activated)
            section.see_all.connect(
                lambda k=key, t=title: self.item_activated.emit(category_card(k, t)))
            if not tiles:
                follow_states(session, section.model)
            self.sections[key] = section
            lay.addWidget(section)

            def load(key: str = key, tiles: bool = tiles) -> list[Item]:
                if tiles:
                    return tile_cards(seerr, key)
                return [request_card(t) for t in seerr.discover(key).titles]

            session.run(load, section.set_items, section.set_error, owner=section)


class CategoryPage(QWidget):
    """Everything in a category, page after page, or all the genres, studios or networks."""

    item_activated = Signal(object)

    def __init__(self, session: Any, category: Item, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.key = category["Id"]
        self._next: int | None = 1  # page to ask for; None: that was all
        self._loading = False
        self._seen: set[str] = set()  # the lists of TMDB move: a title may come twice
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 20, 16, 0)
        lay.setSpacing(12)
        self.title_label = QLabel(category["Name"])
        self.title_label.setObjectName("PageTitle")
        lay.addWidget(self.title_label)
        self.status = QLabel("Chargement…")
        self.status.setObjectName("Status")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.status)
        tiles = is_tiles(self.key)
        self.model = ItemsModel(session.images, TILE if tiles else POSTER, parent=self)
        self.view = CardView(self.model)
        self.view.item_activated.connect(self.item_activated)
        lay.addWidget(self.view, 1)
        seerr = session.seerr
        if seerr is None:
            self._tell("Les demandes sont désactivées dans les réglages.")
        elif tiles:
            self._next = None
            session.run(lambda: tile_cards(seerr, self.key), self._add, self._failed, owner=self)
        else:
            follow_states(session, self.model)
            self.view.near_end.connect(self._fetch_more)
            self._fetch_more()

    def _tell(self, text: str) -> None:
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def _failed(self, exc: Exception) -> None:
        self._loading = False
        self._tell(str(exc))

    def _add(self, cards: list[Item]) -> None:
        fresh = []
        for card in cards:
            if card["Id"] not in self._seen:
                self._seen.add(card["Id"])
                fresh.append(card)
        self.model.append_items(fresh)
        self._tell("" if self.model.rowCount() or self._next else "Rien ici.")

    def _fetch_more(self) -> None:
        seerr, page = self.session.seerr, self._next
        if self._loading or page is None or seerr is None:
            return
        self._loading = True

        def done(found: Discovered) -> None:
            self._loading = False
            self._next = page + 1 if found.more else None
            if found.name:
                self.title_label.setText(found.name)
            self._add([request_card(t) for t in found.titles])
            QTimer.singleShot(0, self._fill_viewport)

        self.session.run(lambda: seerr.discover(self.key, page), done, self._failed, owner=self)

    def _fill_viewport(self) -> None:
        """One page of Seerr (20 titles) may not fill a large window."""
        bar = self.view.verticalScrollBar()
        if bar.value() >= bar.maximum() - 2 * self.view.gridSize().height():
            self._fetch_more()
