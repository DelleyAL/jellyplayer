"""Dark theme: Fusion style, palette and stylesheet."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

BG = "#0f1115"
SURFACE = "#181b21"
SURFACE_2 = "#22262e"
BORDER = "#2c313a"
TEXT = "#e8eaed"
MUTED = "#9aa0a6"
ACCENT = "#00a4dc"  # Jellyfin blue
ACCENT_HOVER = "#1cb6ec"
ERROR = "#ff6b6b"

STYLESHEET = f"""
QWidget {{ color: {TEXT}; }}
QMainWindow, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{
    background: {BG};
}}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}

#TopBar {{ background: {SURFACE}; border-bottom: 1px solid {BORDER}; }}
#AppName {{ font-size: 16pt; font-weight: 700; color: {TEXT}; padding-right: 12px; }}
#NavButton {{
    background: transparent; border: none; border-radius: 6px;
    padding: 6px 12px; color: {MUTED}; font-size: 10.5pt;
}}
#NavButton:hover {{ color: {TEXT}; background: {SURFACE_2}; }}
#NavButton:checked {{ color: {TEXT}; background: {SURFACE_2}; font-weight: 600; }}

#PageTitle {{ font-size: 20pt; font-weight: 700; }}
#SectionTitle {{ font-size: 13pt; font-weight: 600; }}
#ItemTitle {{ font-size: 24pt; font-weight: 700; }}
#ItemSeries {{ font-size: 13pt; color: {ACCENT}; }}
#Meta, #Muted {{ color: {MUTED}; }}
#Overview {{ font-size: 10.5pt; line-height: 140%; }}
#Error {{ color: {ERROR}; }}
#Status {{ color: {MUTED}; padding: 24px; font-size: 11pt; }}

QPushButton {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 6px;
    padding: 8px 16px; font-size: 10.5pt;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {MUTED}; border-color: {SURFACE_2}; }}
QPushButton#Primary {{
    background: {ACCENT}; border: 1px solid {ACCENT}; color: white; font-weight: 600;
}}
QPushButton#Primary:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#Primary:disabled {{ background: {SURFACE_2}; border-color: {SURFACE_2}; }}
QPushButton#Link {{
    background: transparent; border: none; color: {ACCENT}; padding: 2px 4px;
}}
QPushButton#Link:hover {{ color: {ACCENT_HOVER}; text-decoration: underline; }}
QPushButton#Chip {{
    background: rgba(255, 255, 255, 18); border: 1px solid {BORDER}; border-radius: 13px;
    padding: 3px 12px; color: {TEXT}; font-size: 9.5pt;
}}
QPushButton#Chip:hover {{ border-color: {ACCENT}; background: rgba(0, 164, 220, 40); }}
#Tagline {{ color: {MUTED}; font-style: italic; font-size: 11pt; }}
#HeroTitle {{ font-size: 30pt; font-weight: 800; background: transparent; }}
#HeroSubtitle {{ font-size: 13pt; font-weight: 600; background: transparent; }}
#HeroMeta {{ color: {TEXT}; font-size: 10.5pt; background: transparent; }}
#HeroOverview {{ color: #d0d3d8; font-size: 11pt; background: transparent; }}
QPushButton#HeroSecondary {{
    background: rgba(255, 255, 255, 40); border: 1px solid rgba(255, 255, 255, 60);
    font-weight: 600;
}}
QPushButton#HeroSecondary:hover {{ background: rgba(255, 255, 255, 70); }}
QToolButton {{
    background: transparent; border: none; border-radius: 6px; padding: 6px; font-size: 12pt;
}}
QToolButton:hover {{ background: {SURFACE_2}; }}
QToolButton:disabled {{ color: {BORDER}; }}

QLineEdit, QComboBox {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 6px;
    padding: 6px 10px; selection-background-color: {ACCENT};
}}
QLineEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; selection-background-color: {ACCENT};
}}

QTabBar::tab {{
    background: transparent; color: {MUTED}; padding: 8px 14px; border: none;
    border-bottom: 2px solid transparent; font-size: 10.5pt;
}}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; font-weight: 600; }}

