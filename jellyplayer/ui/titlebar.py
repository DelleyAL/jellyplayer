"""One bar instead of two: the app's own top bar replaces the Windows title bar.

The main window is frameless for Qt, but keeps the native Windows styles (caption,
thick frame, min/max boxes) so that Windows still gives it its shadow, rounded corners,
animations, Aero Snap and resizing. `handle_native_event` turns the whole window into
client area (WM_NCCALCSIZE) and puts the resize borders back inside its edges
(WM_NCHITTEST).

A caption bar (see `make_caption`) moves the window when dragged (native move, so snap
to screen edges works) and maximizes it on double-click; `WindowControls` are the
minimize / maximize / close buttons at its right end.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QFont, QFontDatabase, QMouseEvent
from PySide6.QtWidgets import QHBoxLayout, QToolButton, QWidget

IS_WINDOWS = sys.platform == "win32"

# Segoe Fluent Icons (Windows 11), else Segoe MDL2 Assets (Windows 10): same code points.
GLYPHS = {"min": "\ue921", "max": "\ue922", "restore": "\ue923", "close": "\ue8bb"}
FALLBACK = {"min": "─", "max": "□", "restore": "❐", "close": "✕"}

WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT = 10, 11, 12, 13, 14
HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 15, 16, 17
GWL_STYLE = -16
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
NATIVE_STYLES = WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX
SWP_FLAGS = 0x0020 | 0x0002 | 0x0001 | 0x0004 | 0x0010  # FRAMECHANGED, NOMOVE/SIZE/ZORDER/ACTIVATE
SM_CXSIZEFRAME, SM_CYSIZEFRAME, SM_CXPADDEDBORDER = 32, 33, 92
RESIZE_BORDER = 5  # px at 100 %
ICON_PX = 9  # glyph size, like Windows' own caption buttons


def icon_font() -> QFont | None:
    families = set(QFontDatabase.families())
    for name in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if name in families:
            font = QFont(name)
            font.setPixelSize(ICON_PX)  # the style sheet sets it too (it wins)
            return font
    return None


class WindowControls(QWidget):
    """Minimize / maximize-restore / close, for the window this widget is in."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("WindowControls")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._font = icon_font()
        self.min_button = self._button("min", "Réduire")
        self.max_button = self._button("max", "Agrandir")
        self.close_button = self._button("close", "Fermer")
        self.close_button.setObjectName("WindowClose")
        self.min_button.clicked.connect(lambda: self.window().showMinimized())
        self.max_button.clicked.connect(self._toggle_maximized)
        self.close_button.clicked.connect(lambda: self.window().close())
        for b in (self.min_button, self.max_button, self.close_button):
            lay.addWidget(b)
        if not IS_WINDOWS:
            self.setVisible(False)  # the system's own title bar has these buttons

    def _glyph(self, key: str) -> str:
        return (GLYPHS if self._font is not None else FALLBACK)[key]

    def _button(self, key: str, tip: str) -> QToolButton:
        b = QToolButton()
        b.setObjectName("WindowButton")
        b.setText(self._glyph(key))
        b.setToolTip(tip)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if self._font is not None:
            b.setFont(self._font)
        return b

    def _toggle_maximized(self) -> None:
        toggle_maximized(self.window())

    def sync(self) -> None:
        """Maximize or restore icon, after a window state change."""
        maximized = self.window().isMaximized()
        self.max_button.setText(self._glyph("restore" if maximized else "max"))
        self.max_button.setToolTip("Restaurer" if maximized else "Agrandir")


def toggle_maximized(window: QWidget) -> None:
    if window.isMaximized():
        window.showNormal()
    else:
        window.showMaximized()


