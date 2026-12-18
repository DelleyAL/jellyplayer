"""Player page: mpv draws the video inside the main window (like a streaming app).

The video surface is a native child window whose id is handed to mpv (`wid`); mpv then
creates its own child window inside it. On Windows an embedded mpv window is transparent
to the mouse and never gets the keyboard focus, so the surface receives the input and
forwards it to mpv (`mouse`, `keydown`/`keyup`, `keypress`): that is what makes mpv's
on-screen controller (seek bar, volume, tracks) and its key bindings work.
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QShortcut,
    QWheelEvent,
)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from jellyplayer.segments import Zone, ZoneKind
from jellyplayer.ui import theme
from jellyplayer.ui.labels import episode_code
from jellyplayer.ui.titlebar import WindowControls, make_caption

CURSOR_HIDE_MS = 2000
NEXT_COUNTDOWN = 10  # seconds before the next episode starts
WINDOW_POLL_MS = 150
OVERLAY_MARGIN = (40, 110)  # right, bottom: above mpv's seek bar
FLOATING_BACKGROUND = "#101216"  # opaque: the card stays readable over bright credits

# Qt keys without text -> mpv key names (see mpv's input.conf documentation).
MPV_KEYS: dict[Qt.Key, str] = {
    Qt.Key.Key_Space: "SPACE",
    Qt.Key.Key_Left: "LEFT",
    Qt.Key.Key_Right: "RIGHT",
    Qt.Key.Key_Up: "UP",
    Qt.Key.Key_Down: "DOWN",
    Qt.Key.Key_Escape: "ESC",
    Qt.Key.Key_Return: "ENTER",
    Qt.Key.Key_Enter: "KP_ENTER",
    Qt.Key.Key_Backspace: "BS",
    Qt.Key.Key_Tab: "TAB",
    Qt.Key.Key_Delete: "DEL",
    Qt.Key.Key_Insert: "INS",
    Qt.Key.Key_Home: "HOME",
    Qt.Key.Key_End: "END",
    Qt.Key.Key_PageUp: "PGUP",
    Qt.Key.Key_PageDown: "PGDWN",
    Qt.Key.Key_MediaPlay: "PLAY",
    Qt.Key.Key_MediaPause: "PAUSE",
    Qt.Key.Key_MediaTogglePlayPause: "PLAYPAUSE",
    Qt.Key.Key_MediaStop: "STOP",
    Qt.Key.Key_MediaNext: "NEXT",
    Qt.Key.Key_MediaPrevious: "PREV",
    Qt.Key.Key_VolumeUp: "VOLUME_UP",
    Qt.Key.Key_VolumeDown: "VOLUME_DOWN",
    Qt.Key.Key_VolumeMute: "MUTE",
    **{getattr(Qt.Key, f"Key_F{i}"): f"F{i}" for i in range(1, 13)},
}
MODIFIER_KEYS = {
    Qt.Key.Key_Shift,
    Qt.Key.Key_Control,
    Qt.Key.Key_Alt,
    Qt.Key.Key_Meta,
    Qt.Key.Key_AltGr,
}
MOUSE_BUTTONS: dict[Qt.MouseButton, str] = {
    Qt.MouseButton.LeftButton: "MBTN_LEFT",
    Qt.MouseButton.RightButton: "MBTN_RIGHT",
    Qt.MouseButton.MiddleButton: "MBTN_MID",
}


def mpv_key_name(key: int, text: str, modifiers: Qt.KeyboardModifier) -> str | None:
    """Name of a key press for mpv's `keypress` command, e.g. "SPACE", "f", "Ctrl+LEFT"."""
    try:
        qkey = Qt.Key(key)
    except ValueError:
        return None
    if qkey in MODIFIER_KEYS:
        return None
    ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
    alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)
    shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
    name = MPV_KEYS.get(qkey)
    if name is None:
        if text and text.isprintable() and not ctrl and not alt:
            return text  # already shifted: "F", "#", "!"…
        name = QKeySequence(key).toString().lower()
        if not name or len(name) != 1:
            return None
        shift = False  # Ctrl+Shift+letter: keep it simple, mpv names it by the letter
    prefix = "".join(
        p for p, on in (("Ctrl+", ctrl), ("Alt+", alt), ("Shift+", shift and len(name) > 1)) if on
    )
    return prefix + name


