"""« Demandes »: films and series that are not in the library, requested through Seerr."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QResizeEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from jellyplayer.seerr import (
    SeerrClient,
    Title,
    asked_by,
    asked_for,
    is_waiting,
    name_of,
    seasons_of,
    state_of,
    year_of,
)
from jellyplayer.ui import theme
from jellyplayer.ui.cards import POSTER, STATE_COLORS, CardView, ItemsModel
from jellyplayer.ui.details import POSTER_SIZE, Backdrop, rounded_cover
from jellyplayer.ui.images import TMDB, ImageRef, poster_ref
from jellyplayer.ui.sections import Section

Item = dict[str, Any]
SMALL_POSTER = QSize(54, 81)
SEARCH_DELAY_MS = 400
ROW_SIZE = 20

# -- cards (worker threads: no Qt) ---------------------------------------------------------


def request_card(title: Title, *, who: bool = False, quick: bool = False) -> Item:
    """A card for the poster views. `who`: say who asked; `quick`: ✓ and ✕ on the poster."""
    request = title.get("request") or {}
    kind = "Série" if title["mediaType"] == "tv" else "Film"
    return {
        "Id": f"{title['mediaType']}/{title['id']}",
        "Type": "Request",
        "Name": name_of(title) or "Titre inconnu",
        "Subtitle": f"Par {asked_by(request)}" if who and request.get("requestedBy")
        else " · ".join(filter(None, (kind, year_of(title)))),
        "Poster": title.get("posterPath"),
        "State": state_of(title.get("mediaInfo")),
        "Quick": quick,
        "Seerr": title,
    }


def home_cards(seerr: SeerrClient) -> list[Item]:
    """The last requests: everybody's for those who decide, else one's own."""
    everybody = seerr.decides
    return [request_card(t, who=everybody, quick=everybody and is_waiting(t["request"]))
            for t in seerr.recent()]


def missing_cards(seerr: SeerrClient, term: str) -> list[Item]:
    """In the search of the library: what could be requested."""
    cards = [request_card(t) for t in seerr.search(term)]
    return [c for c in cards if (c["State"] or {}).get("key") != "available"][:ROW_SIZE]


# -- decisions -----------------------------------------------------------------------------


def decide(owner: QWidget, session: Any, request: Item, accept: bool, failed: Any) -> None:
    """Accepts or refuses `request`; every page then shows it (`requests_changed`)."""
    seerr = session.seerr

    def done(_result: object) -> None:
        session.notice.emit("Demande acceptée." if accept else "Demande refusée.")
        session.requests_changed.emit()

    def error(exc: Exception) -> None:
        session.notice.emit(str(exc))
        failed()

    session.run(lambda: seerr.decide(request["id"], accept), done, error, owner=owner)


def sure_to_refuse(parent: QWidget, name: str) -> bool:
    answer = QMessageBox.question(parent, "Refuser la demande", f"Refuser « {name} » ?")
    return answer == QMessageBox.StandardButton.Yes


def quick_answer(section: Section, session: Any, item: Item, accept: bool) -> None:
    """✓ or ✕ on a poster. ✕ asks again: it is small and near ✓."""
    if not accept and not sure_to_refuse(section, item["Name"]):
        return

    def buttons(on: bool) -> None:
        section.model.update_item({"Id": item["Id"], "Quick": on})

    buttons(False)  # one press is enough
    decide(section, session, item["Seerr"]["request"], accept, lambda: buttons(True))


class DecisionButtons(QWidget):
    """« Accepter » and « Refuser » for a request."""

    def __init__(self, session: Any, request: Item, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.accept_button = QPushButton("Accepter")
        self.accept_button.setObjectName("Primary")
        self.refuse_button = QPushButton("Refuser")
        for button, accept in ((self.accept_button, True), (self.refuse_button, False)):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _c=False, a=accept: self._decide(session, request, a))
            lay.addWidget(button)

    def _decide(self, session: Any, request: Item, accept: bool) -> None:
        self.setEnabled(False)
        decide(self, session, request, accept, lambda: self.setEnabled(True))


def state_label(state: dict[str, str]) -> QLabel:
    label = QLabel(state["label"])
    label.setStyleSheet(
        f"background: {STATE_COLORS[state['key']]}; color: white; border-radius: 11px; "
        "padding: 3px 10px; font-size: 9pt; font-weight: 700;"
    )
    return label


class Decision(QFrame):
    """A request that waits: poster, title, who asked, and the answer."""

    opened = Signal(object)  # card

    def __init__(self, session: Any, title: Title, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Decision")
        self.session = session
        self.card = request_card(title)
        request = title["request"]
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 10, 14, 10)
        lay.setSpacing(14)
        self.poster = QLabel()
        self.poster.setFixedSize(SMALL_POSTER)
        lay.addWidget(self.poster)
        text = QVBoxLayout()
        text.setSpacing(2)
        name = QLabel(self.card["Name"])
        name.setObjectName("DecisionTitle")
        text.addStretch(1)
        text.addWidget(name)
        for line in (asked_for(request, title["mediaType"]), f"Demandé par {asked_by(request)}"):
            label = QLabel(line)
            label.setObjectName("Muted")
            text.addWidget(label)
        text.addStretch(1)
        lay.addLayout(text, 1)
        see = QPushButton("Voir la fiche")
        see.setObjectName("Link")
        see.setCursor(Qt.CursorShape.PointingHandCursor)
        see.clicked.connect(lambda: self.opened.emit(self.card))
        lay.addWidget(see)
        self.buttons = DecisionButtons(session, request)
        lay.addWidget(self.buttons)
        session.images.loaded.connect(self._show_poster)
        self._show_poster()

    def _show_poster(self, _key: str = "") -> None:
        pix = self.session.images.get(poster_ref(self.card, SMALL_POSTER.height() * 2))
        self.poster.setPixmap(rounded_cover(pix, SMALL_POSTER, self.devicePixelRatioF(), ""))


# -- pages ---------------------------------------------------------------------------------


class RequestsPage(QScrollArea):
    """Search in everything that exists, what waits, one's requests, what is popular."""

    item_activated = Signal(object)

    def __init__(self, session: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self._round = 0  # only the last search is shown
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.verticalScrollBar().setSingleStep(40)
        body = QWidget()
        self.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(28, 20, 16, 28)
        lay.setSpacing(14)
        head = QLabel("Demandes")
        head.setObjectName("PageTitle")
        lay.addWidget(head)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Un film ou une série à demander…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMaximumWidth(560)
        lay.addWidget(self.search_edit)
        self.status = QLabel("Chargement…")
        self.status.setObjectName("Status")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.status)

        self.rows = QWidget()
        rows = QVBoxLayout(self.rows)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(14)
        self.waiting = QWidget()
        self.waiting.setMaximumWidth(900)
        self._waiting_layout = QVBoxLayout(self.waiting)
        self._waiting_layout.setContentsMargins(0, 0, 0, 0)
        self._waiting_layout.setSpacing(10)
        title = QLabel("À valider")
        title.setObjectName("SectionTitle")
        self._waiting_layout.addWidget(title)
        self.decisions: list[Decision] = []
        self.waiting.hide()
        rows.addWidget(self.waiting)
        self.mine, self.films, self.series = (
            Section(session, name, POSTER, hide_when_empty=True)
            for name in ("Mes demandes", "Films du moment", "Séries du moment")
        )
        for section in (self.mine, self.films, self.series):
            section.hide()
            section.item_activated.connect(self.item_activated)
            rows.addWidget(section)
        lay.addWidget(self.rows)

        self.model = ItemsModel(session.images, POSTER, parent=self)
        self.results = CardView(self.model, expanding=True)
        self.results.item_activated.connect(self.item_activated)
        self.results.hide()
        lay.addWidget(self.results)
        lay.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(SEARCH_DELAY_MS)
        self._timer.timeout.connect(self._search)
        self.search_edit.textChanged.connect(lambda _t: self._timer.start())
        self.search_edit.returnPressed.connect(self._search)
        session.requests_changed.connect(self._load_rows)
        self._load_rows()

    def _tell(self, text: str) -> None:
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def _failed(self, exc: Exception) -> None:
        self._tell(str(exc))

    # -- rows -----------------------------------------------------------------------

    def _load_rows(self) -> None:
        seerr = self.session.seerr
        if seerr is None:  # just switched off in the settings
            self.rows.hide()
            self._tell("Les demandes sont désactivées dans les réglages.")
            return

        def work() -> tuple[list[Title], list[Item], list[Item]]:
            return (seerr.waiting(), [request_card(t) for t in seerr.requested(mine=True)],
                    [request_card(t) for t in seerr.trending()])

        def done(found: tuple[list[Title], list[Item], list[Item]]) -> None:
            waiting, mine, trending = found
            self._set_waiting(waiting)
            self.mine.set_items(mine)
            self.films.set_items([c for c in trending if c["Id"].startswith("movie/")])
            self.series.set_items([c for c in trending if c["Id"].startswith("tv/")])
            if not self._term():
                self._tell("")

        self.session.run(work, done, self._failed, owner=self)

    def _set_waiting(self, titles: list[Title]) -> None:
        for old in self.decisions:
            old.hide()
            old.deleteLater()
        self.decisions = [Decision(self.session, t) for t in titles]
        for decision in self.decisions:
            decision.opened.connect(self.item_activated)
            self._waiting_layout.addWidget(decision)
        self.waiting.setVisible(bool(titles))

    # -- search ---------------------------------------------------------------------

    def _term(self) -> str:
        term = self.search_edit.text().strip()
        return term if len(term) > 1 else ""

    def _search(self) -> None:
        self._timer.stop()
        self._round += 1
        mine, term, seerr = self._round, self._term(), self.session.seerr
        self.rows.setVisible(not term)
        self.results.hide()
        if not term or seerr is None:
            self._tell("")
            return
        self._tell("Recherche…")

        def done(cards: list[Item]) -> None:
            if mine != self._round:
                return
            self.model.set_items(cards)
            self.results.setVisible(bool(cards))
            self._tell("" if cards else f"Aucun résultat pour « {term} ».")

        def failed(exc: Exception) -> None:
            if mine == self._round:
                self._failed(exc)

        self.session.run(lambda: [request_card(t) for t in seerr.search(term)], done, failed,
                         owner=self)