QListView {{ background: transparent; border: none; outline: none; }}
QToolButton#RowArrow {{
    background: rgba(15, 17, 21, 190); color: white; border-radius: 8px;
    font-size: 26pt; font-weight: 700; padding: 0;
}}
QToolButton#RowArrow:hover {{ background: rgba(0, 164, 220, 210); }}
#PlayerBar {{ background: #000; }}
QToolButton#PlayerIcon {{
    background: transparent; border: none; border-radius: 22px; color: {TEXT}; padding: 0;
}}
QToolButton#PlayerIcon:hover {{ background: rgba(255, 255, 255, 30); }}
QToolButton#PlayerIcon:pressed {{ background: rgba(255, 255, 255, 50); }}
QToolButton#PlayerIcon:disabled {{ color: rgba(255, 255, 255, 80); }}
QLabel#PlayerTime {{ color: {TEXT}; font-size: 10.5pt; background: transparent; }}
QLabel#PlayerTitle {{
    color: {TEXT}; font-size: 12pt; font-weight: 600; background: transparent;
}}
QLabel#PlayerBubble {{
    background: rgba(16, 18, 22, 235); color: {TEXT}; border: 1px solid {BORDER};
    border-radius: 6px; padding: 3px 9px; font-weight: 600;
}}
QSlider#PlayerVolume::groove:horizontal {{
    height: 4px; background: rgba(255, 255, 255, 60); border-radius: 2px;
}}
QSlider#PlayerVolume::sub-page:horizontal {{ background: {TEXT}; border-radius: 2px; }}
QSlider#PlayerVolume::handle:horizontal {{
    background: {TEXT}; width: 12px; height: 12px; margin: -4px 0; border-radius: 6px;
}}
QMenu#PlayerMenu {{ background: rgb(16, 18, 22); border: 1px solid {BORDER}; padding: 6px; }}
QMenu#PlayerMenu::item {{ padding: 7px 28px 7px 28px; border-radius: 4px; }}
QMenu#PlayerMenu::item:selected {{ background: {SURFACE_2}; }}
QMenu#PlayerMenu::item:disabled {{ color: {MUTED}; padding-left: 12px; }}
QMenu#PlayerMenu::separator {{ height: 1px; background: {BORDER}; margin: 6px 4px; }}
QMenu#PlayerMenu::indicator {{ width: 14px; height: 14px; left: 8px; }}
QToolButton#WindowButton, QToolButton#WindowClose {{
    background: transparent; border: none; border-radius: 0; color: {TEXT};
    min-width: 42px; max-width: 42px; min-height: 30px; max-height: 30px; padding: 0;
    font-family: "Segoe Fluent Icons", "Segoe MDL2 Assets"; font-size: 9px;
}}
QToolButton#WindowButton:hover {{ background: rgba(255, 255, 255, 25); }}
QToolButton#WindowButton:pressed {{ background: rgba(255, 255, 255, 40); }}
QToolButton#WindowClose:hover {{ background: #c42b1c; color: white; }}
QToolButton#WindowClose:pressed {{ background: #a62a1d; color: white; }}
#VideoSurface {{ background: #000; }}
#VideoSurface QLabel {{ color: {MUTED}; font-size: 12pt; background: transparent; }}
#UpNext {{ background: rgba(24, 27, 33, 235); border: 1px solid {BORDER}; border-radius: 12px; }}
#UpNext QLabel#SectionTitle {{ color: {TEXT}; font-size: 15pt; }}
#UpNext QLabel#ItemSeries {{ color: {ACCENT}; }}
#SettingsTitle {{ font-size: 15pt; font-weight: 700; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{
    background: {BORDER}; border-radius: 5px; min-height: 30px; min-width: 30px;
}}
QScrollBar::handle:hover {{ background: {MUTED}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

#LoginCard {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
QStatusBar {{ background: {SURFACE}; color: {MUTED}; border-top: 1px solid {BORDER}; }}
QMenu {{ background: {SURFACE_2}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {ACCENT}; }}
QMessageBox {{ background: {SURFACE}; }}
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    for role, color in (
        (QPalette.ColorRole.Window, BG),
        (QPalette.ColorRole.WindowText, TEXT),
        (QPalette.ColorRole.Base, SURFACE_2),
        (QPalette.ColorRole.AlternateBase, SURFACE),
        (QPalette.ColorRole.ToolTipBase, SURFACE_2),
        (QPalette.ColorRole.ToolTipText, TEXT),
        (QPalette.ColorRole.Text, TEXT),
        (QPalette.ColorRole.Button, SURFACE_2),
        (QPalette.ColorRole.ButtonText, TEXT),
        (QPalette.ColorRole.Highlight, ACCENT),
        (QPalette.ColorRole.HighlightedText, "#ffffff"),
        (QPalette.ColorRole.Link, ACCENT),
        (QPalette.ColorRole.PlaceholderText, MUTED),
    ):
        pal.setColor(role, QColor(color))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(MUTED))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(MUTED))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET)
