"""Item pages: a movie / episode (tracks, play, resume, played) and a series (seasons,
episodes, next up)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from jellyplayer.api import JellyfinError
from jellyplayer.tracks import choose_streams, subtitle_for
from jellyplayer.ui import theme
from jellyplayer.ui.cards import (
    PERSON,
    POSTER,
    THUMB,
    CardView,
    ItemsModel,
    draw_cover,
    draw_placeholder,
)
from jellyplayer.ui.images import ImageRef, backdrop_ref, poster_ref, thumb_ref
from jellyplayer.ui.labels import (
    PLAYABLE_TYPES,
    audio_options,
    cast,
    ends_at,
    episode_code,
    fmt_time,
    is_favorite,
    is_played,
    item_tint,
    meta_line,
    people_line,
    remaining_label,
    resume_seconds,
    secondary_subtitles,
    source_label,
    subtitle_options,
    tagline,
    tech_chips,
    trailers,
)
from jellyplayer.ui.playback import PlayRequest, series_tracks, trailer_request
from jellyplayer.ui.sections import Section

Item = dict[str, Any]
POSTER_SIZE = QSize(220, 330)
STILL_SIZE = QSize(352, 198)


def rounded_cover(pix: QPixmap | None, size: QSize, dpr: float, title: str) -> QPixmap:
    """`pix` cropped to `size` with rounded corners (placeholder if None)."""
    out = QPixmap(int(size.width() * dpr), int(size.height() * dpr))
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    rect = QRectF(0, 0, size.width(), size.height())
    path = QPainterPath()
    path.addRoundedRect(rect, 10, 10)
    p.setClipPath(path)
    if pix is not None and not pix.isNull():
        draw_cover(p, rect, pix)
    else:
        draw_placeholder(p, rect, title)
    p.end()
    return out


class Backdrop(QWidget):
    """Page background: the item's backdrop on the right, fading into the page color."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pix: QPixmap | None = None
        self.tint: tuple[int, int, int] | None = None

    def set_pixmap(self, pix: QPixmap | None) -> None:
        self._pix = pix
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        bg = theme.page_color(self.tint)
        p.fillRect(self.rect(), bg)
        if self._pix is None or self._pix.isNull():
            return
        w = self.width() * 0.72
        h = min(w * 9 / 16, 640.0)
        target = QRectF(self.width() - w, 0, w, h)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setOpacity(0.45)
        draw_cover(p, target, self._pix)
        p.setOpacity(1.0)
        transparent = QColor(bg)
        transparent.setAlpha(0)
        left = QLinearGradient(target.left(), 0, target.left() + w * 0.55, 0)
        left.setColorAt(0, bg)
        left.setColorAt(1, transparent)
        p.fillRect(target, left)
        bottom = QLinearGradient(0, h * 0.35, 0, h)
        bottom.setColorAt(0, transparent)
        bottom.setColorAt(1, bg)
        p.fillRect(target, bottom)