class RequestPage(QScrollArea):
    """A film or a series of Seerr: its state, the answer, or the button to ask for it."""

    item_activated = Signal(object)

    def __init__(self, session: Any, title: Title, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.kind, self.tmdb_id = title["mediaType"], title["id"]
        self.title: Title = title
        self.decides = False
        self.season_boxes: dict[int, QCheckBox] = {}
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.verticalScrollBar().setSingleStep(40)
        self.body = Backdrop()
        self.setWidget(self.body)
        top = QHBoxLayout(self.body)
        top.setContentsMargins(40, 32, 40, 32)
        top.setSpacing(32)
        self.poster = QLabel()
        self.poster.setFixedSize(POSTER_SIZE)
        top.addWidget(self.poster, 0, Qt.AlignmentFlag.AlignTop)
        self._column = QVBoxLayout()
        top.addLayout(self._column, 1)
        self._info: QWidget | None = None
        self.overview: QLabel | None = None
        self.answers: list[DecisionButtons] = []
        self.send_button: QPushButton | None = None
        self.open_button: QPushButton | None = None
        session.images.loaded.connect(lambda _key: self._update_images())
        session.requests_changed.connect(self.reload)
        self._render()
        self.reload()

    @property
    def tint(self) -> QColor:
        return theme.page_color(None)

    def reload(self) -> None:
        seerr = self.session.seerr
        if seerr is None:
            return

        def done(found: tuple[Title, bool]) -> None:
            self.title, self.decides = found
            self._render(complete=True)

        self.session.run(lambda: (seerr.title(self.kind, self.tmdb_id), seerr.decides), done,
                         lambda exc: self.session.notice.emit(str(exc)), owner=self)

    def _update_images(self) -> None:
        images, t = self.session.images, self.title
        name, path = name_of(t), t.get("backdropPath")
        pix = images.get(poster_ref(request_card(t), POSTER_SIZE.height() * 2))
        self.poster.setPixmap(rounded_cover(pix, POSTER_SIZE, self.devicePixelRatioF(), name))
        self.body.set_pixmap(images.get(ImageRef(path, TMDB, "", max_width=1280)) if path else None)

    def _render(self, *, complete: bool = False) -> None:
        """Draws the page again. `complete`: False while only the card is known."""
        if self._info is not None:
            self._info.hide()
            self._info.deleteLater()
        t = self.title
        self._info = QWidget()
        info = QVBoxLayout(self._info)
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(12)
        self._column.addWidget(self._info)
        self._update_images()

        def add(widget: QWidget) -> None:
            info.addWidget(widget, 0, Qt.AlignmentFlag.AlignLeft)

        def button(text: str, slot: Any, *, primary: bool = True) -> QPushButton:
            b = QPushButton(text)
            b.setObjectName("Primary" if primary else "")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            add(b)
            return b

        name = QLabel(name_of(t))
        name.setObjectName("ItemTitle")
        name.setWordWrap(True)
        info.addWidget(name)
        seasons = seasons_of(t) if self.kind == "tv" else []
        facts = [
            f"★ {t['voteAverage']:.1f}" if t.get("voteAverage") else "",
            year_of(t),
            f"{t['runtime']} min" if t.get("runtime") else "",
            f"{len(seasons)} saison{'s' if len(seasons) > 1 else ''}" if seasons else "",
            ", ".join(g["name"] for g in (t.get("genres") or [])[:3]),
        ]
        meta = QLabel("   ·   ".join(filter(None, facts)))
        meta.setObjectName("Meta")
        add(meta)

        state = state_of(t.get("mediaInfo"))
        if state:
            add(state_label(state))
        # Right under « En attente »: who asked, and the answer.
        requests = (t.get("mediaInfo") or {}).get("requests") or []
        waiting = [r for r in requests if is_waiting(r)] if self.decides else []
        self.answers = []
        for request in waiting:
            asked = f"Demandé par {asked_by(request)}"
            if self.kind == "tv":
                asked += f" · {asked_for(request, self.kind)}"
            line = QLabel(asked)
            line.setObjectName("Meta")
            add(line)
            self.answers.append(DecisionButtons(self.session, request))
            add(self.answers[-1])

        self.open_button = self.send_button = None
        if (t.get("mediaInfo") or {}).get("jellyfinMediaId") and state \
                and state["key"] in ("available", "partial"):
            self.open_button = button("▶  Voir dans ma médiathèque", self._open_in_library)
        free = [s for s in seasons if s["state"] is None]
        can_ask = free if self.kind == "tv" else state is None or state["key"] == "declined"
        if complete and can_ask:
            self.send_button = button("", self._send, primary=not waiting)

        self.overview = QLabel(
            t.get("overview") or ("Pas de résumé en français." if complete else ""))
        self.overview.setObjectName("Overview")
        self.overview.setWordWrap(True)
        self.overview.setMaximumWidth(900)
        info.addWidget(self.overview)
        self.season_boxes = {}
        for season in seasons:
            self._add_season(info, season)
        info.addStretch(1)
        self._name_send()
        QTimer.singleShot(0, self._fit)

    def _add_season(self, info: QVBoxLayout, season: dict[str, Any]) -> None:
        line = QHBoxLayout()
        line.setSpacing(12)
        text = f"Saison {season['number']}"
        episodes = QLabel(f"{season['episodes']} épisodes")
        episodes.setObjectName("Muted")
        if season["state"] is None:
            box = QCheckBox(text)
            box.setChecked(True)
            box.toggled.connect(lambda _on: self._name_send())
            self.season_boxes[season["number"]] = box
            line.addWidget(box)
            line.addWidget(episodes)
        else:
            line.addWidget(QLabel(text))
            line.addWidget(episodes)
            line.addWidget(state_label(season["state"]))
        line.addStretch(1)
        info.addLayout(line)

    def _chosen(self) -> list[int]:
        return sorted(n for n, box in self.season_boxes.items() if box.isChecked())

    def _name_send(self) -> None:
        if self.send_button is None:
            return
        n = len(self._chosen())
        self.send_button.setEnabled(self.kind == "movie" or n > 0)
        self.send_button.setText(
            "+  Demander ce film" if self.kind == "movie"
            else f"+  Demander {n} saisons" if n > 1 else "+  Demander 1 saison"
        )

    def _send(self) -> None:
        seerr, button = self.session.seerr, self.send_button
        if seerr is None or button is None:
            return
        button.setEnabled(False)
        title, seasons = self.title, self._chosen()

        def done(_result: object) -> None:
            self.session.notice.emit(
                "C'est demandé !" if self.decides
                else "C'est demandé, il reste à attendre la validation."
            )
            self.session.requests_changed.emit()

        def failed(exc: Exception) -> None:
            self.session.notice.emit(str(exc))
            self._name_send()

        self.session.run(lambda: seerr.add(title, seasons), done, failed, owner=self)

    def _open_in_library(self) -> None:
        self.item_activated.emit({
            "Id": self.title["mediaInfo"]["jellyfinMediaId"], "Name": name_of(self.title),
            "Type": "Series" if self.kind == "tv" else "Movie",
        })

    def _fit(self) -> None:
        """As tall as its text: see InfoPage._fit_labels."""
        if self.overview is not None and self.overview.width() > 0:
            self.overview.setMinimumHeight(self.overview.heightForWidth(self.overview.width()))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self._fit)
