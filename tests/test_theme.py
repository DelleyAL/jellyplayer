from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette

from jellyplayer.ui import theme


def test_apply_dark_then_light(qapp):
    theme.apply(qapp, "dark")
    dark_css = qapp.styleSheet()
    assert theme.BG == theme.DARK.bg
    assert qapp.palette().color(QPalette.ColorRole.Window).name() == theme.DARK.bg
    theme.apply(qapp, "light")
    assert qapp.styleSheet() != dark_css
    assert theme.BG == theme.LIGHT.bg
    assert theme.TEXT == theme.LIGHT.text
    assert qapp.palette().color(QPalette.ColorRole.Window).name() == theme.LIGHT.bg
    theme.apply(qapp, "dark")


def test_player_parts_stay_dark_in_light_theme(qapp):
    css = theme.build_stylesheet(theme.LIGHT)
    assert theme.LIGHT.bg in css
    player = css.split("#PlayerBar")[1].split("QScrollBar:vertical")[0]
    assert theme.LIGHT.text not in player
    assert theme.DARK.text in player


def test_system_follows_color_scheme(qapp, monkeypatch):
    scheme = {"value": Qt.ColorScheme.Light}

    class Hints:
        def colorScheme(self):  # noqa: N802
            return scheme["value"]

        class colorSchemeChanged:  # noqa: N801
            @staticmethod
            def connect(_slot):
                pass

    monkeypatch.setattr(theme.QGuiApplication, "styleHints", staticmethod(lambda: Hints()))
    theme.apply(qapp, "system")
    assert theme.BG == theme.LIGHT.bg
    scheme["value"] = Qt.ColorScheme.Dark
    theme._on_scheme_changed()
    assert theme.BG == theme.DARK.bg
    scheme["value"] = Qt.ColorScheme.Unknown
    assert theme.resolve("system") is theme.DARK
    assert theme.resolve("dark") is theme.DARK
    theme.apply(qapp, "dark")