class Spinner(QWidget):
    """Spinning ring shown while the stream opens."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(72, 72)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._step)

    def start(self) -> None:
        self._angle = 0
        self._timer.start()
        self.show()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    @property
    def running(self) -> bool:
        return self._timer.isActive()

    def _step(self) -> None:
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = 6.0
        rect = QRectF(self.rect()).adjusted(width, width, -width, -width)
        p.setPen(QPen(QColor(255, 255, 255, 30), width))
        p.drawEllipse(rect)
        pen = QPen(QColor(theme.ACCENT), width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, int(-self._angle * 16), 100 * 16)
        p.end()


def has_child_window(hwnd: int) -> bool:
    """True once mpv has created its video window inside `hwnd`. Windows only."""
    if sys.platform != "win32" or not hwnd:
        return False
    from ctypes import wintypes

    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    gw_child = 5
    return bool(user32.GetWindow(wintypes.HWND(hwnd), gw_child))


class UpNext(QFrame):
    """« Épisode suivant » card with a countdown, shown when an episode ends."""

    play_now = Signal()
    cancelled = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("UpNext")
        self.setFixedWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(6)
        head = QLabel("Épisode suivant")
        head.setObjectName("Muted")
        self.series = QLabel()
        self.series.setObjectName("ItemSeries")
        self.name = QLabel()
        self.name.setObjectName("SectionTitle")
        self.name.setWordWrap(True)
        self.countdown = QLabel()
        self.countdown.setObjectName("Muted")
        buttons = QHBoxLayout()
        self.play_button = QPushButton("▶  Lire maintenant")
        self.play_button.setObjectName("Primary")
        self.cancel_button = QPushButton("Annuler")
        for b in (self.play_button, self.cancel_button):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_button.clicked.connect(self.play_now)
        self.cancel_button.clicked.connect(self.cancelled)
        buttons.addWidget(self.play_button)
        buttons.addWidget(self.cancel_button)
        buttons.addStretch(1)
        for w in (head, self.series, self.name, self.countdown):
            lay.addWidget(w)
        lay.addSpacing(8)
        lay.addLayout(buttons)

        self.floating = False  # own window over the video: paints its own background
        self.remaining = 0
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)

    def offer(self, item: dict[str, Any], seconds: int = NEXT_COUNTDOWN) -> None:
        self.series.setText(item.get("SeriesName") or "")
        code = episode_code(item)
        name = item.get("Name") or ""
        self.name.setText(f"{code} · {name}" if code else name)
        self.remaining = seconds
        self._render()
        self.show()
        self.play_button.setFocus()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    @property
    def active(self) -> bool:
        return self._timer.isActive()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if not self.floating:
            super().paintEvent(event)
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.BORDER), 1.0))
        p.setBrush(QColor(FLOATING_BACKGROUND))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.end()

    def _render(self) -> None:
        self.countdown.setText(f"Lecture dans {self.remaining} s")

    def _tick(self) -> None:
        self.remaining -= 1
        if self.remaining <= 0:
            self._timer.stop()
            self.play_now.emit()
        else:
            self._render()


class VideoSurface(QWidget):
    """Black native window that mpv renders into; forwards mouse and keyboard to mpv."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("VideoSurface")
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        # Input for mpv: set by the shell to PlaybackController.send_command.
        self.send: Callable[..., None] | None = None
        # Gets key presses first (True = handled, not sent to mpv).
        self.key_hook: Callable[[QKeyEvent], bool] | None = None

        lay = QVBoxLayout(self)
        lay.addStretch(1)
        self.spinner = Spinner(self)
        lay.addWidget(self.spinner, 0, Qt.AlignmentFlag.AlignHCenter)
        self.status = QLabel()
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addSpacing(12)
        lay.addWidget(self.status)
        self.up_next = UpNext(self)
        self.up_next.hide()
        lay.addWidget(self.up_next, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)

        self._cursor_timer = QTimer(self)
        self._cursor_timer.setSingleShot(True)
        self._cursor_timer.setInterval(CURSOR_HIDE_MS)
        self._cursor_timer.timeout.connect(
            lambda: self.setCursor(Qt.CursorShape.BlankCursor)
        )

    def wid(self) -> int:
        return int(self.winId())

    def _send(self, *args: str) -> None:
        if self.send is not None:
            self.send(*args)

    def _show_cursor(self) -> None:
        self.unsetCursor()
        self._cursor_timer.start()

    def stop_input(self) -> None:
        self._cursor_timer.stop()
        self.unsetCursor()

    # -- mouse ----------------------------------------------------------------------------

    def _move_to(self, pos: QPointF) -> None:
        ratio = self.devicePixelRatioF()  # mpv counts physical pixels
        self._send("mouse", str(int(pos.x() * ratio)), str(int(pos.y() * ratio)))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._move_to(event.position())
        self._show_cursor()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.setFocus()
        self._move_to(event.position())
        self._show_cursor()
        if name := MOUSE_BUTTONS.get(event.button()):
            self._send("keydown", name)
        elif event.button() == Qt.MouseButton.BackButton:
            event.ignore()  # the main window stops playback

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if name := MOUSE_BUTTONS.get(event.button()):
            self._send("keyup", name)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._move_to(event.position())
        if event.button() == Qt.MouseButton.LeftButton:
            self._send("keypress", "MBTN_LEFT_DBL")  # mpv: toggle fullscreen
            self._send("keydown", "MBTN_LEFT")

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        self._show_cursor()
        delta = event.angleDelta()
        if delta.y():
            self._send("keypress", "WHEEL_UP" if delta.y() > 0 else "WHEEL_DOWN")
        elif delta.x():
            self._send("keypress", "WHEEL_RIGHT" if delta.x() < 0 else "WHEEL_LEFT")

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._send("keypress", "MOUSE_LEAVE")  # lets mpv hide its controller
        super().leaveEvent(event)

    # -- keyboard -------------------------------------------------------------------------

    def event(self, e: QEvent) -> bool:
        # Tab / Shift+Tab would move the Qt focus: give them to mpv instead.
        if e.type() == QEvent.Type.KeyPress and isinstance(e, QKeyEvent):
            if e.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                self.keyPressEvent(e)
                return True
        return super().event(e)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if self.key_hook is not None and self.key_hook(event):
            return
        name = mpv_key_name(event.key(), event.text(), event.modifiers())
        if name is None:
            super().keyPressEvent(event)
            return
        self._send("keypress", name)


