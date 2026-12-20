"""Video drawn by mpv's render API in a QOpenGLWidget (macOS; optional elsewhere).

On Windows and Linux/X11, mpv draws into a native child window (`wid`). On macOS libmpv
cannot do that: the app creates an OpenGL render context for mpv (`vo=libmpv`) and paints
each frame itself. The canvas is transparent for the mouse, so the VideoSurface around it
still receives and forwards input to mpv exactly as with `wid`.

Threading: mpv is created in the playback thread, which calls `attach` / `detach`; the
render context must be created, used and freed with the widget's GL context current, in
the UI thread. Both calls hop to the UI thread through queued signals and wait.
"""

from __future__ import annotations

import ctypes
import logging
import threading
from typing import Any

from PySide6.QtCore import QThread, Signal, Slot
from PySide6.QtGui import QOpenGLContext
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QWidget

log = logging.getLogger(__name__)

ATTACH_TIMEOUT = 5.0
DETACH_TIMEOUT = 3.0


def _proc_address(name: bytes) -> int:
    ctx = QOpenGLContext.currentContext()
    if ctx is None:
        return 0
    addr = ctx.getProcAddress(name)
    if addr is None:
        return 0
    if isinstance(addr, int):
        return addr
    try:  # a sip/shiboken void pointer
        return int(addr)
    except TypeError:
        return ctypes.cast(addr, ctypes.c_void_p).value or 0


class MpvGlCanvas(QOpenGLWidget):
    """A RenderHost (see player.RenderHost) that paints mpv's frames."""

    _repaint = Signal()
    _attach_requested = Signal(object)
    _detach_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("MpvGlCanvas")
        self._ctx: Any = None
        self._proc_fn: Any = None  # keeps the ctypes callback alive
        self._attached = threading.Event()
        self._detached = threading.Event()
        self._error: Exception | None = None
        self.frames = 0  # frames painted since attach (the loading screen hides after one)
        self._repaint.connect(self.update)
        self._attach_requested.connect(self._do_attach)
        self._detach_requested.connect(self._do_detach)

    @property
    def active(self) -> bool:
        return self._ctx is not None

    # -- RenderHost (playback thread) --------------------------------------------------------

    def attach(self, player: Any) -> None:
        if QThread.currentThread() is self.thread():
            self._do_attach(player)
        else:
            self._attached.clear()
            self._attach_requested.emit(player)
            if not self._attached.wait(ATTACH_TIMEOUT):
                raise RuntimeError("Le rendu vidéo n'a pas démarré")
        if self._error is not None:
            raise RuntimeError(f"Rendu vidéo impossible : {self._error}") from self._error

    def detach(self) -> None:
        if QThread.currentThread() is self.thread():
            self._do_detach()
            return
        if self._ctx is None:
            return
        self._detached.clear()
        self._detach_requested.emit()
        if not self._detached.wait(DETACH_TIMEOUT):
            log.warning("Contexte de rendu mpv non libéré à temps")

    # -- UI thread ---------------------------------------------------------------------------

    @Slot(object)
    def _do_attach(self, player: Any) -> None:
        from jellyplayer.player import load_mpv

        self._error = None
        try:
            mpv = load_mpv()
            self.makeCurrent()

            def get_proc_address(_ctx: Any, name: bytes) -> int:
                return _proc_address(name)

            self._proc_fn = mpv.MpvGlGetProcAddressFn(get_proc_address)
            self._ctx = mpv.MpvRenderContext(
                player, "opengl", opengl_init_params={"get_proc_address": self._proc_fn}
            )
            self._ctx.update_cb = self._repaint.emit  # from mpv's thread: queued
            self.frames = 0
        except Exception as e:  # no GL, old libmpv…
            log.exception("Contexte de rendu mpv impossible")
            self._error = e
            self._ctx = None
        finally:
            self.doneCurrent()
            self._attached.set()

    @Slot()
    def _do_detach(self) -> None:
        ctx, self._ctx = self._ctx, None
        if ctx is not None:
            self.makeCurrent()
            try:
                ctx.free()
            except Exception:
                log.exception("Libération du contexte de rendu mpv")
            finally:
                self.doneCurrent()
        self.frames = 0
        self._detached.set()
        self.update()

    def paintGL(self) -> None:  # noqa: N802
        ctx = self._ctx
        funcs = self.context().functions()
        if ctx is None:
            funcs.glClearColor(0.0, 0.0, 0.0, 1.0)
            funcs.glClear(0x00004000)  # GL_COLOR_BUFFER_BIT
            return
        ratio = self.devicePixelRatioF()
        ctx.render(
            flip_y=True,
            opengl_fbo={
                "w": max(1, round(self.width() * ratio)),
                "h": max(1, round(self.height() * ratio)),
                "fbo": self.defaultFramebufferObject(),
            },
        )
        self.frames += 1