class _CaptionFilter(QObject):
    """Drag the bar (or a label in it) to move the window; double-click to maximize."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if not isinstance(event, QMouseEvent) or event.button() != Qt.MouseButton.LeftButton:
            return False
        widget = obj if isinstance(obj, QWidget) else None
        if widget is None:
            return False
        window = widget.window()
        if window.isFullScreen():
            return False
        if event.type() == QEvent.Type.MouseButtonDblClick:
            toggle_maximized(window)
            return True
        if event.type() == QEvent.Type.MouseButtonPress:
            handle = window.windowHandle()
            if handle is not None and handle.startSystemMove():
                return True
        return False


_caption_filter: _CaptionFilter | None = None


def make_caption(bar: QWidget) -> None:
    """Let `bar` move the window like a title bar. Clicks on its buttons and fields are
    theirs; presses on the bar itself or on its labels (which ignore them) move it."""
    global _caption_filter
    if _caption_filter is None:
        _caption_filter = _CaptionFilter()
    bar.installEventFilter(_caption_filter)


# -- Windows ----------------------------------------------------------------------------


class _Rect(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _Msg(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint),
                ("wParam", ctypes.c_size_t), ("lParam", ctypes.c_ssize_t),
                ("time", ctypes.c_ulong), ("pt_x", ctypes.c_long), ("pt_y", ctypes.c_long)]


class _NcCalcSizeParams(ctypes.Structure):
    _fields_ = [("rgrc", _Rect * 3), ("lppos", ctypes.c_void_p)]


def _user32() -> Any:
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    user32.IsZoomed.argtypes = [ctypes.c_void_p]
    user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Rect)]
    user32.GetDpiForWindow.argtypes = [ctypes.c_void_p]
    user32.GetSystemMetricsForDpi.argtypes = [ctypes.c_int, ctypes.c_uint]
    return user32


def _frame(hwnd: int) -> tuple[int, int]:
    """Width of the resize frame (x, y) in physical pixels."""
    user32 = _user32()
    dpi = user32.GetDpiForWindow(hwnd) or 96
    pad = user32.GetSystemMetricsForDpi(SM_CXPADDEDBORDER, dpi)
    return (
        user32.GetSystemMetricsForDpi(SM_CXSIZEFRAME, dpi) + pad,
        user32.GetSystemMetricsForDpi(SM_CYSIZEFRAME, dpi) + pad,
    )


def _resize_border(hwnd: int) -> int:
    """Resize grip inside the window's edges, in physical pixels (thin: the scroll bars
    run along the right edge)."""
    dpi = _user32().GetDpiForWindow(hwnd) or 96
    return max(4, round(RESIZE_BORDER * dpi / 96))


def apply_native_styles(window: QWidget) -> None:
    """Give the frameless window back the styles Windows needs for snap, shadow and
    resizing. Qt drops them again on some state changes: call after each one."""
    if not IS_WINDOWS or window.isFullScreen() or window.windowHandle() is None:
        return
    user32 = _user32()
    hwnd = int(window.winId())
    style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
    if style & NATIVE_STYLES == NATIVE_STYLES:
        return
    user32.SetWindowLongPtrW(hwnd, GWL_STYLE, style | NATIVE_STYLES)
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_FLAGS)


def handle_native_event(window: QWidget, message: int) -> int | None:
    """Result for a Windows message, or None to let Qt handle it."""
    msg = _Msg.from_address(message)
    if msg.message == WM_NCCALCSIZE and msg.wParam:
        if window.isFullScreen():
            return None
        user32 = _user32()
        if user32.IsZoomed(msg.hwnd):
            # A maximized window overhangs the screen by its frame: keep the client on it.
            fx, fy = _frame(int(msg.hwnd))
            rect = _NcCalcSizeParams.from_address(msg.lParam).rgrc[0]
            rect.left += fx
            rect.right -= fx
            rect.top += fy
            rect.bottom -= fy
        return 0  # no title bar, no visible frame: all client area
    if msg.message == WM_NCHITTEST:
        user32 = _user32()
        if window.isFullScreen() or user32.IsZoomed(msg.hwnd):
            return None
        x = ctypes.c_short(msg.lParam & 0xFFFF).value
        y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
        r = _Rect()
        user32.GetWindowRect(msg.hwnd, ctypes.byref(r))
        fx = fy = _resize_border(int(msg.hwnd))
        left, right = x < r.left + fx, x >= r.right - fx
        top, bottom = y < r.top + fy, y >= r.bottom - fy
        if top:
            return HTTOPLEFT if left else HTTOPRIGHT if right else HTTOP
        if bottom:
            return HTBOTTOMLEFT if left else HTBOTTOMRIGHT if right else HTBOTTOM
        if left:
            return HTLEFT
        if right:
            return HTRIGHT
        return None
    return None