class PlayerPage(QWidget):
    stop_requested = Signal()  # « Retour »: stop playback, or leave the up-next screen
    play_next = Signal(object)  # episode
    skip_to_next = Signal(object)  # episode, chosen during the credits (video still playing)
    skip_requested = Signal(object)  # Zone: « Passer le générique / le récap »
    next_cancelled = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.bar = QFrame()
        self.bar.setObjectName("PlayerBar")
        top = QHBoxLayout(self.bar)
        top.setContentsMargins(12, 0, 0, 0)
        self.bar.setMinimumHeight(40)
        self.back_button = QPushButton("←  Retour")
        self.back_button.setObjectName("Link")
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.back_button.setToolTip("Arrêter la lecture (q dans la vidéo)")
        self.back_button.clicked.connect(self.stop_requested)
        self.title = QLabel()
        self.title.setObjectName("SectionTitle")
        hint = QLabel("f : plein écran · espace : pause · ← → : reculer / avancer · q : quitter")
        hint.setObjectName("Muted")
        top.addWidget(self.back_button)
        top.addSpacing(12)
        top.addWidget(self.title, 1)
        top.addWidget(hint)
        top.addSpacing(12)
        top.addWidget(WindowControls(), 0, Qt.AlignmentFlag.AlignTop)
        for w in (self.bar, self.title, hint):
            make_caption(w)
        lay.addWidget(self.bar)

        self.surface = VideoSurface()
        lay.addWidget(self.surface, 1)

        self._next_item: dict[str, Any] | None = None
        up_next = self.surface.up_next
        up_next.play_now.connect(self._on_play_now)
        up_next.cancelled.connect(self._on_cancel_next)
        self._escape = QShortcut(Qt.Key.Key_Escape, self, self._on_cancel_next)
        self._escape.setEnabled(False)  # Esc belongs to mpv during playback

        self._window_timer = QTimer(self)
        self._window_timer.setInterval(WINDOW_POLL_MS)
        self._window_timer.timeout.connect(self._check_video_window)

        # While the video plays mpv's window covers the page: the « skip » button and the
        # credits card are small windows of their own, kept over the bottom right corner
        # of the video.
        self._credits_item: dict[str, Any] | None = None
        self.credits_card: UpNext | None = None
        self._skip_zone: Zone | None = None
        self.skip_button: QPushButton | None = None
        self._overlay_timer = QTimer(self)
        self._overlay_timer.setInterval(WINDOW_POLL_MS)
        self._overlay_timer.timeout.connect(self._place_overlays)
        self.surface.key_hook = self._overlay_key

    def video_wid(self) -> int:
        return self.surface.wid()

    def start(self, title: str) -> None:
        self.title.setText(title)
        self.surface.status.setText(title)
        self.surface.status.show()
        self.surface.spinner.start()
        self._hide_next()
        self.hide_credits_offer()
        self.hide_skip()
        self.surface.setFocus()
        self._window_timer.start()

    def show_loading(self) -> None:
        """Between two episodes: spinner while the next one is looked up."""
        self.surface.status.hide()
        self.surface.spinner.start()

    def offer_next(self, item: dict[str, Any], seconds: int = NEXT_COUNTDOWN) -> None:
        self._window_timer.stop()
        self.surface.spinner.stop()
        self.surface.status.hide()
        self.surface.stop_input()
        self._next_item = item
        self._escape.setEnabled(True)
        self.surface.up_next.offer(item, seconds)

    @property
    def offering_next(self) -> bool:
        return self._next_item is not None

    # -- floating windows over the video -------------------------------------------------

    def _floating(self, widget: QWidget) -> None:
        widget.setParent(self.window())
        widget.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def _overlays(self) -> list[tuple[QWidget | None, bool]]:
        """Each floating window and whether it should be shown."""
        return [
            (self.credits_card, self._credits_item is not None),
            (self.skip_button, self._skip_zone is not None),
        ]

    def _place_overlays(self) -> None:
        shown = self.surface.isVisible() and not self.window().isMinimized()
        corner = self.surface.mapToGlobal(self.surface.rect().bottomRight())
        right, bottom = OVERLAY_MARGIN
        wanted_any = False
        for widget, wanted in self._overlays():
            if widget is None:
                continue
            wanted_any = wanted_any or wanted
            if not (wanted and shown):
                widget.hide()
                continue
            widget.move(
                corner.x() - widget.width() - right, corner.y() - widget.height() - bottom
            )
            if not widget.isVisible():
                widget.show()
        if wanted_any and not self._overlay_timer.isActive():
            self._overlay_timer.start()
        elif not wanted_any:
            self._overlay_timer.stop()

    def _overlay_key(self, event: QKeyEvent) -> bool:
        if self._credits_item is not None:
            if event.key() == Qt.Key.Key_Escape:
                self.hide_credits_offer()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._on_credits_play()
                return True
        elif self._skip_zone is not None:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._on_skip()
                return True
        return False

    # -- skip the intro / recap ------------------------------------------------------------

    def show_skip(self, zone: Zone) -> None:
        """The intro or recap is playing: offer to jump to its end."""
        if self.skip_button is None:
            button = QPushButton()
            button.setObjectName("Primary")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumHeight(44)
            button.clicked.connect(self._on_skip)
            self._floating(button)
            self.skip_button = button
        label = "Passer le récap" if zone.kind is ZoneKind.RECAP else "Passer le générique"
        self.skip_button.setText(f"{label}  »")
        self.skip_button.adjustSize()
        self._skip_zone = zone
        self._place_overlays()

    @property
    def offering_skip(self) -> bool:
        return self._skip_zone is not None

    def hide_skip(self) -> None:
        self._skip_zone = None
        self._place_overlays()

    def _on_skip(self) -> None:
        zone = self._skip_zone
        self.hide_skip()
        if zone is not None:
            self.skip_requested.emit(zone)

    # -- next episode during the credits --------------------------------------------------

    def _make_credits_card(self) -> UpNext:
        card = UpNext()
        self._floating(card)
        # Transparent window (rounded corners): UpNext paints its dark card itself, the
        # style sheet background is not drawn on a translucent top-level window.
        card.floating = True
        card.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        card.play_now.connect(self._on_credits_play)
        card.cancelled.connect(self.hide_credits_offer)
        return card

    def offer_during_credits(self, item: dict[str, Any], seconds: int = NEXT_COUNTDOWN) -> None:
        """Credits are playing: offer `item` over the video, with a countdown."""
        if self.credits_card is None:
            self.credits_card = self._make_credits_card()
        self._credits_item = item
        self.credits_card.offer(item, seconds)
        self.credits_card.adjustSize()
        self._place_overlays()

    @property
    def offering_during_credits(self) -> bool:
        return self._credits_item is not None

    def hide_credits_offer(self) -> None:
        self._credits_item = None
        if self.credits_card is not None:
            self.credits_card.stop()
        self._place_overlays()

    def _on_credits_play(self) -> None:
        item = self._credits_item
        self.hide_credits_offer()
        if item is not None:
            self.skip_to_next.emit(item)

    def _hide_next(self) -> None:
        self._next_item = None
        self._escape.setEnabled(False)
        self.surface.up_next.stop()

    def _on_play_now(self) -> None:
        item = self._next_item
        self._hide_next()
        if item is not None:
            self.play_next.emit(item)

    def _on_cancel_next(self) -> None:
        if self._next_item is not None:
            self._hide_next()
            self.next_cancelled.emit()

    def stop(self) -> None:
        self._hide_next()
        self.hide_credits_offer()
        self.hide_skip()
        self._window_timer.stop()
        self.surface.spinner.stop()
        self.surface.stop_input()
        self.set_immersive(False)

    def set_immersive(self, on: bool) -> None:
        """Fullscreen: video only, no bar."""
        self.bar.setVisible(not on)

    def _check_video_window(self) -> None:
        """mpv's window covers the loading screen: stop animating it once it exists."""
        if has_child_window(self.video_wid()):
            self._window_timer.stop()
            self.surface.spinner.stop()
            self.surface.status.hide()