class InfoPage(QScrollArea):
    """Common layout: backdrop, poster, title, meta, actions, overview."""

    item_activated = Signal(object)
    tint_changed = Signal(object)  # QColor
    genre_requested = Signal(str)

    def __init__(self, session: Any, item: Item, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.item = dict(item)
        self._genres_shown: list[str] | None = None
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.verticalScrollBar().setSingleStep(40)
        self.body = Backdrop()
        self.setWidget(self.body)

        root = QVBoxLayout(self.body)
        root.setContentsMargins(40, 32, 40, 32)
        root.setSpacing(28)
        top = QHBoxLayout()
        top.setSpacing(32)
        self.poster = QLabel()
        self.poster_size = STILL_SIZE if self.item.get("Type") == "Episode" else POSTER_SIZE
        self.poster.setFixedSize(self.poster_size)
        top.addWidget(self.poster, 0, Qt.AlignmentFlag.AlignTop)

        info = QVBoxLayout()
        info.setSpacing(10)
        self.series_link = QPushButton()
        self.series_link.setObjectName("Link")
        self.series_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.series_link.hide()
        self.series_link.clicked.connect(self._open_series)
        self.title = QLabel()
        self.title.setObjectName("ItemTitle")
        self.title.setWordWrap(True)
        self.meta = QLabel()
        self.meta.setObjectName("Meta")
        self.tagline = QLabel()
        self.tagline.setObjectName("Tagline")
        self.tagline.setWordWrap(True)
        self.genres = QWidget()
        self.genres_layout = QHBoxLayout(self.genres)
        self.genres_layout.setContentsMargins(0, 2, 0, 2)
        self.genres_layout.setSpacing(6)
        self.tech = QWidget()
        self.tech_layout = QHBoxLayout(self.tech)
        self.tech_layout.setContentsMargins(0, 2, 0, 2)
        self.tech_layout.setSpacing(6)
        self.tech.hide()
        self.credits = QLabel()
        self.credits.setObjectName("Meta")
        self.credits.setWordWrap(True)
        self.state = QLabel()
        self.state.setObjectName("Muted")
        self.actions = QHBoxLayout()
        self.actions.setSpacing(10)
        self.message = QLabel()
        self.message.setObjectName("Error")
        self.message.setWordWrap(True)
        self.message.hide()
        self.extra = QVBoxLayout()
        self.overview = QLabel()
        self.overview.setObjectName("Overview")
        self.overview.setWordWrap(True)
        self.overview.setMaximumWidth(900)
        self.overview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        for w in (self.series_link, self.title, self.tagline, self.meta, self.tech, self.genres,
                  self.credits, self.state):
            if isinstance(w, QLabel) and w.wordWrap():
                # Full column width: an aligned word-wrapping label only gets its
                # one-line size hint and is cut off.
                w.setMaximumWidth(900)
                info.addWidget(w)
            else:
                info.addWidget(w, 0, Qt.AlignmentFlag.AlignLeft)
        info.addSpacing(6)
        info.addLayout(self.actions)
        info.addWidget(self.message)
        info.addLayout(self.extra)
        info.addSpacing(6)
        info.addWidget(self.overview)
        info.addStretch(1)
        top.addLayout(info, 1)
        root.addLayout(top)
        self.below = QVBoxLayout()
        self.below.setSpacing(12)
        root.addLayout(self.below)
        # Cast and « Vous pourriez aussi aimer » rows, under the page's own content.
        self.cast_section = Section(session, "Distribution", PERSON, hide_when_empty=True)
        self.similar_section = Section(
            session, "Vous pourriez aussi aimer", POSTER, hide_when_empty=True
        )
        for section in (self.cast_section, self.similar_section):
            section.hide()
            section.item_activated.connect(self.item_activated)
            root.addWidget(section)
        root.addStretch(1)

        self.trailer_button = QPushButton("▶  Bande-annonce")
        self.trailer_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.trailer_button.hide()
        self.trailer_button.clicked.connect(self._play_trailer)
        self.trailer_menu = QMenu(self.trailer_button)
        self.favorite_button = QPushButton()
        self.favorite_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.favorite_button.clicked.connect(self._toggle_favorite)

        session.images.loaded.connect(self._on_image)
        self._render_header()
        if self.item.get("Type") != "Episode":
            self._load_similar()

    # -- header ---------------------------------------------------------------------

    def _poster_ref(self) -> ImageRef | None:
        dpr_h = POSTER_SIZE.height() * 2
        if self.item.get("Type") == "Episode":
            return thumb_ref(self.item, STILL_SIZE.width() * 2)
        return poster_ref(self.item, dpr_h)

    def _backdrop_ref(self) -> ImageRef | None:
        return backdrop_ref(self.item, 1920)

    @property
    def tint(self) -> QColor:
        return theme.page_color(item_tint(self.item))

    def _render_favorite(self) -> None:
        on = is_favorite(self.item)
        self.favorite_button.setText("♥  Dans ma liste" if on else "♡  Ma liste")
        self.favorite_button.setToolTip("Retirer de ma liste" if on else "Ajouter à ma liste")

    def _toggle_favorite(self) -> None:
        client, item_id = self.session.client, self.item["Id"]
        favorite = not is_favorite(self.item)
        self.favorite_button.setEnabled(False)

        def done(_user_data: Item) -> None:
            self.item["UserData"] = {**(self.item.get("UserData") or {}), "IsFavorite": favorite}
            self.favorite_button.setEnabled(True)
            self._render_favorite()
            self.session.item_changed.emit(item_id)

        def failed(exc: Exception) -> None:
            self.favorite_button.setEnabled(True)
            self._error(exc)

        self.session.run(lambda: client.set_favorite(item_id, favorite), done, failed, owner=self)

    def _render_tech(self, chips: list[str]) -> None:
        while self.tech_layout.count():
            w = self.tech_layout.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for text in chips:
            chip = QLabel(text)
            chip.setObjectName("TechChip")
            self.tech_layout.addWidget(chip)
        self.tech.setVisible(bool(chips))

    def _render_header(self) -> None:
        it = self.item
        self.body.tint = item_tint(it)
        self.tint_changed.emit(self.tint)
        self._render_favorite()
        if it.get("Type") == "Episode" and it.get("SeriesName"):
            code = episode_code(it)
            self.series_link.setText(f"{it['SeriesName']}" + (f" · {code}" if code else ""))
            self.series_link.setVisible(bool(it.get("SeriesId")))
        self.title.setText(it.get("Name") or "")
        self.meta.setText(meta_line(it))
        self.tagline.setText(tagline(it))
        self.tagline.setVisible(bool(self.tagline.text()))
        self._render_genres(list(it.get("Genres") or [])[:5])
        crew = [
            ("Réalisation", people_line(it, ("Director",))),
            ("Création" if it.get("Type") == "Series" else "Scénario",
             people_line(it, ("Writer",))),
        ]
        self.credits.setText("   ·   ".join(f"{label} : {names}" for label, names in crew if names))
        self.credits.setVisible(bool(self.credits.text()))
        if it.get("People") is not None:
            self.cast_section.set_items(cast(it))
        self._trailers = trailers(it)
        self.trailer_button.setVisible(bool(self._trailers))
        self.trailer_menu.clear()
        for name, url in self._trailers:
            action = self.trailer_menu.addAction(name)
            action.triggered.connect(lambda _c=False, n=name, u=url: self._start_trailer(n, u))
        self.trailer_button.setToolTip(
            "Plusieurs bandes-annonces : choisir" if len(self._trailers) > 1 else ""
        )
        self.overview.setText(it.get("Overview") or "")
        self.overview.setVisible(bool(self.overview.text()))
        self._fit_labels()
        self._update_images()

    def _fit_labels(self) -> None:
        """Wrapped labels as tall as their text: the scroll area's layout does not ask
        them for their height at the current width, and cuts long synopses off."""
        for label in (self.title, self.tagline, self.credits, self.overview):
            if label.isVisibleTo(self) and label.width() > 0:
                label.setMinimumHeight(label.heightForWidth(label.width()))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self._fit_labels)  # once the labels have their new width

    def _render_genres(self, genres: list[str]) -> None:
        if genres == self._genres_shown:
            return
        self._genres_shown = genres
        while self.genres_layout.count():
            w = self.genres_layout.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for name in genres:
            chip = QPushButton(name)
            chip.setObjectName("Chip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setToolTip(f"Voir les titres « {name} »")
            chip.clicked.connect(lambda _c=False, g=name: self.genre_requested.emit(g))
            self.genres_layout.addWidget(chip)
        self.genres.setVisible(bool(genres))

    def _play_trailer(self) -> None:
        if len(self._trailers) > 1:
            pos = self.trailer_button.mapToGlobal(self.trailer_button.rect().bottomLeft())
            self.trailer_menu.popup(pos)
        elif self._trailers:
            self._start_trailer(*self._trailers[0])

    def _start_trailer(self, name: str, url: str) -> None:
        self._start(trailer_request(self.item, name, url))

    def _load_similar(self) -> None:
        client, item_id = self.session.client, self.item["Id"]
        self.session.run(
            lambda: client.similar(item_id, limit=16),
            self.similar_section.set_items,
            lambda _exc: self.similar_section.hide(),
            owner=self,
        )

    def _update_images(self) -> None:
        dpr = self.devicePixelRatioF() or 1.0
        pix = self.session.images.get(self._poster_ref())
        name = self.item.get("Name") or ""
        self.poster.setPixmap(rounded_cover(pix, self.poster_size, dpr, name))
        self.body.set_pixmap(self.session.images.get(self._backdrop_ref()))

    def _on_image(self, key: str) -> None:
        refs = (self._poster_ref(), self._backdrop_ref())
        if any(r is not None and r.key == key for r in refs):
            self._update_images()

    def _open_series(self) -> None:
        if self.item.get("SeriesId"):
            self.item_activated.emit(
                {"Id": self.item["SeriesId"], "Type": "Series", "Name": self.item.get("SeriesName")}
            )

    def show_message(self, text: str) -> None:
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def _primary(self, text: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("Primary")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b

    def _start(self, req: PlayRequest) -> None:
        if not self.session.play(req):
            self.show_message("Une lecture est déjà en cours.")
        else:
            self.show_message("")

    def _error(self, exc: Exception) -> None:
        self.show_message(str(exc) if isinstance(exc, JellyfinError) else f"Erreur : {exc}")


class DetailsPage(InfoPage):
    """Movie / episode / video: choose version and tracks, play or resume, mark played."""

    def __init__(self, session: Any, item: Item, parent: QWidget | None = None) -> None:
        super().__init__(session, item, parent)
        self.sources: list[Item] = list(item.get("MediaSources") or [])
        self._kept: dict[str, Any] = {}  # tracks chosen by hand for this series
        self._shown: tuple[Any, Any] = (None, None)  # the automatic choice, in the menus

        self.play_button = self._primary("▶  Lire")
        self.restart_button = QPushButton("Depuis le début")
        self.played_button = QPushButton()
        for b in (self.play_button, self.restart_button, self.trailer_button,
                  self.favorite_button, self.played_button):
            self.actions.addWidget(b)
        self.actions.addStretch(1)
        self.play_button.clicked.connect(self._play_resume)
        self.restart_button.clicked.connect(lambda: self._play(0.0))
        self.played_button.clicked.connect(self._toggle_played)

        form = QFormLayout()
        form.setSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.source_combo = QComboBox()
        self.audio_combo = QComboBox()
        self.subtitle_combo = QComboBox()
        for combo in (self.source_combo, self.audio_combo, self.subtitle_combo):
            combo.setMinimumWidth(360)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.source_label = QLabel("Version")
        form.addRow(self.source_label, self.source_combo)
        form.addRow("Audio", self.audio_combo)
        form.addRow("Sous-titres", self.subtitle_combo)
        self.tracks_status = QLabel("Chargement des pistes…")
        self.tracks_status.setObjectName("Muted")
        self.extra.addSpacing(8)
        self.extra.addLayout(form)
        self.extra.addWidget(self.tracks_status)
        self.source_combo.currentIndexChanged.connect(self._fill_tracks)
        self.audio_combo.currentIndexChanged.connect(self._audio_picked)
        session.prefs_changed.connect(self._fill_tracks)  # Réglages: VF/VO, subtitles

        self._render_state()
        if self.sources:
            self._set_sources(self.sources)
        self._load_full()

    # -- data -------------------------------------------------------------------------

    def _load_full(self) -> None:
        client, item_id = self.session.client, self.item["Id"]

        def work() -> tuple[Item, dict[str, Any]]:
            full = client.item(item_id)
            if not full.get("MediaSources") and full.get("Type") in PLAYABLE_TYPES:
                full["MediaSources"] = client.playback_info(item_id).media_sources
            return full, series_tracks(client, full)

        self.session.run(work, self._on_full, self._on_full_error, owner=self)

    def _on_full(self, result: tuple[Item, dict[str, Any]]) -> None:
        full, self._kept = result
        keep = self._current_choice()
        self.item.update(full)
        self._render_header()
        self._render_state()
        self._set_sources(full.get("MediaSources") or [], keep)

    def _on_full_error(self, exc: Exception) -> None:
        self.tracks_status.setText("Pistes indisponibles : la lecture utilisera celles par défaut.")
        self._error(exc)

    def _current_choice(self) -> tuple[Any, dict[str, Any]] | None:
        if self.source_combo.count() == 0:
            return None
        return self.source_combo.currentData(), self._picked()

    def _picked(self) -> dict[str, Any]:
        """What was changed by hand in the menus."""
        now = {"audio": self.audio_combo.currentData(),
               "subtitle": self.subtitle_combo.currentData()}  # fmt: skip
        return {k: v for (k, v), auto in zip(now.items(), self._shown, strict=True) if v != auto}

    def _set_sources(
        self, sources: list[Item], keep: tuple[Any, dict[str, Any]] | None = None
    ) -> None:
        self.sources = sources
        self.source_combo.blockSignals(True)
        self.source_combo.clear()
        for src in sources:
            self.source_combo.addItem(source_label(src), src.get("Id"))
        if keep is not None:
            i = self.source_combo.findData(keep[0])
            if i >= 0:
                self.source_combo.setCurrentIndex(i)
        self.source_combo.blockSignals(False)
        multiple = len(sources) > 1
        self.source_combo.setVisible(multiple)
        self.source_label.setVisible(multiple)
        self._fill_tracks()
        if keep is not None:
            combos = {"audio": self.audio_combo, "subtitle": self.subtitle_combo}
            for kind, value in keep[1].items():
                combo = combos[kind]
                i = combo.findData(value) if value is not None else 0
                if i >= 0:
                    combo.setCurrentIndex(i)
        if sources:
            self.tracks_status.hide()
        else:
            self.tracks_status.setText("Aucune source média pour cet élément.")
            self.tracks_status.show()

    def _source(self) -> Item | None:
        sid = self.source_combo.currentData()
        for src in self.sources:
            if src.get("Id") == sid:
                return src
        return self.sources[0] if self.sources else None

    def _fill_tracks(self, *_: Any) -> None:
        src = self._source()
        self._render_tech(tech_chips(src))
        self.audio_combo.blockSignals(True)  # filled below: nobody picked anything
        self.audio_combo.clear()
        self.subtitle_combo.clear()
        if src is None:
            self.audio_combo.blockSignals(False)
            return
        for label, index in audio_options(src):
            self.audio_combo.addItem(label, index)
        prefs = self.session.cfg.prefs
        lang = "vf" if prefs.get("lang") == "vf" else "vo"
        audio, sub = choose_streams(
            src.get("MediaStreams") or [], lang, self._subtitles_pref(), self._kept
        )
        a = self.audio_combo.findData(audio)
        self.audio_combo.setCurrentIndex(max(a, 0))
        self._fill_subtitles(src)
        self._show_subtitle(sub)
        self._shown = (self.audio_combo.currentData(), self.subtitle_combo.currentData())
        self.audio_combo.setEnabled(self.audio_combo.count() > 1)
        self.audio_combo.blockSignals(False)

    def _subtitles_pref(self) -> str:
        return "auto" if self.session.cfg.prefs.get("subtitles") == "auto" else "none"

    def _fill_subtitles(self, src: Item) -> None:
        secondary = secondary_subtitles(src)
        header_added = False
        for label, sub_index in subtitle_options(src):
            if sub_index in secondary and not header_added:  # sorted last
                header_added = True
                self.subtitle_combo.insertSeparator(self.subtitle_combo.count())
                self.subtitle_combo.addItem("Autres langues")
                header = self.subtitle_combo.model().item(self.subtitle_combo.count() - 1)
                header.setEnabled(False)
            self.subtitle_combo.addItem(label, sub_index)
        self.subtitle_combo.setEnabled(self.subtitle_combo.count() > 1)

    def _show_subtitle(self, index: int | None) -> None:
        s = self.subtitle_combo.findData(index) if index is not None else 0
        self.subtitle_combo.setCurrentIndex(max(s, 0))

    def _audio_picked(self, *_: Any) -> None:
        """Another audio: the automatic subtitles follow it, those picked here stay."""
        src = self._source()
        if src is None or "subtitle" in self._picked():
            return
        streams, audio = src.get("MediaStreams") or [], self.audio_combo.currentData()
        self._show_subtitle(subtitle_for(streams, audio, self._subtitles_pref(), self._kept))
        self._shown = (self._shown[0], self.subtitle_combo.currentData())

    # -- state ------------------------------------------------------------------------

    def _render_state(self) -> None:
        pos = resume_seconds(self.item)
        played = is_played(self.item)
        if pos > 0 and not played:
            self.play_button.setText(f"▶  Reprendre à {fmt_time(pos)}")
            self.restart_button.show()
            parts = (remaining_label(self.item), ends_at(self.item, pos))
            self.state.setText(" · ".join(p for p in parts if p))
        else:
            self.play_button.setText("▶  Lire")
            self.restart_button.hide()
            self.state.setText("✓ Vu" if played else ends_at(self.item))
        self.state.setVisible(bool(self.state.text()))
        self.played_button.setText("Marquer comme non vu" if played else "✓  Marquer comme vu")

    def _play_resume(self) -> None:
        pos = resume_seconds(self.item)
        self._play(pos if pos > 0 and not is_played(self.item) else 0.0)

    def _play(self, start: float) -> None:
        src = self._source()
        if src is None:
            req = PlayRequest(item=self.item, start=start, auto_tracks=True)
        else:
            req = PlayRequest(
                item=self.item,
                media_source_id=src.get("Id"),
                audio_index=self.audio_combo.currentData(),
                subtitle_index=self.subtitle_combo.currentData(),
                start=start,
                picked=tuple(self._picked()),
            )
        self._start(req)

    def _toggle_played(self) -> None:
        client, item_id = self.session.client, self.item["Id"]
        played = not is_played(self.item)
        self.played_button.setEnabled(False)

        def done(user_data: Item) -> None:
            ud = dict(self.item.get("UserData") or {})
            ud.update(user_data or {"Played": played})
            if not played:
                ud["PlaybackPositionTicks"] = ud.get("PlaybackPositionTicks", 0)
            self.item["UserData"] = ud
            self.played_button.setEnabled(True)
            self._render_state()
            self.session.item_changed.emit(item_id)

        def failed(exc: Exception) -> None:
            self.played_button.setEnabled(True)
            self._error(exc)

        self.session.run(lambda: client.set_played(item_id, played), done, failed, owner=self)

    def refresh(self, item_id: str | None = None) -> None:
        """Reload user data (position, played) after playback or a change elsewhere."""
        if item_id is not None and item_id != self.item.get("Id"):
            return
        client, my_id = self.session.client, self.item["Id"]

        def work() -> tuple[Item, dict[str, Any]]:
            full = client.item(my_id)
            return full, series_tracks(client, full)

        def done(result: tuple[Item, dict[str, Any]]) -> None:
            full, kept = result
            self.item["UserData"] = full.get("UserData") or {}
            self._render_state()
            self._render_favorite()
            if kept != self._kept:  # another track was chosen while watching
                self._kept = kept
                self._fill_tracks()

        self.session.run(work, done, owner=self)


class SeriesPage(InfoPage):
    """Series: next episode button, seasons as tabs, episodes grid with progress."""

    def __init__(
        self,
        session: Any,
        item: Item,
        *,
        initial_season_id: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(session, item, parent)
        self.seasons: list[Item] = []
        self.next_episode: Item | None = None
        self._initial_season_id = initial_season_id
        self._episodes_generation = 0

        self.next_button = self._primary("▶  Lire")
        self.next_button.hide()
        self.played_button = QPushButton()
        self.actions.addWidget(self.next_button)
        self.actions.addWidget(self.trailer_button)
        self.actions.addWidget(self.favorite_button)
        self.actions.addWidget(self.played_button)
        self.actions.addStretch(1)
        self.next_button.clicked.connect(self._play_next)
        self.played_button.clicked.connect(self._toggle_played)

        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.currentChanged.connect(self._on_tab)
        self.episodes_status = QLabel("Chargement…")
        self.episodes_status.setObjectName("Muted")
        self.model = ItemsModel(session.images, THUMB, context="season", parent=self)
        self.episodes = CardView(self.model, expanding=True)
        self.episodes.item_activated.connect(self.item_activated)
        self.below.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignLeft)
        self.below.addWidget(self.episodes_status)
        self.below.addWidget(self.episodes)

        self._render_state()
        self._load()

    def _render_state(self) -> None:
        played = is_played(self.item)
        self.played_button.setText(
            "Marquer la série comme non vue" if played else "✓  Marquer la série comme vue"
        )
        nxt = self.next_episode
        if nxt is None:
            self.next_button.hide()
            return
        code = episode_code(nxt)
        pos = resume_seconds(nxt)
        if pos > 0:
            self.next_button.setText(f"▶  Reprendre {code} à {fmt_time(pos)}")
        else:
            self.next_button.setText(f"▶  Lire {code}" if code else "▶  Lire")
        self.next_button.setToolTip(nxt.get("Name") or "")
        self.next_button.show()

    # -- data -------------------------------------------------------------------------

    def _load(self) -> None:
        client, series_id = self.session.client, self.item["Id"]

        def work() -> tuple[Item, list[Item], list[Item]]:
            full = client.item(series_id)
            seasons = client.seasons(series_id)
            nxt = client.next_up(limit=1, series_id=series_id)
            return full, seasons, nxt

        self.session.run(work, self._on_loaded, self._on_load_error, owner=self)

    def _on_load_error(self, exc: Exception) -> None:
        self.episodes_status.setText("Impossible de charger les saisons.")
        self._error(exc)

    def _on_loaded(self, result: tuple[Item, list[Item], list[Item]]) -> None:
        full, seasons, nxt = result
        self.item.update(full)
        self.next_episode = nxt[0] if nxt else None
        self._render_header()
        self._render_state()
        tab = self.tabs.currentIndex()
        current = self.seasons[tab]["Id"] if 0 <= tab < len(self.seasons) else None
        self.seasons = seasons
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        for season in seasons:
            self.tabs.addTab(season.get("Name") or f"Saison {season.get('IndexNumber', '')}")
        self.tabs.blockSignals(False)
        if not seasons:
            self.tabs.hide()
            self.episodes_status.setText("Aucun épisode.")
            return
        wanted = current or self._initial_season_id
        if wanted is None and self.next_episode is not None:
            wanted = self.next_episode.get("SeasonId")
        index = next((i for i, s in enumerate(seasons) if s.get("Id") == wanted), None)
        if index is None:
            unwatched = (
                i
                for i, s in enumerate(seasons)
                if (s.get("UserData") or {}).get("UnplayedItemCount")
            )
            index = next(unwatched, 0)
        self.tabs.setCurrentIndex(index)
        self._on_tab(index)

    def _on_tab(self, index: int) -> None:
        if not 0 <= index < len(self.seasons):
            return
        self._episodes_generation += 1
        gen = self._episodes_generation
        client, series_id = self.session.client, self.item["Id"]
        season_id = self.seasons[index]["Id"]
        if self.model.rowCount() == 0:
            self.episodes_status.setText("Chargement…")
            self.episodes_status.show()

        def done(episodes: list[Item]) -> None:
            if gen != self._episodes_generation:
                return
            self.model.set_items(episodes)
            self.episodes_status.setText("Aucun épisode." if not episodes else "")
            self.episodes_status.setVisible(not episodes)

        self.session.run(
            lambda: client.episodes(series_id, season_id), done, self._error, owner=self
        )

    # -- actions ----------------------------------------------------------------------

    def _play_next(self) -> None:
        if self.next_episode is None:
            return
        ep = self.next_episode
        self._start(PlayRequest(item=ep, start=resume_seconds(ep), auto_tracks=True))

    def _toggle_played(self) -> None:
        client, series_id = self.session.client, self.item["Id"]
        played = not is_played(self.item)
        self.played_button.setEnabled(False)

        def done(_user_data: Item) -> None:
            self.played_button.setEnabled(True)
            self.session.item_changed.emit(series_id)
            self.refresh()

        def failed(exc: Exception) -> None:
            self.played_button.setEnabled(True)
            self._error(exc)

        self.session.run(lambda: client.set_played(series_id, played), done, failed, owner=self)

    def refresh(self, _item_id: str | None = None) -> None:
        self._load()
