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
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QShortcut,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from jellyplayer.paths import use_render_api
from jellyplayer.segments import Zone, ZoneKind
from jellyplayer.ui import theme
from jellyplayer.ui.labels import episode_code
from jellyplayer.ui.player_controls import ControlsOverlay, TopOverlay
from jellyplayer.ui.titlebar import WindowControls, make_caption

CURSOR_HIDE_MS = 3000  # also when the controls hide
CONTROLS_HIDE_MS = 3000
NEXT_COUNTDOWN = 10  # seconds before the next episode starts
WINDOW_POLL_MS = 150
OVERLAY_MARGIN = (40, 40)  # right, bottom of the skip button / credits card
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
        pen = QPen(QColor(theme.DARK.text), width)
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
        p.setPen(QPen(QColor(theme.DARK.border), 1.0))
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
        # mpv draws either into this native window (`wid`), or through its render API into
        # an OpenGL canvas behind the loading screen (macOS: see ui/mpv_gl.py).
        self.canvas: Any = None
        if use_render_api():
            from jellyplayer.ui.mpv_gl import MpvGlCanvas

            self.canvas = MpvGlCanvas(self)
            self.canvas.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.canvas.lower()
        else:
            self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
            self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        # Input for mpv: set by the shell to PlaybackController.send_command.
        self.send: Callable[..., None] | None = None
        # Gets key presses first (True = handled, not sent to mpv).
        self.key_hook: Callable[[QKeyEvent], bool] | None = None
        # The app's own controls: told about mouse / key activity; a click toggles pause
        # at once, a double-click toggles it back and switches fullscreen.
        self.on_activity: Callable[[], None] | None = None
        self.on_click: Callable[[], None] | None = None
        self._double_click = False  # until the release of a double-click's second click
        self._last_press: tuple[float, QPointF] | None = None  # first click: time, place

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

    def target(self) -> Any:
        """What mpv draws into: the OpenGL canvas, or this native window's id."""
        return self.canvas if self.canvas is not None else self.wid()

    def video_shown(self) -> bool:
        """True once mpv draws the video (it then covers the loading screen)."""
        if self.canvas is not None:
            return bool(self.canvas.active and self.canvas.frames > 1)
        return has_child_window(self.wid())

    def resizeEvent(self, event: Any) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.canvas is not None:
            self.canvas.setGeometry(self.rect())

    def _send(self, *args: str) -> None:
        if self.send is not None:
            self.send(*args)

    def _show_cursor(self) -> None:
        self.unsetCursor()
        self._cursor_timer.start()
        if self.on_activity is not None:
            self.on_activity()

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
        if event.button() == Qt.MouseButton.LeftButton:
            if self._is_second_click(event.position()):
                self._double(event)
                return
            self._last_press = (time.monotonic(), event.position())
        if name := self._mpv_button(event):
            self._send("keydown", name)
        elif event.button() == Qt.MouseButton.BackButton:
            event.ignore()  # the main window stops playback

    @staticmethod
    def _mpv_button(event: QMouseEvent) -> str | None:
        """mpv's name for a button to forward. Not the left one: clicks are the app's
        (pause, double-click = fullscreen), and mpv would detect double-clicks itself
        (300 ms): its fullscreen toggle and ours then cancelled out on a quick one."""
        if event.button() == Qt.MouseButton.LeftButton:
            return None
        return MOUSE_BUTTONS.get(event.button())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if name := self._mpv_button(event):
            self._send("keyup", name)
        if event.button() == Qt.MouseButton.LeftButton and self.on_click is not None:
            if self._double_click:  # release of a double-click's second click
                self._double_click = False
            else:
                self.on_click()  # at once: waiting for a possible double-click felt slow

    def _is_second_click(self, pos: QPointF) -> bool:
        """Our own double-click detection: the first click pauses at once, which shows
        the controls' windows over the video, and Qt then misses the double-click (the
        second press comes as a plain press)."""
        if self._last_press is None:
            return False
        when, where = self._last_press
        hints = QGuiApplication.styleHints()
        near = (pos - where).manhattanLength() <= max(4, hints.mouseDoubleClickDistance())
        return near and time.monotonic() - when <= hints.mouseDoubleClickInterval() / 1000

    def _double(self, event: QMouseEvent) -> None:
        self._move_to(event.position())
        self._last_press = None  # a third click starts over
        if self.on_click is not None:
            self._double_click = True
            self.on_click()  # undo the first click's pause toggle (as YouTube does)
        self._send("cycle", "fullscreen")  # as the button: mpv's property, Qt follows

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        # Qt saw the double-click (then no mousePressEvent for the second press).
        if event.button() == Qt.MouseButton.LeftButton:
            if not self._double_click:
                self._double(event)
        else:
            self.mousePressEvent(event)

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
        if self.on_activity is not None:
            self.on_activity()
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
    next_requested = Signal(object)  # episode: « Épisode suivant » in the controls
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
        top.addWidget(self.back_button)
        top.addSpacing(12)
        top.addWidget(self.title, 1)
        top.addSpacing(12)
        top.addWidget(WindowControls(), 0, Qt.AlignmentFlag.AlignTop)
        for w in (self.bar, self.title):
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

        # The app's own controls (they replace mpv's): shown when the mouse moves, hidden
        # after CONTROLS_HIDE_MS of stillness while playing; always shown while paused.
        self.controls = ControlsOverlay()
        self.top_overlay = TopOverlay()
        self.top_overlay.back_requested.connect(self.stop_requested)
        self._controls_ready = False  # the video is playing (duration known)
        self._controls_shown = False
        self._hovering = 0  # overlays under the mouse
        self._immersive = False
        self._next_episode: dict[str, Any] | None = None
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(CONTROLS_HIDE_MS)
        self._hide_timer.timeout.connect(self._auto_hide)
        for overlay in (self.controls, self.top_overlay):
            overlay.entered.connect(self._on_overlay_entered)
            overlay.left.connect(self._on_overlay_left)
            overlay.activity.connect(self.wake)
        self.controls.next_requested.connect(self._on_next_clicked)
        self.surface.on_activity = self.wake

    def video_wid(self) -> Any:
        """Native window id, or the render API canvas (macOS), for mpv."""
        return self.surface.target()

    def start(self, title: str) -> None:
        self.title.setText(title)
        self.surface.status.setText(title)
        self.surface.status.show()
        self.surface.spinner.start()
        self._hide_next()
        self.hide_credits_offer()
        self.hide_skip()
        self._attach(self.controls)
        self._attach(self.top_overlay)
        self.top_overlay.set_title(title)  # the bar above the video shows it otherwise
        self.controls.set_next(None)
        self.controls.speed = 1.0  # a new mpv starts at normal speed
        self.controls.clear_tracks()  # the new file's tracks come with `set_tracks`
        self._next_episode = None
        self._controls_ready = False
        self._controls_shown = False
        self._hovering = 0
        self.surface.setFocus()
        self._window_timer.start()

    def show_loading(self) -> None:
        """Between two episodes: spinner while the next one is looked up."""
        self.hide_controls()
        self.surface.status.hide()
        self.surface.spinner.start()

    def offer_next(self, item: dict[str, Any], seconds: int = NEXT_COUNTDOWN) -> None:
        self.hide_controls()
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

    # -- the app's player controls ------------------------------------------------------

    def dispose(self) -> None:
        """The page is about to go: its bars are windows of their own and would stay."""
        self._overlay_timer.stop()
        for overlay, _wanted, _where in self._overlays():
            if overlay is not None:
                overlay.hide()
                overlay.deleteLater()

    def _attach(self, overlay: QWidget) -> None:
        """Own the overlay by the main window (it stays above it, not in the taskbar)."""
        window = self.window()
        if overlay.parentWidget() is not window:
            overlay.setParent(window, overlay.windowFlags())

    def set_property(self, name: str, value: Any) -> None:
        """Live mpv property from the playback controller."""
        self.controls.set_property(name, value)
        if name == "duration" and value and not self._controls_ready:
            self._controls_ready = True
            self.surface.on_click = self._on_video_click
            self.wake()
        elif name == "pause" and self._controls_ready:
            self.wake()  # paused: stay; playing again: hide after a while

    def set_tracks(self, menu: Any) -> None:
        self.controls.set_tracks(menu)

    def set_next_episode(self, episode: dict[str, Any] | None) -> None:
        self._next_episode = episode
        self.controls.set_next(episode)

    def _on_next_clicked(self) -> None:
        if self._next_episode is not None:
            self.next_requested.emit(self._next_episode)

    def _on_video_click(self) -> None:
        self.controls.toggle_pause.emit()

    @property
    def controls_visible(self) -> bool:
        return self._controls_shown

    def wake(self) -> None:
        """Mouse moved or key pressed: show the controls, and plan to hide them."""
        if not self._controls_ready:
            return
        self._controls_shown = True
        self.surface.unsetCursor()
        self._place_overlays()
        if self.controls.paused or self._hovering or self.controls.menu_open:
            self._hide_timer.stop()
        else:
            self._hide_timer.start()

    def _auto_hide(self) -> None:
        if self.controls.paused or self._hovering or self.controls.menu_open:
            return
        self._controls_shown = False
        self.controls.bubble.hide()
        self._place_overlays()
        if self.surface.underMouse():
            self.surface.setCursor(Qt.CursorShape.BlankCursor)

    def _on_overlay_entered(self) -> None:
        self._hovering += 1
        self.wake()

    def _on_overlay_left(self) -> None:
        self._hovering = max(0, self._hovering - 1)
        self.wake()

    def hide_controls(self) -> None:
        self._hide_timer.stop()
        self._controls_ready = False
        self._controls_shown = False
        self._hovering = 0
        self.surface.on_click = None
        self.controls.tracks_menu.hide()
        self.controls.options_menu.hide()
        self._place_overlays()

    # -- floating windows over the video -------------------------------------------------

    def _floating(self, widget: QWidget) -> None:
        widget.setParent(self.window())
        widget.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def _overlays(self) -> list[tuple[QWidget | None, bool, str]]:
        """Each floating window, whether it should be shown, and where."""
        controls = self._controls_shown and self._controls_ready
        return [
            (self.controls, controls, "bottom"),
            (self.top_overlay, controls and self._immersive, "top"),
            (self.credits_card, self._credits_item is not None, "corner"),
            (self.skip_button, self._skip_zone is not None, "corner"),
        ]

    def _place_overlays(self) -> None:
        shown = self.surface.isVisible() and not self.window().isMinimized()
        area = self.surface.rect()
        top_left = self.surface.mapToGlobal(area.topLeft())
        corner = self.surface.mapToGlobal(area.bottomRight())
        right, bottom = OVERLAY_MARGIN
        if self._controls_shown and self._controls_ready:
            bottom += self.controls.sizeHint().height() - 24  # above the bar
        wanted_any = False
        for widget, wanted, where in self._overlays():
            if widget is None:
                continue
            wanted_any = wanted_any or (wanted and where == "corner")
            if not (wanted and shown):
                widget.hide()
                continue
            if where == "bottom":
                height = widget.sizeHint().height()
                widget.setGeometry(top_left.x(), corner.y() - height + 1, area.width(), height)
            elif where == "top":
                widget.setGeometry(
                    top_left.x(), top_left.y(), area.width(), widget.sizeHint().height()
                )
            else:
                widget.move(
                    corner.x() - widget.width() - right, corner.y() - widget.height() - bottom
                )
            if not widget.isVisible():
                widget.show()
        wanted_any = wanted_any or (self._controls_shown and self._controls_ready)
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
        self.hide_controls()
        self._window_timer.stop()
        self.surface.spinner.stop()
        self.surface.stop_input()
        self.set_immersive(False)

    def set_immersive(self, on: bool) -> None:
        """Fullscreen: video only, no bar (the top overlay shows « Retour » and the title)."""
        self.bar.setVisible(not on)
        self._immersive = on
        self.controls.set_fullscreen(on)
        self._place_overlays()

    def _check_video_window(self) -> None:
        """mpv's window covers the loading screen: stop animating it once it exists."""
        if self.surface.video_shown():
            self._window_timer.stop()
            self.surface.spinner.stop()
            self.surface.status.hide()
