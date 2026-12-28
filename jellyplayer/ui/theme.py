"""Themes: Fusion style, palette and stylesheet, dark or light (or following Windows).

The module constants (`BG`, `TEXT`, ...) always hold the colors of the active theme and are
read at paint time. The player page and the poster overlays stay dark in every theme: they use
the `DARK` colors directly.
"""

from __future__ import annotations

from typing import NamedTuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QWidget

MODES = ("system", "dark", "light")


class Colors(NamedTuple):
    bg: str
    surface: str
    surface_2: str
    border: str
    text: str
    muted: str
    accent: str  # Jellyfin blue
    accent_hover: str
    error: str
    primary: str  # main button
    on_primary: str


DARK = Colors(
    bg="#1d2023",
    surface="#24282c",
    surface_2="#2e3237",
    border="#3b4046",
    text="#e8eaed",
    muted="#a6abb1",
    accent="#00a4dc",
    accent_hover="#1cb6ec",
    error="#ff6b6b",
    primary="#ffffff",
    on_primary="#111316",
)
LIGHT = Colors(
    bg="#f4f5f7",
    surface="#ffffff",
    surface_2="#e9ebef",
    border="#d0d4db",
    text="#1b1e23",
    muted="#5f6670",
    accent="#00a4dc",
    accent_hover="#0086b3",
    error="#c62828",
    primary="#1b1e23",
    on_primary="#ffffff",
)

BG = DARK.bg
SURFACE = DARK.surface
SURFACE_2 = DARK.surface_2
BORDER = DARK.border
TEXT = DARK.text
MUTED = DARK.muted
ACCENT = DARK.accent
ACCENT_HOVER = DARK.accent_hover
ERROR = DARK.error

_mode = "system"
_connected: QGuiApplication | None = None


