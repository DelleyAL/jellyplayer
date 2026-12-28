"""The app's own title bar: resizing by the edges, maximizing, moving the window."""

from __future__ import annotations

import ctypes
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QHBoxLayout, QWidget

from jellyplayer.ui import titlebar as tb


class FakeUser32:
    """A window at (100, 50)-(900, 650), 5 px of resize border at 100 %."""

    def __init__(self, *, zoomed: bool = False, dpi: int = 96, origin: tuple[int, int] = (100, 50),
                 ) -> None:
        self.zoomed, self.dpi, self.origin = zoomed, dpi, origin

    def IsZoomed(self, _hwnd: Any) -> bool:  # noqa: N802
        return self.zoomed

    def GetDpiForWindow(self, _hwnd: Any) -> int:  # noqa: N802
        return self.dpi

    def GetSystemMetricsForDpi(self, metric: int, _dpi: int) -> int:  # noqa: N802
        return {tb.SM_CXPADDEDBORDER: 4, tb.SM_CXSIZEFRAME: 3, tb.SM_CYSIZEFRAME: 5}[metric]

    def GetWindowRect(self, _hwnd: Any, ref: Any) -> None:  # noqa: N802
        x, y = self.origin
        rect = ref._obj
        rect.left, rect.top, rect.right, rect.bottom = x, y, x + 800, y + 600


def window(*, fullscreen: bool = False) -> Any:
    return SimpleNamespace(isFullScreen=lambda: fullscreen)


def hit(monkeypatch: pytest.MonkeyPatch, x: int, y: int, *, fullscreen: bool = False,
        **kw: Any) -> int | None:
    monkeypatch.setattr(tb, "_user32", lambda: FakeUser32(**kw))
    msg = tb._Msg(hwnd=1, message=tb.WM_NCHITTEST, lParam=((y & 0xFFFF) << 16) | (x & 0xFFFF))
    return tb.handle_native_event(window(fullscreen=fullscreen), ctypes.addressof(msg))


@pytest.mark.parametrize(("x", "y", "zone"), [
    (101, 300, tb.HTLEFT), (898, 300, tb.HTRIGHT), (500, 51, tb.HTTOP), (500, 648, tb.HTBOTTOM),
    (101, 51, tb.HTTOPLEFT), (898, 51, tb.HTTOPRIGHT), (101, 648, tb.HTBOTTOMLEFT),
    (898, 648, tb.HTBOTTOMRIGHT), (500, 300, None), (106, 56, None),
])
def test_edges_resize_the_window(
    monkeypatch: pytest.MonkeyPatch, x: int, y: int, zone: int | None
) -> None:
    assert hit(monkeypatch, x, y) == zone


def test_edges_on_a_screen_left_of_the_main_one(monkeypatch: pytest.MonkeyPatch) -> None:
    # Negative coordinates come as 16-bit words.
    assert hit(monkeypatch, -1899, -300, origin=(-1900, -500)) == tb.HTLEFT
    assert hit(monkeypatch, -1500, -300, origin=(-1900, -500)) is None


@pytest.mark.parametrize("state", [{"fullscreen": True}, {"zoomed": True}], ids=str)
def test_no_resizing_when_the_window_fills_the_screen(
    monkeypatch: pytest.MonkeyPatch, state: dict[str, bool]
) -> None:
    assert hit(monkeypatch, 101, 300, **state) is None


@pytest.mark.parametrize(("dpi", "pixels"), [(0, 5), (72, 4), (96, 5), (120, 6), (192, 10)])
def test_resize_border_follows_the_screen_scale(
    monkeypatch: pytest.MonkeyPatch, dpi: int, pixels: int
) -> None:
    monkeypatch.setattr(tb, "_user32", lambda: FakeUser32(dpi=dpi))
    assert tb._resize_border(1) == pixels


@pytest.mark.parametrize(("state", "result", "rect"), [
    ({}, 0, (0, 0, 1920, 1080)),
    ({"zoomed": True}, 0, (7, 9, 1913, 1071)),  # stays inside the screen
    ({"fullscreen": True}, None, (0, 0, 1920, 1080)),
], ids=["normal", "maximized", "fullscreen"])
def test_client_area(
    monkeypatch: pytest.MonkeyPatch, state: dict[str, bool], result: int | None,
    rect: tuple[int, ...],
) -> None:
    monkeypatch.setattr(tb, "_user32", lambda: FakeUser32(zoomed=state.get("zoomed", False)))
    params = tb._NcCalcSizeParams()
    params.rgrc[0] = tb._Rect(0, 0, 1920, 1080)
    msg = tb._Msg(hwnd=1, message=tb.WM_NCCALCSIZE, wParam=1, lParam=ctypes.addressof(params))
    win = window(fullscreen=state.get("fullscreen", False))
    assert tb.handle_native_event(win, ctypes.addressof(msg)) == result
    r = params.rgrc[0]
    assert (r.left, r.top, r.right, r.bottom) == rect


def test_other_windows_messages_are_left_to_qt() -> None:
    msg = tb._Msg(hwnd=1, message=0x0200)
    assert tb.handle_native_event(window(), ctypes.addressof(msg)) is None


@pytest.fixture
def bar(qapp: Any) -> Any:
    win = QWidget()
    lay = QHBoxLayout(win)
    controls = tb.WindowControls()
    lay.addWidget(controls)
    tb.make_caption(win)
    win.show()
    yield win, controls
    win.close()


def double_click(widget: QWidget, button: Qt.MouseButton) -> None:
    from PySide6.QtWidgets import QApplication

    QApplication.sendEvent(widget, QMouseEvent(
        QEvent.Type.MouseButtonDblClick, QPointF(5, 5), QPointF(5, 5), button, button,
        Qt.KeyboardModifier.NoModifier,
    ))


def test_window_buttons(bar: Any) -> None:
    win, controls = bar
    controls.max_button.click()
    controls.sync()
    assert win.isMaximized() and controls.max_button.toolTip() == "Restaurer"
    controls.max_button.click()
    controls.sync()
    assert not win.isMaximized() and controls.max_button.toolTip() == "Agrandir"
    controls.min_button.click()
    assert win.isMinimized()
    controls.close_button.click()
    assert not win.isVisible()


def test_double_click_on_the_bar_maximizes(bar: Any) -> None:
    win, _controls = bar
    double_click(win, Qt.MouseButton.RightButton)
    assert not win.isMaximized()
    double_click(win, Qt.MouseButton.LeftButton)
    assert win.isMaximized()
    double_click(win, Qt.MouseButton.LeftButton)
    assert not win.isMaximized()


def test_double_click_does_nothing_in_fullscreen(bar: Any) -> None:
    win, _controls = bar
    win.showFullScreen()
    double_click(win, Qt.MouseButton.LeftButton)
    assert win.isFullScreen()
