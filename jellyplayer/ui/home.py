"""Home page: a banner, « Reprendre », « À suivre », « Parce que vous avez regardé… »,
the latest items of each library, then a few genres."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

from jellyplayer.ui.grid import POSTER, THUMB, CardKind
from jellyplayer.ui.hero import HeroBanner
from jellyplayer.ui.labels import is_played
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


class HomePage(QScrollArea):
    item_activated = Signal(object)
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
        body = QWidget()
        self.setWidget(body)
        outer = QVBoxLayout(body)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.hero = HeroBanner(session.images)
        self.hero.play_requested.connect(self.play_requested)
        self.hero.info_requested.connect(self.item_activated)
        outer.addWidget(self.hero)

        rows = QWidget()
        self._layout = QVBoxLayout(rows)
        self._layout.setContentsMargins(28, 20, 16, 28)
        self._layout.setSpacing(12)
        outer.addWidget(rows)
        outer.addStretch(1)
        # Rows in order: fixed ones, then each library, then genres.
        self._top = self._group()
        self._libs = self._group()
        self._genres = self._group()

        self.resume = self._add_section(self._top, "Reprendre", THUMB, hide_when_empty=True)
        self.next_up = self._add_section(self._top, "À suivre", THUMB, hide_when_empty=True)
        self.because = self._add_section(
            self._top, "Parce que vous avez regardé…", POSTER, hide_when_empty=True
        )
        self.libraries: list[tuple[Item, Section]] = []
        self.genre_sections: list[tuple[str, Section]] = []
        self.verticalScrollBar().setSingleStep(40)
        self._load_discovery()

    def _group(self) -> QVBoxLayout:
        group = QVBoxLayout()
        group.setSpacing(12)
        self._layout.addLayout(group)
        return group

    def _add_section(
        self, group: QVBoxLayout, title: str, kind: CardKind, **kw: Any
    ) -> Section:
        section = Section(self.session, title, kind, **kw)
        section.item_activated.connect(self.item_activated)
        group.addWidget(section)
        return section

    def _load(self, section: Section, fn: Callable[[], list[Item]]) -> None:
        self.session.run(fn, section.set_items, section.set_error, owner=section)

    def set_libraries(self, views: list[Item]) -> None:
        for _view, section in self.libraries:
            section.deleteLater()
        self.libraries = []
        for view in video_libraries(views):
            section = self._add_section(
                self._libs, f"Ajouts récents — {view.get('Name', '')}", POSTER,
                with_see_all=True,
            )
            section.see_all.connect(lambda v=view: self.library_requested.emit(v))
            self.libraries.append((view, section))
        self._load_libraries()

    def _load_libraries(self) -> None:
        client = self.session.client
        for view, section in self.libraries:
            view_id = view["Id"]
            self._load(section, lambda vid=view_id: client.latest(vid, limit=24))

    # -- discovery: banner and genres are drawn once per opening of the app ------------

    def _load_discovery(self) -> None:
        client, rng = self.session.client, self.rng
        self.session.run(lambda: hero_items(client), self.hero.set_items,
                         lambda _e: self.hero.hide(), owner=self)
        self.session.run(lambda: genre_rows(client, rng), self._set_genre_rows,
                         lambda _e: None, owner=self)

    def _set_genre_rows(self, rows: list[tuple[str, list[Item]]]) -> None:
        for _genre, section in self.genre_sections:
            section.deleteLater()
        self.genre_sections = []
        for genre, items in rows:
            if not items:
                continue
            section = self._add_section(
                self._genres, genre, POSTER, hide_when_empty=True, with_see_all=True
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

    def refresh(self, _item_id: str | None = None) -> None:
        client = self.session.client
        self._load(self.resume, lambda: client.resume_items(limit=24))
        self._load(self.next_up, lambda: client.next_up(limit=24))
        self.session.run(lambda: because_watched(client), self._set_because,
                         lambda _e: self.because.set_items([]), owner=self.because)
        self._load_libraries()