def build_stylesheet(c: Colors) -> str:
    """Stylesheet for the colors `c`; the player parts always use the dark colors."""
    d = DARK
    return f"""
QWidget {{ color: {c.text}; }}
QMainWindow, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{
    background: {c.bg};
}}
QToolTip {{
    background: {c.surface_2}; color: {c.text}; border: 1px solid {c.border}; padding: 4px;
}}

#TopBar {{ background: {c.bg}; border: none; }}
#TopBar QToolButton#WindowButton, #TopBar QToolButton#WindowClose {{ color: {c.text}; }}
#TopBar QToolButton#WindowClose:hover {{ color: white; }}
#AppName {{ font-size: 16pt; font-weight: 700; color: {c.text}; padding-right: 12px; }}
#NavButton {{
    background: transparent; border: none; border-radius: 15px;
    padding: 6px 14px; color: {c.muted}; font-size: 10.5pt;
}}
#NavButton:hover {{ color: {c.text}; background: rgba(128, 134, 142, 60); }}
#NavButton:checked {{ color: {c.text}; background: rgba(128, 134, 142, 60); font-weight: 600; }}

#PageTitle {{ font-size: 20pt; font-weight: 700; }}
#SectionTitle {{ font-size: 14pt; font-weight: 700; }}
#ItemTitle {{ font-size: 24pt; font-weight: 700; }}
#ItemSeries {{ font-size: 13pt; color: {c.accent}; }}
#Meta, #Muted {{ color: {c.muted}; }}
#Overview {{ font-size: 10.5pt; line-height: 140%; }}
#Error {{ color: {c.error}; }}
#TechChip {{
    border: 1px solid {c.muted}; border-radius: 4px; padding: 1px 6px;
    font-size: 8.5pt; font-weight: 700;
}}
QPushButton#SeeAll {{
    background: transparent; border: none; color: {c.muted}; padding: 2px 8px;
}}
QPushButton#SeeAll:hover {{ color: {c.text}; }}
#Status {{ color: {c.muted}; padding: 24px; font-size: 11pt; }}

QPushButton {{
    background: rgba(128, 134, 142, 60); border: 1px solid rgba(128, 134, 142, 70);
    border-radius: 10px; padding: 8px 16px; font-size: 10.5pt;
}}
QPushButton:hover {{ border-color: {c.accent}; }}
QPushButton:pressed {{ background: {c.border}; }}
QPushButton:disabled {{ color: {c.muted}; border-color: {c.surface_2}; }}
QPushButton#Primary {{
    background: {c.primary}; border: 1px solid {c.primary}; color: {c.on_primary};
    font-weight: 700;
}}
QPushButton#Primary:hover {{ background: {c.muted}; border-color: {c.muted}; }}
QPushButton#Primary:disabled {{ background: {c.surface_2}; border-color: {c.surface_2}; }}
QPushButton#Link {{
    background: transparent; border: none; color: {c.accent}; padding: 2px 4px;
}}
QPushButton#Link:hover {{ color: {c.accent_hover}; text-decoration: underline; }}
QPushButton#Chip {{
    background: rgba(128, 134, 142, 50); border: 1px solid {c.border}; border-radius: 13px;
    padding: 3px 12px; color: {c.text}; font-size: 9.5pt;
}}
QPushButton#Chip:hover {{ border-color: {c.accent}; background: rgba(0, 164, 220, 40); }}
#Tagline {{ color: {c.muted}; font-style: italic; font-size: 11pt; }}
#HeroTitle {{ color: {DARK.text}; font-size: 30pt; font-weight: 800; background: transparent; }}
#HeroSubtitle {{ color: {DARK.text}; font-size: 13pt; font-weight: 600; background: transparent; }}
#HeroMeta {{ color: {DARK.text}; font-size: 10.5pt; background: transparent; }}
QPushButton#HeroPrimary {{
    background: white; border: 1px solid white; color: #111316; font-weight: 700;
}}
QPushButton#HeroPrimary:hover {{ background: #d5d8dc; border-color: #d5d8dc; }}
#HeroOverview {{ color: #d0d3d8; font-size: 11pt; background: transparent; }}
QPushButton#HeroSecondary {{
    background: rgba(255, 255, 255, 40); border: 1px solid rgba(255, 255, 255, 60);
    color: {DARK.text}; font-weight: 600;
}}
QPushButton#HeroSecondary:hover {{ background: rgba(255, 255, 255, 70); }}
QToolButton {{
    background: transparent; border: none; border-radius: 6px; padding: 6px; font-size: 12pt;
}}
QToolButton:hover {{ background: rgba(128, 134, 142, 60); }}
QToolButton:disabled {{ color: {c.border}; }}
QToolButton#Person {{
    color: {c.muted}; border-radius: 14px; padding: 12px 6px; font-size: 12.5pt;
}}
QToolButton#Person:hover, QToolButton#Person:focus {{
    color: {c.text}; background: rgba(128, 134, 142, 60);
}}

QLineEdit, QComboBox {{
    background: {c.surface_2}; border: 1px solid {c.border}; border-radius: 6px;
    padding: 6px 10px; selection-background-color: {c.accent};
}}
QLineEdit:focus, QComboBox:focus {{ border-color: {c.accent}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {c.surface_2}; border: 1px solid {c.border}; selection-background-color: {c.accent};
}}

QTabBar::tab {{
    background: transparent; color: {c.muted}; padding: 8px 14px; border: none;
    border-bottom: 2px solid transparent; font-size: 10.5pt;
}}
QTabBar::tab:hover {{ color: {c.text}; }}
QTabBar::tab:selected {{ color: {c.text}; border-bottom: 2px solid {c.accent}; font-weight: 600; }}

QListView {{ background: transparent; border: none; outline: none; }}
QToolButton#RowArrow {{
    background: rgba(15, 17, 21, 190); color: white; border-radius: 14px;
    font-size: 26pt; font-weight: 700; padding: 0;
}}
QToolButton#RowArrow:hover {{ background: rgba(70, 76, 84, 230); }}
#PlayerBar {{ background: #000; }}
QToolButton#PlayerIcon {{
    background: transparent; border: none; border-radius: 22px; color: {d.text}; padding: 0;
}}
QToolButton#PlayerIcon:hover {{ background: rgba(255, 255, 255, 30); }}
QToolButton#PlayerIcon:pressed {{ background: rgba(255, 255, 255, 50); }}
QToolButton#PlayerIcon:disabled {{ color: rgba(255, 255, 255, 80); }}
QLabel#PlayerTime {{ color: {d.text}; font-size: 10.5pt; background: transparent; }}
QLabel#PlayerTitle {{
    color: {d.text}; font-size: 12pt; font-weight: 600; background: transparent;
}}
QLabel#PlayerBubble {{
    background: rgba(16, 18, 22, 235); color: {d.text}; border: 1px solid {d.border};
    border-radius: 6px; padding: 3px 9px; font-weight: 600;
}}
QSlider#PlayerVolume::groove:horizontal {{
    height: 4px; background: rgba(255, 255, 255, 60); border-radius: 2px;
}}
QSlider#PlayerVolume::sub-page:horizontal {{ background: {d.text}; border-radius: 2px; }}
QSlider#PlayerVolume::handle:horizontal {{
    background: {d.text}; width: 12px; height: 12px; margin: -4px 0; border-radius: 6px;
}}
QMenu#PlayerMenu {{ background: rgb(16, 18, 22); border: 1px solid {d.border}; padding: 6px; }}
QMenu#PlayerMenu::item {{ padding: 7px 28px 7px 28px; border-radius: 4px; }}
QMenu#PlayerMenu::item:selected {{ background: {d.surface_2}; }}
QMenu#PlayerMenu::item:disabled {{ color: {d.muted}; padding-left: 12px; }}
QMenu#PlayerMenu::separator {{ height: 1px; background: {d.border}; margin: 6px 4px; }}
QMenu#PlayerMenu::indicator {{ width: 14px; height: 14px; left: 8px; }}
QToolButton#WindowButton, QToolButton#WindowClose {{
    background: transparent; border: none; border-radius: 0; color: {d.text};
    min-width: 42px; max-width: 42px; min-height: 30px; max-height: 30px; padding: 0;
    font-family: "Segoe Fluent Icons", "Segoe MDL2 Assets"; font-size: 9px;
}}
QToolButton#WindowButton:hover {{ background: {c.surface_2}; }}
QToolButton#WindowButton:pressed {{ background: {c.border}; }}
QToolButton#WindowClose:hover {{ background: #c42b1c; color: white; }}
QToolButton#WindowClose:pressed {{ background: #a62a1d; color: white; }}
#VideoSurface {{ background: #000; }}
#VideoSurface QLabel {{ color: {d.muted}; font-size: 12pt; background: transparent; }}
#UpNext {{ background: rgba(24, 27, 33, 235); border: 1px solid {d.border}; border-radius: 12px; }}
#UpNext QLabel#SectionTitle {{ color: {d.text}; font-size: 15pt; }}
#UpNext QLabel#ItemSeries {{ color: {d.accent}; }}
#SettingsTitle {{ font-size: 15pt; font-weight: 700; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{
    background: {c.border}; border-radius: 5px; min-height: 30px; min-width: 30px;
}}
QScrollBar::handle:hover {{ background: {c.muted}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

#LoginCard {{ background: {c.surface}; border: 1px solid {c.border}; border-radius: 12px; }}
QStatusBar {{ background: {c.surface}; color: {c.muted}; border-top: 1px solid {c.border}; }}
QMenu {{ background: {c.surface_2}; border: 1px solid {c.border}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {c.accent}; }}
QMessageBox {{ background: {c.surface}; }}
"""


