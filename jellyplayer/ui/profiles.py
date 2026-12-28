"""« Qui regarde ? »: the people who signed in on this PC (same screen as web/js/app.js)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from jellyplayer import config
from jellyplayer.api import JellyfinClient
from jellyplayer.ui import workers

AVATAR = 112
ADD_COLOR = "#59626d"

Profile = dict[str, Any]


def initial(name: str | None) -> str:
    return ((name or "").strip()[:1] or "?").upper()


def avatar(text: str, color: str, size: int, ratio: float = 1.0,
           picture: QImage | None = None) -> QPixmap:
    """A circle with the person's picture, or their first letter."""
    pix = QPixmap(QSize(size, size) * ratio)
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    circle = QPainterPath()
    circle.addEllipse(QRectF(0, 0, size, size))
    p.fillPath(circle, QColor(color))
    if picture is not None and not picture.isNull():
        side = min(picture.width(), picture.height())
        left, top = (picture.width() - side) // 2, (picture.height() - side) // 2
        p.setClipPath(circle)
        p.drawImage(QRectF(0, 0, size, size), picture, QRectF(left, top, side, side))
    else:
        font = QFont(p.font())
        font.setPixelSize(max(1, int(size * 0.43)))
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("white"))
        p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    return pix


def load_picture(
    factory: Callable[..., JellyfinClient],
    profile: Profile,
    on_done: Callable[[QImage], None],
    owner: QWidget,
) -> None:
    """The person's picture from the server; nothing happens without one."""
    if not profile.get("image"):
        return

    def work() -> QImage:
        client = factory(profile["server_url"], profile.get("device_id") or "")
        try:
            return QImage.fromData(
                client.get_bytes(client.user_image_url(profile["user_id"], profile["image"]))
            )
        finally:
            client.close()

    workers.run(
        work,
        lambda img: None if img.isNull() else on_done(img),
        lambda _exc: None,  # the letter stays
        owner=owner,
    )


class ProfilesPage(QWidget):
    chosen = Signal(str)  # user id
    add_requested = Signal()
    back_requested = Signal()

    def __init__(
        self,
        cfg: config.Config,
        client_factory: Callable[..., JellyfinClient] = JellyfinClient,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.client_factory = client_factory
        self.buttons: list[QToolButton] = []

        lay = QVBoxLayout(self)
        lay.addStretch(3)
        title = QLabel("Qui regarde ?")
        title.setObjectName("ItemTitle")
        lay.addWidget(title, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(26)
        self.row = QHBoxLayout()
        self.row.setSpacing(18)
        lay.addLayout(self.row)
        lay.addSpacing(26)
        self.back_button = QPushButton("Retour")
        self.back_button.clicked.connect(self.back_requested)
        lay.addWidget(self.back_button, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(4)

    def refresh(self, *, can_go_back: bool = False) -> None:
        """Show the people as they are in the settings now."""
        while (entry := self.row.takeAt(0)) is not None:
            if (w := entry.widget()) is not None:
                w.hide()
                w.deleteLater()
        self.buttons = []
        self.row.addStretch(1)
        for profile in self.cfg.profiles:
            self._add_person(profile)
        self.add_button = self._button("Ajouter un profil", "+", ADD_COLOR)
        self.add_button.clicked.connect(self.add_requested)
        self.row.addStretch(1)
        self.back_button.setVisible(can_go_back)
        ids = [p["user_id"] for p in self.cfg.profiles]
        last = ids.index(self.cfg.user_id) if self.cfg.user_id in ids else 0
        self.buttons[last].setFocus()

    def _add_person(self, profile: Profile) -> None:
        user_id, name = profile["user_id"], profile.get("user_name") or ""
        color = self.cfg.color_of(user_id)
        button = self._button(name, initial(name), color)
        button.clicked.connect(lambda: self.chosen.emit(user_id))
        ratio = self.devicePixelRatioF()
        load_picture(
            self.client_factory,
            profile,
            lambda img: button.setIcon(QIcon(avatar("", color, AVATAR, ratio, img))),
            button,
        )

    def _button(self, name: str, letter: str, color: str) -> QToolButton:
        b = QToolButton()
        b.setObjectName("Person")
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        b.setIconSize(QSize(AVATAR, AVATAR))
        b.setIcon(QIcon(avatar(letter, color, AVATAR, self.devicePixelRatioF())))
        b.setFixedWidth(AVATAR + 60)
        b.setToolTip(name)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.row.addWidget(b)
        b.ensurePolished()  # the theme's font: needed to measure the name
        text = b.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, AVATAR + 44)
        b.setText(text.replace("&", "&&"))
        self.buttons.append(b)
        return b

    def keyPressEvent(self, event: Any) -> None:  # noqa: N802
        focused = self.focusWidget()
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and focused in self.buttons:
            focused.click()
        elif event.key() == Qt.Key.Key_Escape and self.back_button.isVisible():
            self.back_requested.emit()
        else:
            super().keyPressEvent(event)
