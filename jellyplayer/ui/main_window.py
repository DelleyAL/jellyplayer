"""Main window: sign-in, « Qui regarde ? » or the app itself (shell.py)."""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QEvent,
    QObject,
    Qt,
)
from PySide6.QtGui import (
    QCloseEvent,
    QCursor,
    QGuiApplication,
    QMouseEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from jellyplayer import config
from jellyplayer.api import JellyfinClient
from jellyplayer.ui.login import ClientFactory, LoginPage
from jellyplayer.ui.playback import PlaybackController
from jellyplayer.ui.profiles import ProfilesPage
from jellyplayer.ui.session import Session
from jellyplayer.ui.shell import Shell
from jellyplayer.ui.titlebar import (
    IS_WINDOWS,
    WindowControls,
    apply_native_styles,
    handle_native_event,
    make_caption,
)

log = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    def __init__(
        self,
        cfg: config.Config,
        *,
        client_factory: ClientFactory = JellyfinClient,
        cache_dir: Path | None = None,
        playback_factory: Callable[[JellyfinClient], PlaybackController] | None = None,
    ) -> None:
        super().__init__()
        self.cfg = cfg
        self.client_factory = client_factory
        self.cache_dir = cache_dir
        self.playback_factory = playback_factory
        self.session: Session | None = None
        self.shell: Shell | None = None
        self.setWindowTitle("JellyPlayer")
        # Windows: the app's top bar is the title bar (see titlebar.py). macOS and Linux
        # keep their own title bar (traffic lights, window manager).
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, IS_WINDOWS)
        self.setMinimumSize(900, 600)
        self.fit_to_screen()

        central = QWidget()
        central_lay = QVBoxLayout(central)
        central_lay.setContentsMargins(0, 0, 0, 0)
        central_lay.setSpacing(0)
        # Title bar of the login screen (the shell has its own top bar).
        self.login_bar = QFrame()
        self.login_bar.setObjectName("TopBar")
        login_lay = QHBoxLayout(self.login_bar)
        login_lay.setContentsMargins(16, 0, 0, 0)
        self.login_bar.setMinimumHeight(36)
        login_title = QLabel("JellyPlayer")
        login_title.setObjectName("Muted")
        login_lay.addWidget(login_title)
        login_lay.addStretch(1)
        login_lay.addWidget(WindowControls())
        make_caption(self.login_bar)
        make_caption(login_title)
        central_lay.addWidget(self.login_bar)
        self.stack = QStackedWidget()
        central_lay.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.login = LoginPage(cfg, client_factory)
        self.login.logged_in.connect(self._on_logged_in)
        self.stack.addWidget(self.login)
        self.profiles = ProfilesPage(cfg, client_factory)
        self.profiles.chosen.connect(self.open_profile)
        self.profiles.add_requested.connect(self.add_profile)
        self.profiles.back_requested.connect(self._back_to_shell)
        self.login.back_requested.connect(self._leave_login)
        self.stack.addWidget(self.profiles)

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

        if cfg.several or (cfg.profiles and not cfg.user_id):
            self.show_profiles()
        elif cfg.is_logged_in:
            self.start_session(self._client())
        else:
            self.show_login(user_name=cfg.user_name)

    def _client(self) -> JellyfinClient:
        cfg = self.cfg
        return self.client_factory(cfg.server_url, cfg.device_id, cfg.token, cfg.user_id)

    def fit_to_screen(self) -> None:
        """Open centered on the screen under the mouse, never larger than its free area.

        A fixed 1360x860 window did not fit a 150 % scaled laptop screen (912 px of free
        height): Windows put its title bar above the screen, out of reach.
        """
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(1360, 860)
            return
        free = screen.availableGeometry()
        title_bar = 0  # no Windows title bar: the app's top bar is part of the client
        w = max(self.minimumWidth(), min(1360, int(free.width() * 0.9)))
        h = max(self.minimumHeight(), min(860, int(free.height() * 0.9) - title_bar))
        w, h = min(w, free.width()), min(h, free.height() - title_bar)
        self.resize(w, h)
        x = free.x() + (free.width() - w) // 2
        y = free.y() + max(0, (free.height() - h - title_bar) // 2)
        self.move(x, y)  # top-left of the frame: the title bar stays on screen

    # -- profiles ---------------------------------------------------------------------------

    def show_profiles(self) -> None:
        """« Qui regarde ? »; the current person's pages stay open behind it."""
        self.login_bar.show()
        self.profiles.refresh(can_go_back=self.shell is not None)
        self.stack.setCurrentWidget(self.profiles)

    def open_profile(self, user_id: str) -> None:
        if self.shell is not None and user_id == self.cfg.user_id:
            self._back_to_shell()
            return
        profile = self.cfg.profile(user_id)
        if profile is None:
            return
        if not profile.get("token"):
            self.show_login("Reconnectez ce profil.", user_name=profile.get("user_name") or "")
            return
        self._close_session()
        self.cfg.pick(user_id)
        self.cfg.save()
        self.start_session(self._client())

    def add_profile(self) -> None:
        self.show_login(add=True)

    def _back_to_shell(self) -> None:
        if self.shell is None:
            return
        self.stack.setCurrentWidget(self.shell)
        self.login_bar.hide()

    def _leave_login(self) -> None:
        # Added from the menu with only one person: straight back to their pages.
        if self.shell is not None and not self.cfg.several:
            self._back_to_shell()
        else:
            self.show_profiles()

    def _on_logged_in(self, client: JellyfinClient) -> None:
        self._close_session()  # the person who was watching before
        self.start_session(client)

    def _close_session(self) -> None:
        client = self._end_session()
        if client is not None:
            client.close()

    def show_login(self, message: str = "", *, user_name: str = "", add: bool = False) -> None:
        self.login_bar.show()
        self.stack.setCurrentWidget(self.login)
        self.login.prepare(
            user_name=user_name,
            add=add,
            can_go_back=self.shell is not None or self.cfg.several or (
                bool(self.cfg.profiles) and not self.cfg.user_id
            ),
        )
        self.login.set_message(message, error=bool(message))
        self.login.focus_first_empty()

    def start_session(self, client: JellyfinClient) -> None:
        playback = self.playback_factory(client) if self.playback_factory else None
        self.session = Session(self.cfg, client, cache_dir=self.cache_dir, playback=playback)
        self.session.auth_failed.connect(self._on_auth_failed)
        self.session.images.prune_async()
        self.shell = Shell(self.session)
        self.shell.logout_requested.connect(self.logout)
        self.shell.profiles_requested.connect(self.show_profiles)
        self.shell.add_profile_requested.connect(self.add_profile)
        self.stack.addWidget(self.shell)
        self.stack.setCurrentWidget(self.shell)
        self.login_bar.hide()
        self.shell.refresh_person()

    def _end_session(self) -> JellyfinClient | None:
        if self.session is None:
            return None
        client = self.session.client
        self.session.close()
        if self.shell is not None:
            self.shell.player_page.dispose()
            self.stack.removeWidget(self.shell)
            self.shell.deleteLater()
        self.session, self.shell = None, None
        return client

    def logout(self) -> None:
        client = self._end_session()
        if client is not None:

            def work() -> None:
                try:
                    client.logout()  # POST /Sessions/Logout: revokes the token
                finally:
                    client.close()

            from jellyplayer.ui import workers

            workers.run(work, on_error=lambda e: log.info("Déconnexion serveur : %s", e))
        self.cfg.clear_auth()
        self.cfg.save()
        if self.cfg.profiles:
            self.show_profiles()
        else:
            self.show_login()

    def _on_auth_failed(self, _message: str) -> None:
        if self.session is None:
            return
        client = self._end_session()
        if client is not None:
            client.close()
        self.cfg.expire()
        self.cfg.save()
        self.show_login(
            "Session expirée ou refusée par le serveur : reconnectez-vous.",
            user_name=self.cfg.user_name,
        )

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and isinstance(event, QMouseEvent)
            and event.button() == Qt.MouseButton.BackButton
            and self.shell is not None
            and self.isActiveWindow()
        ):
            if self.stack.currentWidget() is self.shell:
                self.shell.back()
            elif self.stack.currentWidget() is self.login:
                self._leave_login()
            else:
                self._back_to_shell()
            return True
        return super().eventFilter(obj, event)

    # -- own title bar ----------------------------------------------------------------------

    def nativeEvent(self, event_type: Any, message: Any) -> Any:
        if sys.platform == "win32" and bytes(event_type) == b"windows_generic_MSG":
            result = handle_native_event(self, int(message))
            if result is not None:
                return True, result
        return super().nativeEvent(event_type, message)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        apply_native_styles(self)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            apply_native_styles(self)  # Qt drops them when leaving fullscreen
            for controls in self.findChildren(WindowControls):
                controls.sync()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.session is not None:
            self.session.close()  # closes mpv and sends the final position
        super().closeEvent(event)