def resolve(mode: str) -> Colors:
    """Colors for a pref value; "system" follows the Windows app mode (unknown -> dark)."""
    if mode == "light":
        return LIGHT
    if mode == "system":
        hints = QGuiApplication.styleHints()
        if hints is not None and hints.colorScheme() == Qt.ColorScheme.Light:
            return LIGHT
    return DARK


def page_color(tint: tuple[int, int, int] | None) -> QColor:
    """Page background tinted by a title's picture; the light theme stays plain."""
    if tint is None or BG != DARK.bg:
        return QColor(BG)
    return QColor(*tint)


def _set_constants(c: Colors) -> None:
    global BG, SURFACE, SURFACE_2, BORDER, TEXT, MUTED, ACCENT, ACCENT_HOVER, ERROR
    BG, SURFACE, SURFACE_2, BORDER = c.bg, c.surface, c.surface_2, c.border
    TEXT, MUTED, ACCENT, ACCENT_HOVER, ERROR = c.text, c.muted, c.accent, c.accent_hover, c.error


def _palette(c: Colors) -> QPalette:
    pal = QPalette()
    for role, color in (
        (QPalette.ColorRole.Window, c.bg),
        (QPalette.ColorRole.WindowText, c.text),
        (QPalette.ColorRole.Base, c.surface_2),
        (QPalette.ColorRole.AlternateBase, c.surface),
        (QPalette.ColorRole.ToolTipBase, c.surface_2),
        (QPalette.ColorRole.ToolTipText, c.text),
        (QPalette.ColorRole.Text, c.text),
        (QPalette.ColorRole.Button, c.surface_2),
        (QPalette.ColorRole.ButtonText, c.text),
        (QPalette.ColorRole.Highlight, c.accent),
        (QPalette.ColorRole.HighlightedText, "#ffffff"),
        (QPalette.ColorRole.Link, c.accent),
        (QPalette.ColorRole.PlaceholderText, c.muted),
    ):
        pal.setColor(role, QColor(color))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(c.muted))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(c.muted))
    return pal


def _on_scheme_changed(*_: object) -> None:
    app = QApplication.instance()
    if _mode == "system" and isinstance(app, QApplication):
        _apply_colors(app, resolve("system"))


def _apply_colors(app: QApplication, c: Colors) -> None:
    _set_constants(c)
    app.setStyle("Fusion")
    app.setPalette(_palette(c))
    app.setStyleSheet(build_stylesheet(c))
    for widget in app.allWidgets():  # painted by hand: repaint with the new constants
        if isinstance(widget, QWidget) and widget.isVisible():
            widget.update()


def apply(app: QApplication, mode: str = "system") -> None:
    """Apply the theme `mode` ("system", "dark" or "light") now, and follow Windows when
    the mode is "system"."""
    global _mode, _connected
    _mode = mode if mode in MODES else "system"
    hints = QGuiApplication.styleHints()
    if hints is not None and _connected is not app:
        hints.colorSchemeChanged.connect(_on_scheme_changed)
        _connected = app
    _apply_colors(app, resolve(_mode))
