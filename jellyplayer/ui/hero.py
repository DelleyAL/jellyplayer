"""Home page banner: a few titles in turn over their full-width backdrop, as on Netflix."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEasingCurve, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QFontMetrics,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from jellyplayer.ui import theme
from jellyplayer.ui.grid import draw_cover
from jellyplayer.ui.images import ImageRef, backdrop_ref
from jellyplayer.ui.labels import episode_code, hero_meta, item_tint, resume_seconds, tagline

Item = dict[str, Any]

INTERVAL_MS = 8000
FADE_MS = 700
LOGO_W, LOGO_H = 420, 150
DOT, DOT_GAP = 8, 10


def logo_ref(item: Item, max_width: int = LOGO_W * 2) -> ImageRef | None:
    """The title's logo (transparent PNG), or its series' logo for an episode."""
    tag = (item.get("ImageTags") or {}).get("Logo")
    if tag:
        return ImageRef(item["Id"], "Logo", tag, max_width=max_width)
    if item.get("ParentLogoItemId") and item.get("ParentLogoImageTag"):
        return ImageRef(
            item["ParentLogoItemId"], "Logo", item["ParentLogoImageTag"], max_width=max_width
        )
    return None


def hero_title(item: Item) -> str:
    if item.get("Type") == "Episode":
        return item.get("SeriesName") or item.get("Name") or ""
    return item.get("Name") or ""


def hero_subtitle(item: Item) -> str:
    """Episode code and name, else the tagline."""
    if item.get("Type") == "Episode":
        code = episode_code(item)
        name = item.get("Name") or ""
        return f"{code} · {name}" if code else name
    return tagline(item)


def play_label(item: Item) -> str:
    pos = resume_seconds(item)
    return "▶  Reprendre" if pos > 0 else "▶  Lire"


class HeroBanner(QWidget):
    play_requested = Signal(object)  # item
    info_requested = Signal(object)  # item
    tint_changed = Signal(object)  # QColor: page background, fading with the pictures

    def __init__(self, images: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.images = images
        self.items: list[Item] = []
        self.index = 0
        self._previous: int | None = None
        self._fade = 1.0
        self.setMinimumHeight(360)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

        self._timer = QTimer(self)
        self._timer.setInterval(INTERVAL_MS)
        self._timer.timeout.connect(lambda: self.show_index(self.index + 1))
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(FADE_MS)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._anim.valueChanged.connect(self._on_fade)
        self._anim.finished.connect(self._fade_done)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(44, 0, 44, 48)
        lay.setSpacing(10)
        lay.addStretch(1)
        self.logo = QLabel()
        self.logo.setFixedHeight(LOGO_H)
        self.logo.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
        self.title = QLabel()
        self.title.setObjectName("HeroTitle")
        self.title.setWordWrap(True)
        self.subtitle = QLabel()
        self.subtitle.setObjectName("HeroSubtitle")
        self.meta = QLabel()
        self.meta.setObjectName("HeroMeta")
        self.overview = QLabel()
        self.overview.setObjectName("HeroOverview")
        self.overview.setWordWrap(True)
        self.overview.setMaximumWidth(620)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.play_button = QPushButton("▶  Lire")
        self.play_button.setObjectName("HeroPrimary")
        self.info_button = QPushButton("ⓘ  Plus d'infos")
        self.info_button.setObjectName("HeroSecondary")
        for b in (self.play_button, self.info_button):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(b)
        buttons.addStretch(1)
        self.play_button.clicked.connect(lambda: self._emit(self.play_requested))
        self.info_button.clicked.connect(lambda: self._emit(self.info_requested))
        for w in (self.logo, self.title, self.subtitle, self.meta, self.overview):
            lay.addWidget(w)
        lay.addSpacing(6)
        lay.addLayout(buttons)

        images.loaded.connect(self._on_image)
        self.hide()

    # -- content ----------------------------------------------------------------------

    @property
    def current(self) -> Item | None:
        return self.items[self.index] if self.items else None

    def set_items(self, items: list[Item]) -> None:
        self.items = [i for i in items if backdrop_ref(i, 1920) is not None]
        self.index = 0
        self._previous = None
        self._fade = 1.0
        self.setVisible(bool(self.items))
        for item in self.items:  # start downloading every backdrop and logo now
            self.images.get(backdrop_ref(item, 1920))
            self.images.get(logo_ref(item))
        self._render_text()
        self.tint_changed.emit(self.tint)
        if len(self.items) > 1 and not self.underMouse():
            self._timer.start()
        else:
            self._timer.stop()

    def show_index(self, index: int) -> None:
        if not self.items:
            return
        index %= len(self.items)
        if index == self.index:
            return
        self._previous = self.index
        self.index = index
        self._render_text()
        self._anim.stop()
        self._anim.start()
        if self._timer.isActive():
            self._timer.start()  # a full interval for the title chosen by hand

    @property
    def tint(self) -> QColor:
        """Colour of the page now: between the two titles during the cross-fade."""
        if not self.items:
            return theme.page_color(None)
        new = theme.page_color(item_tint(self.items[self.index]))
        if self._previous is None:
            return new
        old, t = theme.page_color(item_tint(self.items[self._previous])), self._fade
        return QColor(*(round(a + (b - a) * t) for a, b in (
            (old.red(), new.red()), (old.green(), new.green()), (old.blue(), new.blue()))))

    def _emit(self, signal: Any) -> None:
        if self.current is not None:
            signal.emit(self.current)

    def _render_text(self) -> None:
        item = self.current
        if item is None:
            return
        logo = self.images.get(logo_ref(item))
        if logo is not None and not logo.isNull():
            self.logo.setPixmap(self._scaled_logo(logo))
            self.logo.show()
            self.title.hide()
        else:
            self.logo.hide()
            self.title.setText(hero_title(item))
            self.title.show()
        sub = hero_subtitle(item)
        self.subtitle.setText(sub)
        self.subtitle.setVisible(bool(sub))
        self.meta.setText(hero_meta(item))
        overview = item.get("Overview") or ""
        fm = QFontMetrics(self.overview.font())
        # Two lines at most: elide the text to about twice the label's width.
        elided = fm.elidedText(overview, Qt.TextElideMode.ElideRight, 2 * 600)
        self.overview.setText(elided)
        self.overview.setVisible(bool(overview))
        self.play_button.setText(play_label(item))
        self.update()

    def _scaled_logo(self, pix: QPixmap) -> QPixmap:
        dpr = self.devicePixelRatioF() or 1.0
        scaled = pix.scaled(
            int(LOGO_W * dpr),
            int(LOGO_H * dpr),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        scaled.setDevicePixelRatio(dpr)
        return scaled

    def _on_image(self, key: str) -> None:
        item = self.current
        if item is None:
            return
        logo = logo_ref(item)
        if logo is not None and logo.key == key:
            self._render_text()
        refs = [backdrop_ref(item, 1920)]
        if self._previous is not None:
            refs.append(backdrop_ref(self.items[self._previous], 1920))
        if any(r is not None and r.key == key for r in refs):
            self.update()

    # -- cross-fade, pause on hover ---------------------------------------------------

    def _on_fade(self, value: object) -> None:
        self._fade = float(value)  # type: ignore[arg-type]
        self.tint_changed.emit(self.tint)
        self.update()

    def _fade_done(self) -> None:
        self._previous = None
        self._fade = 1.0
        self.tint_changed.emit(self.tint)
        self.update()

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802
        self._timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:  # noqa: N802
        if len(self.items) > 1:
            self._timer.start()
        super().leaveEvent(event)

    def hideEvent(self, event: Any) -> None:  # noqa: N802
        self._timer.stop()  # no banner turning behind another page or the player
        super().hideEvent(event)

    def showEvent(self, event: Any) -> None:  # noqa: N802
        if len(self.items) > 1 and not self.underMouse():
            self._timer.start()
        super().showEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        # 16:9 backdrops: about 40 % of the width, but never taller than 560 px.
        self.setFixedHeight(max(360, min(560, int(event.size().width() * 0.42))))
        super().resizeEvent(event)

    # -- dots -------------------------------------------------------------------------

    def _dot_rects(self) -> list[QRectF]:
        n = len(self.items)
        total = n * DOT + (n - 1) * DOT_GAP
        x = self.width() - 44 - total
        y = self.height() - 48 - DOT
        return [QRectF(x + i * (DOT + DOT_GAP), y, DOT, DOT) for i in range(n)]

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position()
        for i, rect in enumerate(self._dot_rects()):
            if rect.adjusted(-5, -5, 5, 5).contains(pos):
                self.show_index(i)
                return
        super().mousePressEvent(event)

    # -- painting ---------------------------------------------------------------------

    def _backdrop(self, index: int) -> QPixmap | None:
        return self.images.get(backdrop_ref(self.items[index], 1920))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(
            QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing
        )
        bg = self.tint
        rect = QRectF(self.rect())
        p.fillRect(rect, bg)
        if not self.items:
            return
        if self._previous is not None:
            prev = self._backdrop(self._previous)
            if prev is not None and not prev.isNull():
                draw_cover(p, rect, prev)
        pix = self._backdrop(self.index)
        if pix is not None and not pix.isNull():
            p.setOpacity(self._fade if self._previous is not None else 1.0)
            draw_cover(p, rect, pix)
            p.setOpacity(1.0)

        clear = QColor(bg)
        clear.setAlpha(0)
        left = QLinearGradient(0, 0, rect.width() * 0.62, 0)
        left.setColorAt(0.0, QColor(15, 17, 21, 205))
        left.setColorAt(0.55, QColor(15, 17, 21, 115))
        left.setColorAt(1.0, clear)
        p.fillRect(rect, left)
        # The text is white: in the light theme the picture fades below it only.
        top = 0.55 if bg.lightness() < 128 else 0.88
        bottom = QLinearGradient(0, rect.height() * top, 0, rect.height())
        bottom.setColorAt(0.0, clear)
        bottom.setColorAt(1.0, bg)
        p.fillRect(rect, bottom)

        if len(self.items) > 1:
            p.setPen(Qt.PenStyle.NoPen)
            for i, r in enumerate(self._dot_rects()):
                on = i == self.index
                p.setBrush(QColor(theme.DARK.text) if on else QColor(255, 255, 255, 90))
                p.drawEllipse(r.center(), DOT / 2, DOT / 2)
