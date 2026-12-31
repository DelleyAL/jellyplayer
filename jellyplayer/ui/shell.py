"""The app once somebody is signed in: top bar, page history, playback status."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from jellyplayer import update
from jellyplayer.player import PlaybackState
from jellyplayer.segments import Zone
from jellyplayer.ui import theme
from jellyplayer.ui.details import DetailsPage, SeriesPage
from jellyplayer.ui.discover import CategoryPage
from jellyplayer.ui.grid import GridPage, library_query
from jellyplayer.ui.home import HomePage, surprise, video_libraries
from jellyplayer.ui.item_menu import build_item_menu
from jellyplayer.ui.labels import (
    CONTAINER_TYPES,
    PERSON_TYPES,
    fmt_time,
    is_played,
    next_episode,
    playback_title,
    resume_seconds,
)
from jellyplayer.ui.playback import PlayRequest
from jellyplayer.ui.player_controls import SLEEP_AT_END
from jellyplayer.ui.player_page import PlayerPage
from jellyplayer.ui.profiles import avatar, initial
from jellyplayer.ui.requests import RequestPage, RequestsPage
from jellyplayer.ui.session import Session
from jellyplayer.ui.settings import SettingsDialog
from jellyplayer.ui.titlebar import (
    WindowControls,
    make_caption,
)
from jellyplayer.ui.update import Installer, ask

log = logging.getLogger(__name__)

Item = dict[str, Any]
SEARCH_TYPES = ["Movie", "Series", "Episode"]
PAGE_FADE_MS = 160
FAVORITES = "favorites"  # nav button of « Ma liste »
REQUESTS = "requests"  # nav button of « Demandes »
PERSON_ICON = 28


class TintBar(QFrame):
    """Top bar in the colour of the page under it."""

    color: QColor | None = None

    def set_color(self, color: QColor) -> None:
        if color != self.color:
            self.color = color
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        QPainter(self).fillRect(event.rect(), self.color or QColor(theme.BG))


class Shell(QWidget):
    """Logged-in UI: top bar + stack of pages with a back history."""

    logout_requested = Signal()
    profiles_requested = Signal()  # « Qui regarde ? »
    add_profile_requested = Signal()

    def __init__(self, session: Session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.history: list[QWidget] = []
        self.views: list[Item] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        bar = TintBar()
        bar.setObjectName("TopBar")
        top = QHBoxLayout(bar)
        # Flush right and top: the window buttons sit in the corner, like Windows' own.
        top.setContentsMargins(12, 0, 0, 0)
        bar.setMinimumHeight(56)
        top.setSpacing(6)
        self.back_button = QToolButton()
        self.back_button.setText("←")
        self.back_button.setToolTip("Retour (Alt+←)")
        self.back_button.clicked.connect(self.back)
        name = QLabel("JellyPlayer")
        name.setObjectName("AppName")
        top.addWidget(self.back_button)
        top.addWidget(name)
        self.nav_layout = QHBoxLayout()
        self.nav_layout.setSpacing(2)
        top.addLayout(self.nav_layout)
        top.addStretch(1)
        self.update_button = QPushButton("Mettre à jour")
        self.update_button.setObjectName("Primary")
        self.update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_button.clicked.connect(self.offer_update)
        self.update_button.hide()
        self._update: update.Update | None = None
        top.addWidget(self.update_button)
        self.surprise_button = QPushButton("Surprends-moi")
        self.surprise_button.setObjectName("NavButton")
        self.surprise_button.setToolTip("Un film ou une série pas encore vu, au hasard")
        self.surprise_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.surprise_button.clicked.connect(self.surprise_me)
        top.addWidget(self.surprise_button)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Rechercher un film, une série…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(280)
        self.search_edit.returnPressed.connect(self._on_search)
        top.addWidget(self.search_edit)
        self.person_button = QPushButton()
        self.person_button.setObjectName("NavButton")
        self.person_button.setToolTip("Changer de profil")
        self.person_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.person_button.setIconSize(QSize(PERSON_ICON, PERSON_ICON))
        self.person_button.clicked.connect(self.profiles_requested)
        top.addWidget(self.person_button)
        self.user_button = QToolButton()
        self.user_button.setText("☰")
        self.user_button.setToolTip("Compte")
        self.user_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.user_button)
        server = QAction(f"Serveur : {session.client.base_url}", menu)
        server.setEnabled(False)
        menu.addAction(server)
        menu.addSeparator()
        settings = QAction("Réglages…", menu)
        settings.triggered.connect(self.open_settings)
        menu.addAction(settings)
        menu.addSeparator()
        self.switch_action = QAction("Changer de profil", menu)
        self.switch_action.triggered.connect(self.profiles_requested)
        menu.addAction(self.switch_action)
        add = QAction("Ajouter un profil…", menu)
        add.triggered.connect(self.add_profile_requested)
        menu.addAction(add)
        menu.addSeparator()
        self.logout_action = QAction("Se déconnecter", menu)
        self.logout_action.triggered.connect(self.logout_requested)
        menu.addAction(self.logout_action)
        self.show_person()
        self.user_button.setMenu(menu)
        top.addWidget(self.user_button)
        top.addSpacing(8)
        top.addWidget(WindowControls(), 0, Qt.AlignmentFlag.AlignTop)
        make_caption(bar)
        make_caption(name)
        lay.addWidget(bar)
        self.top_bar = bar

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.home_button = self._nav_button("Accueil")
        self.home_button.clicked.connect(self.go_home)
        self.requests_button = self._nav_button("Demandes")
        self.requests_button.setProperty("view_id", REQUESTS)
        self.requests_button.clicked.connect(self.open_requests)
        self.requests_button.hide()  # until the libraries are there: see _on_views
        self.waiting_label = QLabel(self)
        self.waiting_label.setObjectName("WaitingCount")
        self.waiting_label.setToolTip("Demandes à valider")
        self.waiting_label.hide()

        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        # mpv draws inside this page (never in history: it covers the current page).
        self.player_page = PlayerPage()
        self.stack.addWidget(self.player_page)
        self._was_maximized = False
        # Episode chosen during the credits: started once the current one has stopped.
        self._pending_next: Item | None = None
        self._pending_watched = False  # mark the stopped episode as watched first
        self._surprise_page: QWidget | None = None
        self._sleep_timer = QTimer(self)
        self._sleep_timer.setSingleShot(True)
        self._sleep_timer.timeout.connect(self._on_sleep)

        footer = QFrame()
        footer.setObjectName("TopBar")
        foot = QHBoxLayout(footer)
        foot.setContentsMargins(16, 6, 16, 6)
        self.playing_label = QLabel()
        self.playing_label.setObjectName("Muted")
        foot.addWidget(self.playing_label, 1)
        self.footer = footer
        footer.hide()
        lay.addWidget(footer)
        self._footer_timer = QTimer(self)
        self._footer_timer.setSingleShot(True)
        self._footer_timer.timeout.connect(footer.hide)

        QShortcut(QKeySequence(QKeySequence.StandardKey.Back), self, self.back)
        QShortcut(QKeySequence("Ctrl+F"), self, self._focus_search)

        self.home = HomePage(session)
        self._wire(self.home)
        self.home.library_requested.connect(self.open_library)
        self.home.play_requested.connect(self.play_title)
        self.home.resume_requested.connect(lambda item: self.play_title(item, resume=True))
        self.home.favorites_requested.connect(self.open_favorites)
        session.prefs_changed.connect(session.set_up_seerr)  # before the pages use it
        session.prefs_changed.connect(self.home.on_prefs_changed)
        session.prefs_changed.connect(self._update_tint)
        session.prefs_changed.connect(self.show_requests)
        self._show_root(self.home)
        self.home_button.setChecked(True)
        self.home.refresh()

        session.item_changed.connect(self._refresh_pages)
        session.playback.started.connect(self._on_playback_started)
        session.playback.finished.connect(self._on_playback_finished)
        session.playback.failed.connect(self._on_playback_failed)
        session.playback.fullscreen_changed.connect(self._set_fullscreen)
        session.playback.video_target = self.player_page.video_wid
        self.player_page.surface.send = session.playback.send_command
        self.player_page.stop_requested.connect(self._on_player_back)
        self.player_page.play_next.connect(self._play_next)
        self.player_page.next_cancelled.connect(self._leave_player)
        self.player_page.skip_to_next.connect(self._skip_to_next)
        session.playback.credits_reached.connect(self._on_credits)
        session.playback.skip_available.connect(self._on_skip_available)
        self.player_page.skip_requested.connect(session.playback.skip)
        # the player's own controls
        playback = session.playback
        playback.property_changed.connect(self.player_page.set_property)
        playback.tracks_changed.connect(self.player_page.set_tracks)
        controls = self.player_page.controls
        controls.toggle_pause.connect(playback.toggle_pause)
        controls.seek_relative.connect(playback.seek_relative)
        controls.seek_to.connect(lambda s, exact: playback.seek_to(s, exact=exact))
        controls.volume_changed.connect(playback.set_volume)
        controls.toggle_mute.connect(playback.toggle_mute)
        controls.toggle_fullscreen.connect(playback.toggle_fullscreen)
        controls.audio_selected.connect(playback.select_audio)
        controls.subtitle_selected.connect(playback.select_subtitle)
        controls.speed_selected.connect(playback.set_speed)
        controls.sleep_selected.connect(self._set_sleep)
        self.player_page.next_requested.connect(lambda ep: self._skip_to_next(ep, False))
        session.prefs_changed.connect(self.look_for_update)
        self.home.requests_requested.connect(self.open_requests)
        session.notice.connect(lambda text: self._show_footer(text, hide_after_ms=5000))
        session.requests_changed.connect(self.count_waiting)
        self._load_views()
        self.look_for_update()

    # -- updates ------------------------------------------------------------------------

    def look_for_update(self) -> None:
        if not update.supported():
            return
        beta = bool(self.session.cfg.prefs.get("beta"))
        self.session.run(lambda: update.find(beta), self._on_update, owner=self)

    def _on_update(self, found: update.Update | None) -> None:
        self._update = found
        self.update_button.setVisible(found is not None)

    def offer_update(self) -> None:
        if self._update is None or not ask(self._update, self):
            return
        installer = Installer(self._update, self)
        installer.ready.connect(self.window().close)
        installer.start()

    # -- top bar ------------------------------------------------------------------------

    def refresh_person(self) -> None:
        """Name and picture as they are on the server now."""
        self.session.run(self.session.client.me, self._on_me, owner=self)

    def _on_me(self, user: dict[str, Any]) -> None:
        cfg = self.session.cfg
        name, image = user.get("Name") or "", user.get("PrimaryImageTag") or ""
        if user.get("Id") != cfg.user_id or not name or (name, image) == (cfg.user_name, cfg.image):
            return
        cfg.user_name, cfg.image = name, image
        cfg.save()
        self.show_person()

    def show_person(self) -> None:
        """Name and picture of the person watching, when the PC has several."""
        cfg = self.session.cfg
        self.person_button.setVisible(cfg.several)
        self.switch_action.setVisible(cfg.several)
        self.logout_action.setText(
            f"Retirer {cfg.user_name} de ce PC" if cfg.several else "Se déconnecter"
        )
        if not cfg.several:
            return
        name = self.person_button.fontMetrics().elidedText(
            cfg.user_name, Qt.TextElideMode.ElideRight, 130
        )
        self.person_button.setText(" " + name.replace("&", "&&"))
        color, ratio = cfg.color_of(cfg.user_id), self.devicePixelRatioF()

        def show(img: QImage | None) -> None:
            pix = avatar(initial(cfg.user_name), color, PERSON_ICON, ratio, img)
            self.person_button.setIcon(QIcon(pix))

        show(None)
        profile = cfg.profile(cfg.user_id)
        if profile and profile.get("image"):
            client = self.session.client
            url = client.user_image_url(cfg.user_id, profile["image"])
            self.session.run(
                lambda: QImage.fromData(client.get_bytes(url)),
                lambda img: None if img.isNull() else show(img),
                lambda _exc: None,
                owner=self,
            )

    def _nav_button(self, text: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("NavButton")
        b.setCheckable(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.nav_group.addButton(b)
        self.nav_layout.addWidget(b)
        return b

    def _load_views(self) -> None:
        client = self.session.client
        self.session.run(client.user_views, self._on_views, owner=self)

    def _on_views(self, views: list[Item]) -> None:
        self.views = video_libraries(views)
        for view in self.views:
            b = self._nav_button(view.get("Name") or "")
            b.clicked.connect(lambda _c=False, v=view: self.open_library(v))
            b.setProperty("view_id", view.get("Id"))
        mine = self._nav_button("Ma liste")
        mine.clicked.connect(self.open_favorites)
        mine.setProperty("view_id", FAVORITES)
        # After the libraries.
        self.nav_layout.addWidget(self.requests_button)
        self.nav_layout.addWidget(self.waiting_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.show_requests()
        self.home.set_libraries(views)

    def show_requests(self) -> None:
        """« Demandes » is there once Seerr is set up."""
        self.requests_button.setVisible(self.session.seerr is not None)
        self.waiting_label.hide()
        self.count_waiting()

    def count_waiting(self) -> None:
        """The number of requests to decide, next to « Demandes ». Nothing for the others."""
        seerr = self.session.seerr
        if seerr is None:
            return

        def done(count: int) -> None:
            self.session.keep_seerr()
            self.waiting_label.setText(str(count))
            self.waiting_label.setVisible(count > 0 and self.session.seerr is seerr)

        self.session.run(seerr.waiting_count, done, lambda _e: None, owner=self)

    def open_requests(self) -> None:
        if self.session.seerr is None:
            return
        page = RequestsPage(self.session)
        self._wire(page)
        self._show_root(page)
        self._check_nav(REQUESTS)

    def _check_nav(self, view_id: str | None) -> None:
        for b in self.nav_group.buttons():
            if b is self.home_button:
                b.setChecked(view_id is None)
            elif b.property("view_id") == view_id:
                b.setChecked(True)

    def _focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _on_search(self) -> None:
        term = self.search_edit.text().strip()
        if term:
            self.search(term)

    # -- navigation ---------------------------------------------------------------------

    @property
    def current(self) -> QWidget | None:
        return self.history[-1] if self.history else None

    def _wire(self, page: QWidget) -> None:
        signal = getattr(page, "item_activated", None)
        if signal is not None:
            signal.connect(self.open_item)
        genre = getattr(page, "genre_requested", None)
        if genre is not None:
            genre.connect(self.open_genre)

        tint = getattr(page, "tint_changed", None)
        if tint is not None:
            tint.connect(self._update_tint)

    def _update_tint(self, *_: object) -> None:
        """The top bar takes the colour of the current page."""
        page = self.current
        tint = self.home.hero.tint if page is self.home else getattr(page, "tint", None)
        self.top_bar.set_color(tint or theme.page_color(None))

    def open_favorites(self) -> None:
        page = GridPage(self.session, "Ma liste", recursive=True, filters=["IsFavorite"],
                        include_item_types=SEARCH_TYPES)
        self._wire(page)
        self._show_root(page)
        self._check_nav(FAVORITES)

    def surprise_me(self) -> None:
        client = self.session.client

        def done(item: Item | None) -> None:
            if item is None:
                self._show_footer("Tout est déjà vu !", hide_after_ms=4000)
                return
            if self.current is self._surprise_page and len(self.history) > 1:
                self._drop(self.history.pop())  # another try replaces the first one
            self.open_item(item)
            self._surprise_page = self.current

        self.session.run(lambda: surprise(client), done, self._action_failed, owner=self)

    def _action_failed(self, exc: Exception) -> None:
        self._show_footer(f"Impossible : {exc}", hide_after_ms=6000)

    def show_item_menu(self, item: Item, pos: QPoint) -> None:
        menu = build_item_menu(self, self.session, item, play=self.play_title,
                               open_item=self.open_item, on_error=self._action_failed)
        if menu is not None:
            menu.aboutToHide.connect(menu.deleteLater)
            menu.popup(pos)

    def open_genre(self, name: str) -> None:
        self.push(GridPage(self.session, name, genres=[name], recursive=True,
                           include_item_types=["Movie", "Series"]))

    def play_title(self, item: Item, *, resume: bool = False) -> None:
        """« Lire » of the home banner: a movie or episode from where it was left, a
        series from its next episode (its page when there is none). `resume`: also resume a
        title already seen once (« Reprendre la lecture » row)."""
        if item.get("Type") == "Series":
            client, series_id = self.session.client, item["Id"]

            def done(next_up: list[Item]) -> None:
                if next_up:
                    self.play_title(next_up[0])
                else:
                    self.open_item(item)

            self.session.run(lambda: client.next_up(limit=1, series_id=series_id), done,
                             lambda _e: self.open_item(item), owner=self)
            return
        start = 0.0 if is_played(item) and not resume else resume_seconds(item)
        if not self.session.play(PlayRequest(item=item, start=start, auto_tracks=True)):
            self._show_footer("Une lecture est déjà en cours.", hide_after_ms=4000)

    def open_person(self, person: Item) -> None:
        name = person.get("Name") or ""
        self.push(GridPage(self.session, f"Avec {name}", person_ids=[person["Id"]],
                           recursive=True, include_item_types=["Movie", "Series"]))

    def _show_page(self, page: QWidget) -> None:
        """Switch pages with a short fade-in (never the player: its native video window
        cannot be drawn through an opacity effect)."""
        self.stack.setCurrentWidget(page)
        if page is self.player_page:
            return
        self._update_tint()
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", page)
        anim.setDuration(PAGE_FADE_MS)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        # Drop the effect afterwards: it would render the page offscreen for good.
        anim.finished.connect(lambda: page.setGraphicsEffect(None))
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _drop(self, page: QWidget) -> None:
        if page is self.home:
            return
        self.stack.removeWidget(page)
        page.deleteLater()

    def _show_root(self, page: QWidget) -> None:
        for old in self.history:
            self._drop(old)
        self.history = [page]
        if self.stack.indexOf(page) < 0:
            self.stack.addWidget(page)
        self._show_page(page)
        self._update_back()

    def push(self, page: QWidget) -> None:
        self._wire(page)
        self.history.append(page)
        self.stack.addWidget(page)
        self._show_page(page)
        self._update_back()

    def back(self) -> None:
        if self.in_player:
            self._on_player_back()
            return
        if len(self.history) <= 1:
            return
        self._drop(self.history.pop())
        self._show_page(self.history[-1])
        self._update_back()

    def _update_back(self) -> None:
        self.back_button.setEnabled(len(self.history) > 1)

    def go_home(self) -> None:
        self._show_root(self.home)
        self._check_nav(None)
        self.home.refresh()

    def open_library(self, view: Item) -> None:
        page = GridPage(
            self.session, view.get("Name") or "", parent_id=view["Id"], **library_query(view)
        )
        self._wire(page)
        self._show_root(page)
        self._check_nav(view.get("Id"))

    def search(self, term: str) -> None:
        page = GridPage(
            self.session,
            f"Résultats pour « {term} »",
            search_term=term,
            recursive=True,
            include_item_types=SEARCH_TYPES,
            show_tools=False,
        )
        current = self.current
        if isinstance(current, GridPage) and current.search_term:
            self.history.pop()  # replace the previous search instead of stacking them
            self._drop(current)
        self.push(page)

    def open_item(self, item: Item) -> None:
        kind = item.get("Type")
        if kind in PERSON_TYPES:
            self.open_person(item)
        elif kind == "Request":
            self.push(RequestPage(self.session, item["Seerr"]))
        elif kind == "Category":
            self.push(CategoryPage(self.session, item))
        elif kind == "Series":
            self.push(SeriesPage(self.session, item))
        elif kind == "Season" and item.get("SeriesId"):
            series = {"Id": item["SeriesId"], "Type": "Series", "Name": item.get("SeriesName")}
            self.push(SeriesPage(self.session, series, initial_season_id=item.get("Id")))
        elif kind in CONTAINER_TYPES:
            self.push(GridPage(self.session, item.get("Name") or "", parent_id=item["Id"]))
        else:
            self.push(DetailsPage(self.session, item))

    def _refresh_pages(self, item_id: str | None = None) -> None:
        for page in self.history:
            refresh: Callable[[str | None], None] | None = getattr(page, "refresh", None)
            if refresh is not None:
                refresh(item_id)

    # -- playback -------------------------------------------------------------------------

    def _show_footer(self, text: str, *, hide_after_ms: int | None = None) -> None:
        self.playing_label.setText(text)
        self.footer.show()
        if hide_after_ms:
            self._footer_timer.start(hide_after_ms)
        else:
            self._footer_timer.stop()

    @property
    def in_player(self) -> bool:
        return self.stack.currentWidget() is self.player_page

    def _on_playback_started(self, item: Item) -> None:
        self._footer_timer.stop()
        self.footer.hide()
        self.top_bar.hide()
        self.player_page.start(playback_title(item))
        self.stack.setCurrentWidget(self.player_page)
        if item.get("Type") == "Episode" and item.get("SeriesId"):
            self._find_next_for_controls(item)

    def _find_next_for_controls(self, item: Item) -> None:
        """« Épisode suivant » button of the controls, when there is one."""
        client = self.session.client
        series_id, current = item["SeriesId"], item["Id"]

        def done(episode: Item | None) -> None:
            if self.session.playback.current is item:
                self.player_page.set_next_episode(episode)

        self.session.run(
            lambda: next_episode(client.episodes(series_id), current), done, owner=self
        )

    def _leave_player(self) -> None:
        if not self.in_player:
            return
        self._set_fullscreen(False)
        self.player_page.stop()
        self.top_bar.show()
        if self.current is not None:
            self._show_page(self.current)

    def _set_fullscreen(self, on: bool) -> None:
        """Follow mpv's fullscreen property (f, double-click, Esc) with the main window."""
        window = self.window()
        if on and self.in_player:
            if not window.isFullScreen():
                self._was_maximized = window.isMaximized()
                window.showFullScreen()
            self.player_page.set_immersive(True)
        elif not on and window.isFullScreen():
            self.player_page.set_immersive(False)
            if self._was_maximized:
                window.showMaximized()
            else:
                window.showNormal()

    def open_settings(self) -> None:
        if SettingsDialog(self.session.cfg, self).exec():
            app = QApplication.instance()
            if isinstance(app, QApplication):
                theme.apply(app, str(self.session.cfg.prefs.get("theme", "system")))
            self.session.prefs_changed.emit()

    def _on_player_back(self) -> None:
        if self.session.playback.is_playing:
            self.session.playback.request_stop()  # `finished` brings us back
        else:
            self._leave_player()  # up-next screen

    def _set_sleep(self, minutes: int) -> None:
        self._sleep_timer.stop()
        if minutes > 0:
            self._sleep_timer.start(minutes * 60_000)

    def _on_sleep(self) -> None:
        self.player_page.controls.set_sleep(0)
        playback = self.session.playback
        if playback.is_playing:
            playback.pause()
            playback.show_text("Minuteur : lecture en pause. Bonne nuit !")
        else:
            self._leave_player()  # do not start the next episode offered on screen

    def _offers_next(self, item: Item) -> bool:
        return (
            self.in_player
            and self.player_page.controls.sleep != SLEEP_AT_END
            and item.get("Type") == "Episode"
            and bool(item.get("SeriesId"))
            and bool(self.session.cfg.prefs.get("autoplay_next", True))
        )

    def _wants_next(self, item: Item, state: PlaybackState) -> bool:
        return state.reached_end and self._offers_next(item)

    def _on_credits(self, item: Item) -> None:
        """End credits started: offer the next episode over the video."""
        if not self._offers_next(item):
            return
        client = self.session.client
        series_id, current = item["SeriesId"], item["Id"]

        def offer(episode: Item | None) -> None:
            playback = self.session.playback
            if episode is None or not self.in_player or playback.current is not item:
                return
            self.player_page.offer_during_credits(episode)

        self.session.run(
            lambda: next_episode(client.episodes(series_id), current), offer, owner=self
        )

    def _on_skip_available(self, zone: Zone | None) -> None:
        """Intro or recap playing (or over): show or hide « Passer le générique »."""
        if zone is not None and self.in_player and self.session.playback.is_playing:
            self.player_page.show_skip(zone)
        else:
            self.player_page.hide_skip()

    def _skip_to_next(self, episode: Item, mark_watched: bool = True) -> None:
        """Stop this episode and play `episode`: from the credits card (the one stopped
        counts as watched) or the controls' « Épisode suivant » (it does not)."""
        playback = self.session.playback
        if not playback.is_playing:
            self._play_next(episode)
            return
        self._pending_next = episode
        self._pending_watched = mark_watched
        playback.request_stop()  # `finished` starts it

    def _find_next(self, item: Item) -> None:
        client = self.session.client
        series_id, current = item["SeriesId"], item["Id"]
        self.player_page.show_loading()
        self.session.run(
            lambda: next_episode(client.episodes(series_id), current),
            self._offer_next,
            lambda _e: self._leave_player(),
            owner=self,
        )

    def _offer_next(self, episode: Item | None) -> None:
        if not self.in_player or self.session.playback.is_playing:
            return
        if episode is None:
            self._leave_player()  # last episode
        else:
            self.player_page.offer_next(episode)

    def _play_next(self, episode: Item) -> None:
        start = 0.0 if is_played(episode) else resume_seconds(episode)
        req = PlayRequest(
            item=episode,
            start=start,
            auto_tracks=True,
            kept=self.session.playback.kept,
            fullscreen=self.window().isFullScreen(),  # stay as we are
            skip_intro=start == 0,  # a resumed episode is already past its intro
        )
        if not self.session.play(req):
            self._leave_player()
            return
        self._follow(episode)

    def _follow(self, episode: Item) -> None:
        """The player was opened on an episode's page: « Retour » shows the new episode's."""
        page = self.current
        if (
            isinstance(page, DetailsPage)
            and page.item.get("Type") == "Episode"
            and page.item.get("SeriesId") == episode.get("SeriesId")
        ):
            self._drop(self.history.pop())
            page = DetailsPage(self.session, episode)
            self._wire(page)
            self.history.append(page)
            self.stack.addWidget(page)

    def _on_playback_finished(self, item: Item, state: PlaybackState) -> None:
        if item.get("Type") == "Trailer":
            self._pending_next = None
            self._leave_player()
            return
        wants_next = self._wants_next(item, state)
        pending, self._pending_next = self._pending_next, None
        if pending is None and self.player_page.controls.sleep == SLEEP_AT_END:
            self.player_page.controls.set_sleep(0)
        if pending is not None and self.in_player:
            if self._pending_watched:
                # Stopped during the credits: the server may not count it as watched yet.
                client, item_id = self.session.client, item["Id"]
                self.session.run(
                    lambda: client.set_played(item_id, True),
                    lambda _d: self.session.item_changed.emit(item_id),
                    owner=self,
                )
            self._play_next(pending)
            return
        if wants_next:
            self._refresh_pages(None)
            self._find_next(item)
            return
        self._leave_player()
        if state.reached_end:
            text = f"Terminé : {playback_title(item)}"
        else:
            text = f"Arrêté à {fmt_time(state.position)} : {playback_title(item)}"
        self._show_footer(text, hide_after_ms=8000)
        self._refresh_pages(None)
        window = self.window()
        window.activateWindow()
        window.raise_()

    def _on_playback_failed(self, item: Item, message: str) -> None:
        self._pending_next = None
        self._leave_player()
        self._show_footer("", hide_after_ms=1)
        if item.get("Type") == "Trailer":
            self._trailer_failed(item, message)
            return
        QMessageBox.warning(
            self, "Lecture impossible", f"{playback_title(item)}\n\n{message}"
        )
        self._refresh_pages(None)


    def _trailer_failed(self, item: Item, message: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Warning, "Bande-annonce indisponible",
                          f"{item.get('Name', '')}\n\n{message}", parent=self)
        youtube = box.addButton("Ouvrir sur YouTube", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Fermer", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is youtube and item.get("TrailerUrl"):
            QDesktopServices.openUrl(QUrl(item["TrailerUrl"]))
