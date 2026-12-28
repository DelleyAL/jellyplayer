"""Login screen: server URL, user, password. Only the token and user id are saved."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from jellyplayer import config
from jellyplayer.api import AuthError, JellyfinClient, JellyfinError, NotFoundError, normalize_url
from jellyplayer.ui import workers

DEFAULT_SERVER = "http://jellyfin.local"

ClientFactory = Callable[..., JellyfinClient]


def login_error_message(exc: Exception, server: str) -> str:
    if isinstance(exc, AuthError):
        return "Nom d'utilisateur ou mot de passe incorrect."
    if isinstance(exc, NotFoundError):
        return (
            f"Aucun serveur Jellyfin à l'adresse {server} (404). "
            "Vérifiez l'URL et le port."
        )
    if isinstance(exc, JellyfinError):
        if "Délai" in str(exc):
            return f"Le serveur {server} ne répond pas (délai dépassé)."
        return (
            f"Serveur injoignable ({server}). Vérifiez l'adresse et que le PC est "
            "sur le réseau local."
        )
    if isinstance(exc, ValueError):  # not JSON: not a Jellyfin server
        return f"La réponse de {server} n'est pas celle d'un serveur Jellyfin."
    return f"Erreur inattendue : {exc}"


class LoginPage(QWidget):
    logged_in = Signal(object)  # JellyfinClient, authenticated
    back_requested = Signal()  # to the people of this PC

    def __init__(
        self,
        cfg: config.Config,
        client_factory: ClientFactory = JellyfinClient,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.client_factory = client_factory

        outer = QVBoxLayout(self)
        outer.addStretch(1)
        card = QFrame()
        card.setObjectName("LoginCard")
        card.setFixedWidth(440)
        outer.addWidget(card, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch(2)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(32, 28, 32, 28)
        lay.setSpacing(14)
        self.title = title = QLabel("JellyPlayer")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Connexion à votre serveur Jellyfin")
        subtitle.setObjectName("Muted")
        lay.addWidget(title)
        lay.addWidget(subtitle)
        lay.addSpacing(6)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.server_edit = QLineEdit(cfg.server_url or DEFAULT_SERVER)
        self.server_edit.setPlaceholderText(DEFAULT_SERVER)
        self.user_edit = QLineEdit()
        self.user_edit.setPlaceholderText("Nom d'utilisateur")
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("Mot de passe")
        form.addRow("Serveur", self.server_edit)
        form.addRow("Utilisateur", self.user_edit)
        form.addRow("Mot de passe", self.password_edit)
        lay.addLayout(form)

        self.message = QLabel("")
        self.message.setWordWrap(True)
        self.message.hide()
        lay.addWidget(self.message)

        self.button = QPushButton("Se connecter")
        self.button.setObjectName("Primary")
        self.button.setDefault(True)
        lay.addWidget(self.button)
        self.back_button = QPushButton("Retour")
        self.back_button.setObjectName("Link")
        self.back_button.clicked.connect(self.back_requested)
        self.back_button.hide()
        lay.addWidget(self.back_button, 0, Qt.AlignmentFlag.AlignHCenter)

        self.button.clicked.connect(self.submit)
        for edit in (self.server_edit, self.user_edit, self.password_edit):
            edit.returnPressed.connect(self.submit)
            edit.textChanged.connect(self._update_button)
        self._busy = False
        self._update_button()

    def _update_button(self) -> None:
        ready = bool(self.server_edit.text().strip() and self.user_edit.text().strip())
        self.button.setEnabled(ready and not self._busy)

    def set_message(self, text: str, *, error: bool = False) -> None:
        if not text:
            self.message.hide()
            return
        self.message.setText(text)
        self.message.setObjectName("Error" if error else "Muted")
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)
        self.message.show()

    def prepare(self, *, user_name: str = "", add: bool = False, can_go_back: bool = False) -> None:
        """For the first sign-in, another person (`add`) or a session that has expired."""
        self.title.setText("Ajouter un profil" if add else "JellyPlayer")
        self.server_edit.setText(self.cfg.server_url or DEFAULT_SERVER)
        self.user_edit.setText(user_name)
        self.password_edit.clear()
        self.back_button.setVisible(can_go_back)
        self.set_message("")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for w in (self.server_edit, self.user_edit, self.password_edit, self.back_button):
            w.setEnabled(not busy)
        self.button.setText("Connexion…" if busy else "Se connecter")
        self._update_button()

    def focus_first_empty(self) -> None:
        for edit in (self.server_edit, self.user_edit, self.password_edit):
            if not edit.text():
                edit.setFocus()
                return
        self.password_edit.setFocus()

    def submit(self) -> None:
        if self._busy or not self.button.isEnabled():
            return
        server = normalize_url(self.server_edit.text())
        user = self.user_edit.text().strip()
        password = self.password_edit.text()
        self.server_edit.setText(server)
        self._set_busy(True)
        self.set_message("Connexion au serveur…")
        factory, device_id = self.client_factory, self.cfg.device_id_for(user)

        def work() -> tuple[JellyfinClient, dict[str, Any]]:
            client = factory(server, device_id)
            try:
                info = client.public_info()
                client.authenticate(user, password)
            except BaseException:
                client.close()
                raise
            return client, info

        workers.run(
            work,
            lambda result: self._on_success(server, user, device_id, *result),
            lambda exc: self._on_failure(server, exc),
            owner=self,
        )

    def _on_success(
        self,
        server: str,
        user: str,
        device_id: str,
        client: JellyfinClient,
        _info: dict[str, Any],
    ) -> None:
        self._set_busy(False)
        self.password_edit.clear()
        self.set_message("")
        # Never a session to close here: the same name keeps its device id, and the server
        # then replaces that person's session by itself.
        self.cfg.signed_in(
            server_url=server,
            device_id=device_id,
            token=client.token or "",
            user_id=client.user_id or "",
            user_name=user,
        )
        self.cfg.save()
        self.logged_in.emit(client)

    def _on_failure(self, server: str, exc: Exception) -> None:
        self._set_busy(False)
        self.set_message(login_error_message(exc, server), error=True)
        self.password_edit.selectAll()
        self.password_edit.setFocus()
