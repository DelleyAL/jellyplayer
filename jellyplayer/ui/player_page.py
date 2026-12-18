"""Player page: mpv draws the video inside the main window (like a streaming app).

The video surface is a native child window whose id is handed to mpv (`wid`); mpv then
creates its own child window inside it and handles mouse, keyboard and its on-screen
controller there. Qt only provides the « Retour » bar and the fullscreen switch.
"""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

FOCUS_RETRY_MS = 200
FOCUS_ATTEMPTS = 50  # mpv's window may appear only after PlaybackInfo + opening the stream


def focus_child_window(hwnd: int) -> bool:
    """Give keyboard focus to the first child window of `hwnd` (mpv's). Windows only."""
    if sys.platform != "win32" or not hwnd:
        return False
    from ctypes import wintypes

    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.SetFocus.argtypes = [wintypes.HWND]
    gw_child = 5
    child = user32.GetWindow(wintypes.HWND(hwnd), gw_child)
    if not child:
        return False
    user32.SetFocus(child)
    return True


class VideoSurface(QWidget):
    """Black native window that mpv renders into."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("VideoSurface")
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        lay = QVBoxLayout(self)
        self.status = QLabel("Chargement…")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.status)

    def wid(self) -> int:
        return int(self.winId())


class PlayerPage(QWidget):
    stop_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.bar = QFrame()
        self.bar.setObjectName("PlayerBar")
        top = QHBoxLayout(self.bar)
        top.setContentsMargins(12, 6, 16, 6)
        self.back_button = QPushButton("←  Retour")
        self.back_button.setObjectName("Link")
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.setToolTip("Arrêter la lecture (q dans la vidéo)")
        self.back_button.clicked.connect(self.stop_requested)
        self.title = QLabel()
        self.title.setObjectName("SectionTitle")
        hint = QLabel("f : plein écran · espace : pause · ← → : avancer / reculer")
        hint.setObjectName("Muted")
        top.addWidget(self.back_button)
        top.addSpacing(12)
        top.addWidget(self.title, 1)
        top.addWidget(hint)
        lay.addWidget(self.bar)

        self.surface = VideoSurface()
        lay.addWidget(self.surface, 1)

        self._focus_attempts = 0
        self._focus_timer = QTimer(self)
        self._focus_timer.setInterval(FOCUS_RETRY_MS)
        self._focus_timer.timeout.connect(self._try_focus)

    def video_wid(self) -> int:
        return self.surface.wid()

    def start(self, title: str) -> None:
        self.title.setText(title)
        self.surface.status.setText("Chargement…")
        self.set_immersive(False)
        self._focus_attempts = 0
        self._focus_timer.start()

    def stop(self) -> None:
        self._focus_timer.stop()
        self.set_immersive(False)

    def set_immersive(self, on: bool) -> None:
        """Fullscreen: video only, no bar."""
        self.bar.setVisible(not on)

    def _try_focus(self) -> None:
        """Send keystrokes to mpv as soon as its window exists, without a first click."""
        self._focus_attempts += 1
        if focus_child_window(self.video_wid()) or self._focus_attempts >= FOCUS_ATTEMPTS:
            self._focus_timer.stop()
