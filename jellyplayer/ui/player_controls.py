"""The app's own player controls, drawn over the video (they replace mpv's OSC).

mpv's native window covers every Qt widget of the player page, so the controls live in
small frameless, translucent windows of their own (`Overlay`), kept over the video by
the player page: the bottom bar (`ControlsOverlay`) and, in fullscreen, a top band with
« Retour » and the title (`TopOverlay`). They never take the keyboard focus: keys keep
going to the video surface, which forwards them to mpv.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QElapsedTimer, QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QEnterEvent,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QTransform,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from jellyplayer.ui import theme
from jellyplayer.ui.labels import fmt_time

# Switching audio track makes mpv fetch the new track from the server (a new HTTP
# request, about 1 s here): « Changement de langue… » shows meanwhile, until playback
# has moved on again.
SWITCH_DONE_SECS = 0.4
SWITCH_TIMEOUT_MS = 6000

ICON_FONT = ("Segoe Fluent Icons", "Segoe MDL2 Assets")
ICONS = {
    "play": "\ue768",
    "pause": "\ue769",
    "mute": "\ue74f",
    "vol1": "\ue993",
    "vol2": "\ue994",
    "vol3": "\ue995",
    "full": "\ue740",
    "unfull": "\ue73f",
    "next": "\ue893",
    "tracks": "\ue8bd",
    "back": "\ue72b",
    "options": "\ue712",
    "circle": "\ue72c",  # clockwise arrow, for « 10 s »
}
SPEEDS = [("0,75×", 0.75), ("Normale", 1.0), ("1,25×", 1.25), ("1,5×", 1.5), ("1,75×", 1.75),
          ("2×", 2.0)]
SLEEP_AT_END = -1  # stop after the current film or episode
SLEEPS = [("Désactivé", 0), ("À la fin du film ou de l'épisode", SLEEP_AT_END), ("15 min", 15),
          ("30 min", 30), ("45 min", 45), ("1 h", 60), ("1 h 30", 90)]
DRAG_SEEK_MS = 120  # live seeking while dragging the bar, at most this often


def icon_font(pixels: int) -> QFont:
    font = QFont()
    font.setFamilies(list(ICON_FONT))
    font.setPixelSize(pixels)
    return font


def volume_icon(volume: float, muted: bool) -> str:
    if muted or volume <= 0:
        return ICONS["mute"]
    if volume < 34:
        return ICONS["vol1"]
    if volume < 67:
        return ICONS["vol2"]
    return ICONS["vol3"]


class IconButton(QToolButton):
    def __init__(self, icon: str, tip: str, parent: QWidget | None = None, size: int = 22) -> None:
        super().__init__(parent)
        self.setObjectName("PlayerIcon")
        self.setFont(icon_font(size))
        self.setText(ICONS.get(icon, icon))
        self.setToolTip(tip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(44, 44)

    def set_icon(self, icon: str) -> None:
        self.setText(ICONS.get(icon, icon))


class Skip10Button(IconButton):
    """Circular arrow with « 10 » inside: back (mirrored) or forward 10 seconds."""

    def __init__(self, forward: bool, parent: QWidget | None = None) -> None:
        super().__init__("circle", "Avancer de 10 s" if forward else "Reculer de 10 s", parent)
        self.forward = forward
        self.setText("")

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        super().paintEvent(event)  # hover background
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor(theme.DARK.text))
        r = QRectF(self.rect())
        if not self.forward:  # mirror the clockwise arrow
            p.setTransform(QTransform(-1, 0, 0, 1, r.width(), 0))
        p.setFont(icon_font(26))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, ICONS["circle"])
        p.resetTransform()
        small = QFont(self.font())
        small.setFamilies(["Segoe UI"])
        small.setPixelSize(10)
        small.setBold(True)
        p.setFont(small)
        p.drawText(r.adjusted(0, 1, 0, 0), Qt.AlignmentFlag.AlignCenter, "10")
        p.end()


class SeekBar(QWidget):
    """Progress bar: played part, buffered part, handle; click or drag to seek.

    `hovered(x, seconds)` while the mouse is over it (x in this widget), `hover_left()`
    after; `seek_requested(seconds, final)` while dragging (final False) and on release.
    """

    hovered = Signal(int, float)
    hover_left = Signal()
    seek_requested = Signal(float, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(24)
        self.duration = 0.0
        self.position = 0.0
        self.buffered = 0.0  # seconds ahead of the position already downloaded
        self._hover = False
        self._dragging = False
        self._drag_value = 0.0
        self._drag_clock = QElapsedTimer()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(400, 24)

    # -- values ---------------------------------------------------------------------------

    def set_duration(self, seconds: float | None) -> None:
        self.duration = max(0.0, float(seconds or 0.0))
        self.update()

    def set_position(self, seconds: float | None) -> None:
        if seconds is not None and not self._dragging:
            self.position = max(0.0, float(seconds))
            self.update()

    def set_buffered(self, seconds_ahead: float | None) -> None:
        self.buffered = max(0.0, float(seconds_ahead or 0.0))
        self.update()

    @property
    def shown_position(self) -> float:
        return self._drag_value if self._dragging else self.position

    def _track(self) -> QRectF:
        margin = 8.0
        return QRectF(margin, self.height() / 2 - 2, max(1.0, self.width() - 2 * margin), 4)

    def seconds_at(self, x: float) -> float:
        track = self._track()
        if self.duration <= 0:
            return 0.0
        ratio = min(1.0, max(0.0, (x - track.left()) / track.width()))
        return ratio * self.duration

    def _x_of(self, seconds: float) -> float:
        track = self._track()
        ratio = seconds / self.duration if self.duration > 0 else 0.0
        return track.left() + min(1.0, max(0.0, ratio)) * track.width()

    # -- painting -------------------------------------------------------------------------

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = self._track()
        if self._hover or self._dragging:
            track.adjust(0, -1, 0, 1)
        radius = track.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 60))
        p.drawRoundedRect(track, radius, radius)
        pos = self.shown_position
        x_pos = self._x_of(pos)
        x_buf = self._x_of(min(self.duration, self.position + self.buffered))
        if x_buf > x_pos:
            p.setBrush(QColor(255, 255, 255, 110))
            p.drawRoundedRect(QRectF(track.left(), track.top(), x_buf - track.left(),
                                     track.height()), radius, radius)
        p.setBrush(QColor(theme.DARK.text))
        p.drawRoundedRect(QRectF(track.left(), track.top(), x_pos - track.left(),
                                 track.height()), radius, radius)
        if self._hover or self._dragging:
            p.setBrush(QColor("white"))
            p.drawEllipse(QPointF(x_pos, track.center().y()), 7, 7)
        p.end()

    # -- mouse ----------------------------------------------------------------------------

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._hover = False
        self.update()
        self.hover_left.emit()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        x = event.position().x()
        seconds = self.seconds_at(x)
        self.hovered.emit(int(x), seconds)
        if self._dragging:
            self._drag_value = seconds
            self.update()
            if self._drag_clock.elapsed() >= DRAG_SEEK_MS:
                self._drag_clock.restart()
                self.seek_requested.emit(seconds, False)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self.duration <= 0:
            return
        self._dragging = True
        self._drag_value = self.seconds_at(event.position().x())
        self._drag_clock.start()
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self._dragging:
            return
        self._dragging = False
        self.position = self.seconds_at(event.position().x())
        self.update()
        self.seek_requested.emit(self.position, True)


class Overlay(QWidget):
    """Frameless, translucent window over the video that never takes the focus.

    Paints a vertical gradient (a translucent top-level window does not draw its style
    sheet background); `entered` / `left` tell the page to keep the controls visible
    while the mouse is over them.
    """

    entered = Signal()
    left = Signal()
    activity = Signal()  # mouse moved over it

    def __init__(self, parent: QWidget | None, *, fade_down: bool) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.fade_down = fade_down  # True: dark at the bottom (bottom bar)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        grad = QLinearGradient(0, 0, 0, self.height())
        clear, dark = QColor(0, 0, 0, 0), QColor(0, 0, 0, 215)
        grad.setColorAt(0.0, clear if self.fade_down else dark)
        grad.setColorAt(1.0, dark if self.fade_down else clear)
        p.fillRect(self.rect(), grad)
        p.end()

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802
        self.entered.emit()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self.left.emit()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.activity.emit()
        super().mouseMoveEvent(event)


class ControlsOverlay(Overlay):
    """Bottom bar: seek bar, play/pause, ±10 s, volume, time, title, next episode,
    audio & subtitles, fullscreen."""

    toggle_pause = Signal()
    seek_relative = Signal(float)
    seek_to = Signal(float, bool)  # seconds, exact
    volume_changed = Signal(float)
    toggle_mute = Signal()
    toggle_fullscreen = Signal()
    next_requested = Signal()
    audio_selected = Signal(int)
    subtitle_selected = Signal(object)  # int | None
    speed_selected = Signal(float)
    sleep_selected = Signal(int)  # minutes, 0 = off, SLEEP_AT_END

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, fade_down=True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 44, 20, 12)  # room above for the time bubble
        lay.setSpacing(2)

        self.seek_bar = SeekBar(self)
        self.remaining = QLabel()
        self.remaining.setObjectName("PlayerTime")
        seek_row = QHBoxLayout()
        seek_row.setSpacing(10)
        seek_row.addWidget(self.seek_bar, 1)
        seek_row.addWidget(self.remaining)
        lay.addLayout(seek_row)

        row = QHBoxLayout()
        row.setSpacing(4)
        self.play_button = IconButton("pause", "Pause (espace)", size=24)
        self.back10 = Skip10Button(False)
        self.fwd10 = Skip10Button(True)
        self.mute_button = IconButton("vol3", "Couper le son (m)")
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setObjectName("PlayerVolume")
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(96)
        self.volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume.setCursor(Qt.CursorShape.PointingHandCursor)
        self.time = QLabel("0:00 / 0:00")
        self.time.setObjectName("PlayerTime")
        self.switching = QLabel("Changement de langue…")
        self.switching.setObjectName("PlayerTime")
        self.switching.hide()
        self.next_button = IconButton("next", "Épisode suivant")
        self.next_button.hide()
        self.tracks_button = IconButton("tracks", "Audio et sous-titres")
        self.options_button = IconButton("options", "Vitesse et minuteur")
        self.full_button = IconButton("full", "Plein écran (f)")
        for w in (self.play_button, self.back10, self.fwd10, self.mute_button, self.volume):
            row.addWidget(w)
        row.addSpacing(10)
        row.addWidget(self.time)
        row.addSpacing(16)
        row.addWidget(self.switching)
        row.addStretch(1)
        for w in (self.next_button, self.tracks_button, self.options_button, self.full_button):
            row.addWidget(w)
        lay.addLayout(row)

        self.bubble = QLabel(self)
        self.bubble.setObjectName("PlayerBubble")
        self.bubble.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bubble.hide()

        self.tracks_menu = QMenu(self)
        self.tracks_menu.setObjectName("PlayerMenu")
        self.options_menu = QMenu(self)
        self.options_menu.setObjectName("PlayerMenu")
        self.speed = 1.0
        self.sleep = 0  # chosen timer, kept from one episode to the next
        self.sleep_selected.connect(self.set_sleep)

        self.play_button.clicked.connect(self.toggle_pause)
        self.back10.clicked.connect(lambda: self.seek_relative.emit(-10.0))
        self.fwd10.clicked.connect(lambda: self.seek_relative.emit(10.0))
        self.mute_button.clicked.connect(self.toggle_mute)
        self.volume.valueChanged.connect(self._on_volume_slider)
        self.full_button.clicked.connect(self.toggle_fullscreen)
        self.next_button.clicked.connect(self.next_requested)
        self.tracks_button.clicked.connect(self._open_tracks)
        self.options_button.clicked.connect(self._open_options)
        self.seek_bar.seek_requested.connect(lambda s, final: self.seek_to.emit(s, final))
        self.seek_bar.hovered.connect(self._show_bubble)
        self.seek_bar.hover_left.connect(self.bubble.hide)
        self.audio_selected.connect(self._begin_switch)
        self._switch_timer = QTimer(self)
        self._switch_timer.setSingleShot(True)
        self._switch_timer.setInterval(SWITCH_TIMEOUT_MS)
        self._switch_timer.timeout.connect(self._end_switch)
        self._switch_from: float | None = None

        self.paused = False
        self._muted = False
        self._volume = 100.0
        self._syncing_volume = False
        self._menu: Any = None  # TrackMenu

    # -- state from mpv -------------------------------------------------------------------

    def set_property(self, name: str, value: Any) -> None:
        bar = self.seek_bar
        if name == "time-pos":
            bar.set_position(value)
            self._render_time()
            start = self._switch_from
            if start is not None and value is not None and value >= start + SWITCH_DONE_SECS:
                self._end_switch()
        elif name == "duration":
            bar.set_duration(value)
            self._render_time()
        elif name == "pause":
            self.paused = bool(value)
            if self.paused:
                self._end_switch()
            self.play_button.set_icon("play" if self.paused else "pause")
            self.play_button.setToolTip("Lecture (espace)" if self.paused else "Pause (espace)")
        elif name == "volume" and value is not None:
            self._volume = float(value)
            self._syncing_volume = True
            self.volume.setValue(int(round(min(100.0, self._volume))))
            self._syncing_volume = False
            self._render_volume()
        elif name == "mute":
            self._muted = bool(value)
            self._render_volume()
        elif name == "speed" and value:
            self.speed = float(value)
        elif name == "demuxer-cache-time":
            if value is not None:
                bar.set_buffered(float(value) - bar.position)

    def set_fullscreen(self, on: bool) -> None:
        self.full_button.set_icon("unfull" if on else "full")
        self.full_button.setToolTip("Quitter le plein écran (f)" if on else "Plein écran (f)")

    def set_next(self, episode: dict[str, Any] | None) -> None:
        self.next_button.setVisible(episode is not None)
        if episode is not None:
            from jellyplayer.ui.labels import episode_code

            code = episode_code(episode)
            name = episode.get("Name") or ""
            self.next_button.setToolTip(
                f"Épisode suivant : {code} · {name}" if code else f"Épisode suivant : {name}"
            )

    def clear_tracks(self) -> None:
        self._menu = None
        self.tracks_button.setEnabled(False)

    def set_tracks(self, menu: Any) -> None:
        """TrackMenu from the playback controller."""
        self._menu = menu
        self.tracks_button.setEnabled(bool(menu.audio) or len(menu.subtitles) > 1)

    def _begin_switch(self, _index: int) -> None:
        if self.paused:  # nothing to wait for: the switch is done when playback resumes
            return
        self._switch_from = self.seek_bar.position
        self.switching.show()
        self._switch_timer.start()

    def _end_switch(self) -> None:
        self._switch_from = None
        self._switch_timer.stop()
        self.switching.hide()

    def _render_time(self) -> None:
        bar = self.seek_bar
        pos, dur = bar.shown_position, bar.duration
        self.time.setText(f"{fmt_time(pos)} / {fmt_time(dur)}" if dur else fmt_time(pos))
        self.remaining.setText(f"-{fmt_time(max(0.0, dur - pos))}" if dur else "")

    def _render_volume(self) -> None:
        self.mute_button.set_icon(volume_icon(self._volume, self._muted))
        self.mute_button.setToolTip("Rétablir le son (m)" if self._muted else "Couper le son (m)")

    def _on_volume_slider(self, value: int) -> None:
        if not self._syncing_volume:
            self.volume_changed.emit(float(value))

    def _show_bubble(self, x: int, seconds: float) -> None:
        if self.seek_bar.duration <= 0:
            return
        self.bubble.setText(fmt_time(seconds))
        self.bubble.adjustSize()
        origin = self.seek_bar.mapTo(self, self.seek_bar.rect().topLeft())
        left = origin.x() + x - self.bubble.width() // 2
        left = max(4, min(self.width() - self.bubble.width() - 4, left))
        self.bubble.move(left, origin.y() - self.bubble.height() - 6)
        self.bubble.show()
        self.bubble.raise_()

    # -- audio & subtitles menu -----------------------------------------------------------

    def build_tracks_menu(self) -> QMenu:
        menu = self.tracks_menu
        menu.clear()
        tm = self._menu
        if tm is None:
            return menu
        sections: list[tuple[str, list[Any], Any, Any]] = []
        if tm.audio:
            sections.append(("Audio", tm.audio, tm.audio_index, self.audio_selected))
        if len(tm.subtitles) > 1:  # more than « Aucun »
            sections.append(
                ("Sous-titres", tm.subtitles, tm.subtitle_index, self.subtitle_selected)
            )
        for n, (title, options, current, signal) in enumerate(sections):
            if n:
                menu.addSeparator()
            header = QAction(title, menu)  # Fusion draws no text for QMenu sections
            header.setEnabled(False)
            bold = QFont(menu.font())
            bold.setBold(True)
            header.setFont(bold)
            menu.addAction(header)
            group = QActionGroup(menu)
            group.setExclusive(True)
            is_subs = title == "Sous-titres"
            secondary = getattr(tm, "secondary", frozenset()) if is_subs else frozenset()
            others: QMenu | None = None
            for label, index in options:
                target = menu
                if index in secondary:
                    if others is None:
                        others = menu.addMenu("Autres langues…")
                    target = others
                action = QAction(label, target)
                action.setCheckable(True)
                action.setChecked(index == current)
                action.triggered.connect(lambda _c=False, i=index, s=signal: s.emit(i))
                group.addAction(action)
                target.addAction(action)
            if others is not None and current in secondary:
                name = next(label for label, index in options if index == current)
                others.setTitle(f"Autres langues… ({name})")
        return menu

    def _open_tracks(self) -> None:
        menu = self.build_tracks_menu()
        if menu.isEmpty():
            return
        self._popup(menu, self.tracks_button)

    @staticmethod
    def _popup(menu: QMenu, button: QWidget) -> None:
        size = menu.sizeHint()
        corner = button.mapToGlobal(button.rect().topRight())
        menu.popup(corner - QPointF(size.width(), size.height() + 8).toPoint())

    # -- speed & sleep timer --------------------------------------------------------------

    def set_sleep(self, minutes: int) -> None:
        self.sleep = minutes

    def build_options_menu(self) -> QMenu:
        menu = self.options_menu
        menu.clear()
        sections: list[tuple[str, list[Any], float, Any]] = [
            ("Vitesse de lecture", SPEEDS, self.speed, self.speed_selected),
            ("Arrêter la lecture", SLEEPS, self.sleep, self.sleep_selected),
        ]
        for title, options, current, signal in sections:
            name = next((label for label, value in options if value == current), "")
            sub = menu.addMenu(f"{title} : {name}" if name else title)
            sub.setObjectName("PlayerMenu")
            for label, value in options:
                action = sub.addAction(label)
                action.setCheckable(True)
                action.setChecked(value == current)
                action.triggered.connect(lambda _c=False, v=value, s=signal: s.emit(v))
        return menu

    def _open_options(self) -> None:
        self._popup(self.build_options_menu(), self.options_button)

    @property
    def menu_open(self) -> bool:
        return self.tracks_menu.isVisible() or self.options_menu.isVisible()


class TopOverlay(Overlay):
    """Fullscreen only: « ← Retour » and the title, at the top of the video."""

    back_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, fade_down=False)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 24, 36)
        self.back_button = IconButton("back", "Retour (arrête la lecture)")
        self.back_button.clicked.connect(self.back_requested)
        self.title = QLabel()
        self.title.setObjectName("PlayerTitle")
        lay.addWidget(self.back_button)
        lay.addSpacing(8)
        lay.addWidget(self.title, 1)

    def set_title(self, title: str) -> None:
        self.title.setText(QFontMetrics(self.title.font()).elidedText(
            title, Qt.TextElideMode.ElideRight, 1200))

