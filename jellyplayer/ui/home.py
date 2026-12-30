"""Home page: a banner over a page tinted by its picture, then the rows chosen in the
settings (resume, next up, libraries, my list, latest items, suggestions, genres)."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

from jellyplayer.ui import theme
from jellyplayer.ui.cards import POSTER, THUMB, CardKind
from jellyplayer.ui.hero import HeroBanner
from jellyplayer.ui.labels import home_rows, is_played
from jellyplayer.ui.request_cards import home_cards
from jellyplayer.ui.requests import quick_answer
from jellyplayer.ui.sections import Section

Item = dict[str, Any]

# Libraries shown in the UI (others: music, books, photos, live TV are not videos).
HIDDEN_COLLECTIONS = {"music", "books", "photos", "livetv"}
TITLE_TYPES = ["Movie", "Series"]
HERO_SIZE = 7
GENRE_ROWS = 4
GENRE_MIN_TITLES = 3  # a genre row needs at least this many titles
ROW_SIZE = 20


def video_libraries(views: list[Item]) -> list[Item]:
    return [v for v in views if v.get("CollectionType") not in HIDDEN_COLLECTIONS]


# -- data (worker threads: no Qt) ---------------------------------------------------------


def hero_items(client: Any) -> list[Item]:
    """Random unwatched movies and series that have a backdrop."""
    result = client.items(
        recursive=True,
        include_item_types=TITLE_TYPES,
        filters=["IsUnplayed"],
        image_types=["Backdrop"],
        sort_by=["Random"],
        fields=["Overview", "Taglines", "Genres"],
        limit=HERO_SIZE,
    )
    return list(result.get("Items") or [])


def favorite_items(client: Any) -> list[Item]:
    result = client.items(
        recursive=True,
        include_item_types=TITLE_TYPES,
        filters=["IsFavorite"],
        sort_by=["SortName"],
        limit=ROW_SIZE,
    )
    return list(result.get("Items") or [])


def surprise(client: Any) -> Item | None:
    """One unwatched movie or series at random."""
    result = client.items(
        recursive=True, include_item_types=TITLE_TYPES, filters=["IsUnplayed"],
        sort_by=["Random"], limit=1,
    )
    return next(iter(result.get("Items") or []), None)


def because_watched(client: Any, tries: int = 3) -> tuple[str, list[Item]] | None:
    """(name, similar titles) for the most recently watched title that has some."""
    played = client.items(
        recursive=True,
        include_item_types=["Movie", "Episode"],
        filters=["IsPlayed"],
        sort_by=["DatePlayed"],
        sort_order="Descending",
        limit=20,
    ).get("Items") or []
    seen: set[str] = set()
    for item in played:
        if item.get("Type") == "Episode" and item.get("SeriesId"):
            key, name = item["SeriesId"], item.get("SeriesName") or ""
        else:
            key, name = item["Id"], item.get("Name") or ""
        if key in seen:
            continue
        seen.add(key)
        similar = [i for i in client.similar(key, limit=ROW_SIZE) if i.get("Id") != key]
        if similar:
            return name, similar
        if len(seen) >= tries:
            break
    return None


def pick_genres(titles: list[Item], rng: random.Random, count: int = GENRE_ROWS) -> list[str]:
    """`count` genres drawn among the best-stocked ones (twice as many candidates)."""
    counts = Counter(g for t in titles for g in t.get("Genres") or [])
    candidates = [g for g, n in counts.most_common(2 * count) if n >= GENRE_MIN_TITLES]
    return rng.sample(candidates, min(count, len(candidates)))


def genre_rows(client: Any, rng: random.Random) -> list[tuple[str, list[Item]]]:
    """A few genres, each with up to ROW_SIZE titles, unwatched ones first."""
    titles = client.items(
        recursive=True, include_item_types=TITLE_TYPES, fields=["Genres"], limit=5000
    ).get("Items") or []
    rows: list[tuple[str, list[Item]]] = []
    for genre in pick_genres(titles, rng):
        items = client.items(
            recursive=True,
            include_item_types=TITLE_TYPES,
            genres=[genre],
            sort_by=["Random"],
            limit=ROW_SIZE,
        ).get("Items") or []
        items.sort(key=is_played)  # stable: unwatched first, random order kept
        rows.append((genre, items))
    return rows


# -- page -------------------------------------------------------------------------------


class TintedBody(QWidget):
    """Page body painted with the colour given by the banner."""

    color: QColor | None = None

    def set_color(self, color: QColor) -> None:
        if color != self.color:
            self.color = color
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        QPainter(self).fillRect(event.rect(), self.color or QColor(theme.BG))


class HomePage(QScrollArea):
    item_activated = Signal(object)
    tint_changed = Signal(object)  # QColor
    favorites_requested = Signal()
    requests_requested = Signal()  # « Tout voir » of the requests
    resume_requested = Signal(object)  # item
    library_requested = Signal(object)  # view
    genre_requested = Signal(str)
    play_requested = Signal(object)  # item, from the banner

    def __init__(
        self, session: Any, parent: QWidget | None = None, rng: random.Random | None = None
    ) -> None:
        super().__init__(parent)
        self.session = session
        self.rng = rng or random.Random()
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = TintedBody()
        self.setWidget(body)
        outer = QVBoxLayout(body)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.hero = HeroBanner(session.images)
        self.hero.play_requested.connect(self.play_requested)
        self.hero.info_requested.connect(self.item_activated)
        self.hero.tint_changed.connect(body.set_color)
        self.hero.tint_changed.connect(self.tint_changed)
        outer.addWidget(self.hero)

        rows = QWidget()
        self._layout = QVBoxLayout(rows)
        self._layout.setContentsMargins(28, 20, 16, 28)
        self._layout.setSpacing(0)
        outer.addWidget(rows)
        outer.addStretch(1)
        # One group per row of the settings; `apply_rows` orders and hides them.
        self._groups: dict[str, QWidget] = {}
        self._on: set[str] = set()
        self.apply_rows()

        self.resume = self._add_section(
            "resume", "Reprendre la lecture", THUMB, hide_when_empty=True, context="resume"
        )
        self.resume.item_activated.disconnect(self.item_activated)
        self.resume.item_activated.connect(self.resume_requested)  # a click resumes at once
        self.next_up = self._add_section("nextup", "À suivre", THUMB, hide_when_empty=True)
        self.media = self._add_section("media", "Mes médias", THUMB, hide_when_empty=True)
        self.media.item_activated.disconnect(self.item_activated)
        self.media.item_activated.connect(self.library_requested)
        self.favorites = self._add_section(
            "favorites", "Ma liste", POSTER, hide_when_empty=True, with_see_all=True
        )
        self.favorites.see_all.connect(self.favorites_requested)
        self.requests = self._add_section(
            "requests", "Demandes récentes", POSTER, hide_when_empty=True, with_see_all=True
        )
        self.requests.hide()  # until there are some
        self.requests.see_all.connect(self.requests_requested)
        self.requests.quick.connect(
            lambda item, accept: quick_answer(self.requests, session, item, accept)
        )
        session.requests_changed.connect(self._load_requests)
        self.because = self._add_section(
            "because", "Parce que vous avez regardé…", POSTER, hide_when_empty=True
        )
        self.libraries: list[tuple[Item, Section]] = []
        self.genre_sections: list[tuple[str, Section]] = []
        self.verticalScrollBar().setSingleStep(40)
        self._load_discovery()

    def apply_rows(self) -> None:
        """Order and visibility of the rows, from the settings."""
        rows = home_rows(self.session.cfg.prefs.get("home"))
        self._on = {row_id for row_id, on in rows if on}
        for row_id, on in rows:
            group = self._groups.get(row_id)
            if group is None:
                group = self._groups[row_id] = QWidget()
                lay = QVBoxLayout(group)
                lay.setContentsMargins(0, 0, 0, 0)
                lay.setSpacing(0)
            self._layout.removeWidget(group)
            self._layout.addWidget(group)
            group.setVisible(on)

    def _add_section(
        self, group: str, title: str, kind: CardKind, **kw: Any
    ) -> Section:
        section = Section(self.session, title, kind, **kw)
        section.layout().setContentsMargins(0, 0, 0, 14)
        section.item_activated.connect(self.item_activated)
        self._groups[group].layout().addWidget(section)
        return section

    def _load(self, section: Section, fn: Callable[[], list[Item]]) -> None:
        self.session.run(fn, section.set_items, section.set_error, owner=section)

    def set_libraries(self, views: list[Item]) -> None:
        for _view, section in self.libraries:
            section.deleteLater()
        self.libraries = []
        self.media.set_items(video_libraries(views))
        for view in video_libraries(views):
            section = self._add_section(
                "latest", view.get("Name") or "", POSTER, with_see_all=True,
            )
            section.see_all.connect(lambda v=view: self.library_requested.emit(v))
            self.libraries.append((view, section))
        self._load_libraries()

    def _load_libraries(self) -> None:
        if "latest" not in self._on:
            return
        client = self.session.client
        for view, section in self.libraries:
            view_id = view["Id"]
            self._load(section, lambda vid=view_id: client.latest(vid, limit=24))

    # -- discovery: banner and genres are drawn once per opening of the app ------------

    def _load_discovery(self) -> None:
        client, rng = self.session.client, self.rng
        self.session.run(lambda: hero_items(client), self.hero.set_items,
                         lambda _e: self.hero.hide(), owner=self)
        self._genres_loaded = "genres" in self._on
        if self._genres_loaded:
            self.session.run(lambda: genre_rows(client, rng), self._set_genre_rows,
                             lambda _e: None, owner=self)

    def on_prefs_changed(self) -> None:
        self.apply_rows()
        self.hero.tint_changed.emit(self.hero.tint)  # the theme may have changed
        self.refresh()
        if "genres" in self._on and not self._genres_loaded:
            self._load_discovery()

    def _set_genre_rows(self, rows: list[tuple[str, list[Item]]]) -> None:
        for _genre, section in self.genre_sections:
            section.deleteLater()
        self.genre_sections = []
        for genre, items in rows:
            if not items:
                continue
            section = self._add_section(
                "genres", genre, POSTER, hide_when_empty=True, with_see_all=True
            )
            section.see_all.connect(lambda g=genre: self.genre_requested.emit(g))
            section.set_items(items)
            self.genre_sections.append((genre, section))

    def _set_because(self, result: tuple[str, list[Item]] | None) -> None:
        if result is None:
            self.because.set_items([])
            return
        name, items = result
        self.because.title.setText(f"Parce que vous avez regardé {name}")
        self.because.set_items(items)

    def _load_requests(self) -> None:
        seerr = self.session.seerr
        if seerr is None:
            self.requests.set_items([])
        elif "requests" in self._on:  # no row when Seerr is off: the « Demandes » page tells why
            self.session.run(lambda: home_cards(seerr), self.requests.set_items,
                             lambda _e: self.requests.set_items([]), owner=self.requests)

    def refresh(self, _item_id: str | None = None) -> None:
        client = self.session.client
        if "resume" in self._on:
            self._load(self.resume, lambda: client.resume_items(limit=24))
        if "nextup" in self._on:
            self._load(self.next_up, lambda: client.next_up(limit=24))
        if "favorites" in self._on:
            self._load(self.favorites, lambda: favorite_items(client))
        self._load_requests()
        if "because" in self._on:
            self.session.run(lambda: because_watched(client), self._set_because,
                             lambda _e: self.because.set_items([]), owner=self.because)
        self._load_libraries()
