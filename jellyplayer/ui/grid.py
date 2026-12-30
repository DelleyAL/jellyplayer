"""Library, folder and search pages: a grid of cards with filter and sort."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import (
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from jellyplayer.api import JellyfinError
from jellyplayer.ui.cards import POSTER, CardView, ItemsModel
from jellyplayer.ui.request_cards import missing_cards
from jellyplayer.ui.sections import Section

Item = dict[str, Any]
PAGE_SIZE = 120

SORTS: list[tuple[str, list[str], str]] = [
    ("Nom", ["SortName"], "Ascending"),
    ("Date d'ajout", ["DateCreated", "SortName"], "Descending"),
    ("Année", ["ProductionYear", "SortName"], "Descending"),
    ("Note", ["CommunityRating", "SortName"], "Descending"),
]


# Seen / not seen choice: label, Jellyfin filters.
FILTERS: list[tuple[str, list[str]]] = [
    ("Tous", []),
    ("Non vus", ["IsUnplayed"]),
    ("Vus", ["IsPlayed"]),
    ("En cours", ["IsResumable"]),
]


def library_query(view: Item) -> dict[str, Any]:
    """Item query showing a library's content (movies, series, or plain folders)."""
    ctype = view.get("CollectionType")
    if ctype == "movies":
        return {"include_item_types": ["Movie"], "recursive": True}
    if ctype == "tvshows":
        return {"include_item_types": ["Series"], "recursive": True}
    return {}


class GridPage(QWidget):
    """Poster grid of a library, a folder or search results, with filter and sort."""

    item_activated = Signal(object)

    def __init__(
        self,
        session: Any,
        title: str,
        *,
        parent_id: str | None = None,
        include_item_types: list[str] | None = None,
        recursive: bool | None = None,
        search_term: str | None = None,
        genres: list[str] | None = None,
        person_ids: list[str] | None = None,
        filters: list[str] | None = None,
        show_tools: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self.parent_id = parent_id
        self.genres = genres
        self.person_ids = person_ids
        self.filters = filters or []
        self.include_item_types = include_item_types
        self.recursive = recursive
        self.search_term = search_term
        self._generation = 0
        self._loading = False
        self._total: int | None = None
        self._sort_index = 0
        self._descending = SORTS[0][2] == "Descending"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 16, 0)
        layout.setSpacing(12)

        header = QHBoxLayout()
        self.title_label = QLabel(title)
        self.title_label.setObjectName("PageTitle")
        self.count_label = QLabel("")
        self.count_label.setObjectName("Muted")
        header.addWidget(self.title_label)
        header.addSpacing(10)
        header.addWidget(self.count_label, 0, Qt.AlignmentFlag.AlignBottom)
        header.addStretch(1)

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filtrer…")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setFixedWidth(220)
        self.seen_combo = QComboBox()
        for label, _filters in FILTERS:
            self.seen_combo.addItem(label)
        self.sort_combo = QComboBox()
        for label, _, _ in SORTS:
            self.sort_combo.addItem(label)
        self.order_button = QToolButton()
        self.order_button.setToolTip("Inverser l'ordre")
        self._update_order_button()
        if show_tools:
            header.addWidget(self.filter_edit)
            header.addWidget(self.seen_combo)
            header.addWidget(self.sort_combo)
            header.addWidget(self.order_button)
        else:
            for w in (self.filter_edit, self.seen_combo, self.sort_combo, self.order_button):
                w.hide()
        layout.addLayout(header)

        self.status = QLabel("Chargement…")
        self.status.setObjectName("Status")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.status)

        self.model = ItemsModel(session.images, POSTER, parent=self)
        self.view = CardView(self.model)
        self.view.item_activated.connect(self.item_activated)
        self.view.near_end.connect(self._fetch_more)
        layout.addWidget(self.view, 1)

        seerr = session.seerr
        if search_term and seerr is not None:
            self.missing = Section(session, "Pas dans ta médiathèque", POSTER, hide_when_empty=True)
            self.missing.hide()
            self.missing.item_activated.connect(self.item_activated)
            layout.addWidget(self.missing)
            session.run(lambda: missing_cards(seerr, search_term), self.missing.set_items,
                        lambda _e: None, owner=self.missing)
            layout.addStretch(0)  # under the row when the library has nothing

        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(300)
        self._filter_timer.timeout.connect(self.reload)
        self.filter_edit.textChanged.connect(lambda _t: self._filter_timer.start())
        self.seen_combo.currentIndexChanged.connect(lambda _i: self.reload())
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        self.order_button.clicked.connect(self._toggle_order)

        self.reload()

    # -- query ------------------------------------------------------------------------

    def _on_sort_changed(self, index: int) -> None:
        self._sort_index = index
        self._descending = SORTS[index][2] == "Descending"
        self._update_order_button()
        self.reload()

    def _toggle_order(self) -> None:
        self._descending = not self._descending
        self._update_order_button()
        self.reload()

    def _update_order_button(self) -> None:
        self.order_button.setText("↓" if self._descending else "↑")

    def _query(self, start: int) -> dict[str, Any]:
        term = self.search_term or self.filter_edit.text().strip() or None
        return {
            "parent_id": self.parent_id,
            "recursive": True if term and self.parent_id else self.recursive,
            "include_item_types": self.include_item_types,
            "sort_by": SORTS[self._sort_index][1],
            "sort_order": "Descending" if self._descending else "Ascending",
            "search_term": term,
            "start_index": start,
            "limit": PAGE_SIZE,
            "genres": self.genres,
            "person_ids": self.person_ids,
            "filters": (self.filters + FILTERS[self.seen_combo.currentIndex()][1]) or None,
        }

    def reload(self) -> None:
        self._generation += 1
        self._loading = False
        self._total = None
        self.model.clear()
        self._set_status("Chargement…")
        self._fetch_more()

    def _fetch_more(self) -> None:
        loaded = self.model.rowCount()
        if self._loading or (self._total is not None and loaded >= self._total):
            return
        self._loading = True
        gen = self._generation
        query = self._query(loaded)
        client = self.session.client
        self.session.run(
            lambda: client.items(**query),
            lambda result: self._on_page(gen, result),
            lambda exc: self._on_error(gen, exc),
            owner=self,
        )

    def _on_page(self, gen: int, result: dict[str, Any]) -> None:
        if gen != self._generation:
            return
        self._loading = False
        items = result.get("Items") or []
        self._total = int(result.get("TotalRecordCount", len(items)))
        if not items:
            self._total = self.model.rowCount()
        self.model.append_items(items)
        n = self._total
        self.count_label.setText(f"{n} élément{'s' if n > 1 else ''}")
        self.view.setVisible(self.search_term is None or self.model.rowCount() > 0)
        if self.model.rowCount() == 0:
            self._set_status("Aucun résultat." if self._query(0)["search_term"] else "Vide.")
        else:
            self._set_status(None)
            # A page may not fill a large window: keep loading until it scrolls.
            QTimer.singleShot(0, self._fill_viewport)

    def _fill_viewport(self) -> None:
        bar = self.view.verticalScrollBar()
        if bar.maximum() == 0 or bar.value() >= bar.maximum() - 2 * self.view.gridSize().height():
            self._fetch_more()

    def _set_status(self, text: str | None, *, error: bool = False) -> None:
        if text is None:
            self.status.hide()
            return
        self.status.setText(text)
        self.status.setObjectName("Error" if error else "Status")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.show()

    def _on_error(self, gen: int, exc: Exception) -> None:
        if gen != self._generation:
            return
        self._loading = False
        msg = str(exc) if isinstance(exc, JellyfinError) else f"Erreur : {exc}"
        self._set_status(msg, error=True)

    def refresh(self, item_id: str | None = None) -> None:
        """Update one item's user data (played / progress) without reloading the grid."""
        if item_id and "IsFavorite" in self.filters:  # a title joined or left the list
            self.reload()
            return
        if not item_id:
            return
        if not any(it.get("Id") == item_id for it in self.model.items):
            return
        client = self.session.client
        self.session.run(lambda: client.item(item_id), self.model.update_item, owner=self)
