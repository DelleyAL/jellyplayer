"""Poster grids and rows: one model / delegate / view trio used everywhere.

Images are requested lazily when a card is painted, so a library of thousands of items
never blocks the UI; the model repaints a card when its image arrives.
"""

from __future__ import annotations

import math
import time
import zlib
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import (
    QAbstractListModel,
    QEasingCurve,
    QEvent,
    QModelIndex,
    QPersistentModelIndex,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from jellyplayer.api import JellyfinError
from jellyplayer.ui import theme
from jellyplayer.ui.images import ImageCache, ImageRef, poster_ref, thumb_ref
from jellyplayer.ui.labels import (
    card_subtitle,
    card_title,
    clock_label,
    is_favorite,
    is_played,
    position_fraction,
    progress,
    rating_badge,
    unplayed_count,
)

Item = dict[str, Any]
ITEM_ROLE = Qt.ItemDataRole.UserRole + 1
PAGE_SIZE = 120
GAP = 14
PAD = 4
TEXT_H = 44
RADIUS = 12.0
HOVER_GROWTH = 0.035  # a hovered card's image grows by 3.5 %
HOVER_MS = 140
IMAGE_FADE_MS = 220  # an image that arrives from the network fades in
FRAME_MS = 16


@dataclass(frozen=True)
class CardKind:
    name: str
    image_w: int
    image_h: int

    @property
    def size(self) -> QSize:
        return QSize(self.image_w + 2 * PAD, self.image_h + TEXT_H + 2 * PAD)

    def ref(self, item: Item) -> ImageRef | None:
        # Ask for 2x the logical size: sharp on high-DPI screens.
        if self.name == "poster":
            return poster_ref(item, self.image_h * 2)
        if self.name == "person":
            tag = item.get("PrimaryImageTag")
            if not tag:
                return None
            return ImageRef(item["Id"], "Primary", tag, max_height=self.image_h * 2)
        return thumb_ref(item, self.image_w * 2)


POSTER = CardKind("poster", 150, 225)
THUMB = CardKind("thumb", 256, 144)
PERSON = CardKind("person", 110, 110)  # round photo, name, role


class ItemsModel(QAbstractListModel):
    def __init__(
        self, images: ImageCache, kind: CardKind, context: str = "default", parent: Any = None
    ) -> None:
        super().__init__(parent)
        self.images = images
        self.kind = kind
        self.context = context
        self._items: list[Item] = []
        self._refs: list[ImageRef | None] = []
        self._rows_by_key: dict[str, list[int]] = {}
        self._arrived: dict[str, float] = {}  # image key -> time it arrived (fade-in)
        images.loaded.connect(self._on_image_loaded)

    # -- content ----------------------------------------------------------------------

    @property
    def items(self) -> list[Item]:
        return list(self._items)

    def _index_refs(self, start: int) -> None:
        for row in range(start, len(self._items)):
            ref = self.kind.ref(self._items[row])
            self._refs.append(ref)
            if ref is not None:
                self._rows_by_key.setdefault(ref.key, []).append(row)

    def set_items(self, items: list[Item]) -> None:
        self.beginResetModel()
        self._items = list(items)
        self._refs = []
        self._rows_by_key = {}
        self._index_refs(0)
        self.endResetModel()

    def append_items(self, items: list[Item]) -> None:
        if not items:
            return
        start = len(self._items)
        self.beginInsertRows(QModelIndex(), start, start + len(items) - 1)
        self._items.extend(items)
        self._index_refs(start)
        self.endInsertRows()

    def clear(self) -> None:
        self.set_items([])

    def update_item(self, item: Item) -> bool:
        """Replace the item(s) with the same Id (fresh user data); True if found."""
        found = False
        for row, old in enumerate(self._items):
            if old.get("Id") == item.get("Id"):
                merged = dict(old)
                merged.update(item)
                self._items[row] = merged
                idx = self.index(row)
                self.dataChanged.emit(idx, idx)
                found = True
        return found

    # -- Qt model API -------------------------------------------------------------------

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = 0) -> Any:
        if not index.isValid() or index.row() >= len(self._items):
            return None
        item = self._items[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return card_title(item, self.context)
        if role == Qt.ItemDataRole.ToolTipRole:
            sub = card_subtitle(item, self.context)
            title = card_title(item, self.context)
            return f"{title}\n{sub}" if sub else title
        if role == ITEM_ROLE:
            return item
        return None

    def pixmap(self, row: int) -> QPixmap | None:
        if 0 <= row < len(self._refs):
            return self.images.get(self._refs[row])
        return None

    def image_opacity(self, row: int, now: float | None = None) -> float:
        """1.0, or less while an image that just arrived fades in."""
        if not 0 <= row < len(self._refs) or self._refs[row] is None:
            return 1.0
        arrived = self._arrived.get(self._refs[row].key)  # type: ignore[union-attr]
        if arrived is None:
            return 1.0
        now = time.monotonic() if now is None else now
        t = (now - arrived) * 1000 / IMAGE_FADE_MS
        if t >= 1.0:
            del self._arrived[self._refs[row].key]  # type: ignore[union-attr]
            return 1.0
        return max(0.0, t)

    @property
    def fading(self) -> bool:
        return bool(self._arrived)

    def _on_image_loaded(self, key: str) -> None:
        if key in self._rows_by_key:
            self._arrived[key] = time.monotonic()
        for row in self._rows_by_key.get(key, []):
            idx = self.index(row)
            self.dataChanged.emit(idx, idx, [Qt.ItemDataRole.DecorationRole])


# -- painting ---------------------------------------------------------------------------


def draw_cover(painter: QPainter, target: QRectF, pix: QPixmap) -> None:
    """Draw `pix` filling `target`, cropped to its aspect ratio (centered)."""
    sw, sh = pix.width(), pix.height()
    if sw <= 0 or sh <= 0:
        return
    ratio = target.width() / target.height()
    if sw / sh > ratio:
        w = sh * ratio
        src = QRectF((sw - w) / 2, 0, w, sh)
    else:
        h = sw / ratio
        src = QRectF(0, (sh - h) / 2, sw, h)
    painter.drawPixmap(target, pix, src)


def placeholder_color(text: str) -> QColor:
    hue = zlib.crc32(text.encode("utf-8")) % 360
    return QColor.fromHsl(hue, 60, 46)


def draw_placeholder(painter: QPainter, target: QRectF, title: str) -> None:
    base = placeholder_color(title)
    grad = QLinearGradient(target.topLeft(), target.bottomRight())
    grad.setColorAt(0, base.darker(170))
    grad.setColorAt(1, base.darker(320))
    painter.fillRect(target, grad)
    painter.setPen(QColor(255, 255, 255, 190))
    font = QFont(painter.font())
    font.setPointSizeF(11)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(
        target.adjusted(12, 12, -12, -12),
        int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap),
        title,
    )


def draw_check_badge(painter: QPainter, center: QPointF) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, 170))
    painter.drawEllipse(center, 11, 11)
    pen = QPen(QColor("white"), 2.2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    path = QPainterPath(center + QPointF(-5, 0.5))
    path.lineTo(center + QPointF(-1.5, 4))
    path.lineTo(center + QPointF(5, -3.5))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)


def draw_count_badge(painter: QPainter, top_right: QPointF, count: int) -> None:
    text = str(count) if count < 100 else "99+"
    font = QFont(painter.font())
    font.setPointSizeF(9)
    font.setBold(True)
    painter.setFont(font)
    w = max(22, QFontMetrics(font).horizontalAdvance(text) + 12)
    rect = QRectF(top_right.x() - w, top_right.y(), w, 22)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, 170))
    painter.drawRoundedRect(rect, 11, 11)
    painter.setPen(QColor("white"))
    painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)


def _small_bold(painter: QPainter, size: float = 9) -> None:
    font = QFont(painter.font())
    font.setPointSizeF(size)
    font.setBold(True)
    painter.setFont(font)


def draw_rating(painter: QPainter, img: QRectF, text: str) -> None:
    """Rating in the bottom right corner of a poster (the caller clips the corner)."""
    _small_bold(painter)
    w = QFontMetrics(painter.font()).horizontalAdvance(text) + 14
    rect = QRectF(img.right() - w, img.bottom() - 21, w + RADIUS, 21 + RADIUS)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, 165))
    painter.drawRoundedRect(rect, 8, 8)
    painter.setPen(QColor("white"))
    painter.drawText(QRectF(rect.left(), rect.top(), w, 21),
                     int(Qt.AlignmentFlag.AlignCenter), text)


def draw_heart(painter: QPainter, top_left: QPointF) -> None:
    """Mark of the titles in « Ma liste »."""
    path = QPainterPath(QPointF(8, 14))
    path.cubicTo(-3, 6, 3, -2, 8, 4)
    path.cubicTo(13, -2, 19, 6, 8, 14)
    painter.setPen(QPen(QColor(0, 0, 0, 120), 1))
    painter.setBrush(QColor("white"))
    painter.drawPath(path.translated(top_left))


def draw_play_ring(painter: QPainter, center: QPointF) -> None:
    painter.setPen(QPen(QColor("white"), 2.2))
    painter.setBrush(QColor(0, 0, 0, 90))
    painter.drawEllipse(center, 21, 21)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("white"))
    triangle = QPainterPath(center + QPointF(-5.5, -9))
    triangle.lineTo(center + QPointF(9.5, 0))
    triangle.lineTo(center + QPointF(-5.5, 9))
    painter.drawPath(triangle)


def draw_progress(painter: QPainter, img: QRectF, fraction: float, clock: str) -> None:
    """White bar set in from the edges, with « 05:27 / 23:49 » above it on wide cards."""
    shade = QLinearGradient(0, img.bottom() - 56, 0, img.bottom())
    shade.setColorAt(0, QColor(0, 0, 0, 0))
    shade.setColorAt(1, QColor(0, 0, 0, 170))
    painter.fillRect(QRectF(img.left(), img.bottom() - 56, img.width(), 57), shade)
    bar = QRectF(img.left() + 10, img.bottom() - 11, img.width() - 20, 4)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 90))
    painter.drawRoundedRect(bar, 2, 2)
    painter.setBrush(QColor("white"))
    painter.drawRoundedRect(QRectF(bar.left(), bar.top(), max(4.0, bar.width() * fraction), 4),
                            2, 2)
    if clock:
        _small_bold(painter)
        painter.setPen(QColor("white"))
        painter.drawText(QRectF(bar.left(), bar.top() - 21, bar.width(), 18),
                         int(Qt.AlignmentFlag.AlignRight) | int(Qt.AlignmentFlag.AlignVCenter),
                         clock)


class CardDelegate(QStyledItemDelegate):
    def __init__(self, kind: CardKind, parent: Any = None) -> None:
        super().__init__(parent)
        self.kind = kind

    def sizeHint(self, option: QStyleOptionViewItem, index: Any) -> QSize:  # noqa: N802
        return self.kind.size

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Any) -> None:
        model = index.model()
        item: Item = index.data(ITEM_ROLE) or {}
        context = getattr(model, "context", "default")
        rect: QRect = option.rect  # type: ignore[attr-defined]
        state = option.state  # type: ignore[attr-defined]
        k = self.kind
        x = rect.x() + (rect.width() - k.image_w) / 2
        img = QRectF(x, rect.y() + PAD, k.image_w, k.image_h)
        view = self.parent()
        grow = view.hover_amount(index.row()) if isinstance(view, CardView) else 0.0
        if grow > 0:
            dx, dy = k.image_w * HOVER_GROWTH * grow / 2, k.image_h * HOVER_GROWTH * grow / 2
            img = img.adjusted(-dx, -dy, dx, dy)

        painter.save()
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        clip = QPainterPath()
        round_card = k.name == "person"
        if round_card:
            clip.addEllipse(img)
        else:
            clip.addRoundedRect(img, RADIUS, RADIUS)
        painter.setClipPath(clip)
        pix = model.pixmap(index.row()) if hasattr(model, "pixmap") else None
        title = card_title(item, context)
        if pix is not None and not pix.isNull():
            opacity = model.image_opacity(index.row()) if hasattr(model, "image_opacity") else 1.0
            if opacity < 1.0:
                draw_placeholder(painter, img, title)
                painter.setOpacity(opacity)
            draw_cover(painter, img, pix)
            painter.setOpacity(1.0)
        else:
            draw_placeholder(painter, img, title)

        frac = position_fraction(item) if context == "resume" else progress(item)
        if frac > 0:
            draw_progress(painter, img, frac, clock_label(item) if k.name == "thumb" else "")
        elif k.name == "poster" and rating_badge(item):
            draw_rating(painter, img, rating_badge(item))
        painter.setClipping(False)
        if context == "resume":
            draw_play_ring(painter, img.center())
        if is_favorite(item):
            draw_heart(painter, img.topLeft() + QPointF(9, 9))

        hovered = bool(state & QStyle.StateFlag.State_MouseOver)
        focused = bool(state & QStyle.StateFlag.State_Selected) and bool(
            state & QStyle.StateFlag.State_HasFocus
        )
        if grow > 0 and not focused:
            light = QColor(255, 255, 255, int(150 * grow))
            painter.setPen(QPen(light, 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if round_card:
                painter.drawEllipse(img.adjusted(1, 1, -1, -1))
            else:
                painter.drawRoundedRect(img.adjusted(1, 1, -1, -1), RADIUS, RADIUS)
        if focused or (hovered and not isinstance(view, CardView)):
            painter.setPen(QPen(QColor(theme.TEXT), 2.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if round_card:
                painter.drawEllipse(img.adjusted(1, 1, -1, -1))
            else:
                painter.drawRoundedRect(img.adjusted(1, 1, -1, -1), RADIUS, RADIUS)

        if is_played(item):
            draw_check_badge(painter, QPointF(img.right() - 17, img.top() + 17))
        elif item.get("Type") in ("Series", "Season") and unplayed_count(item):
            draw_count_badge(painter, QPointF(img.right() - 6, img.top() + 6), unplayed_count(item))

        text_rect = QRectF(rect.x() + PAD, img.bottom() + 6, rect.width() - 2 * PAD, 18)
        font = QFont(option.font)  # type: ignore[attr-defined]
        font.setPointSizeF(max(font.pointSizeF(), 9.5))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT))
        fm = QFontMetrics(font)
        align = int(Qt.AlignmentFlag.AlignLeft) | int(Qt.AlignmentFlag.AlignVCenter)
        elided = fm.elidedText(title, Qt.TextElideMode.ElideRight, int(text_rect.width()))
        painter.drawText(text_rect, align, elided)
        sub = card_subtitle(item, context)
        if sub:
            font.setBold(False)
            font.setPointSizeF(font.pointSizeF() - 0.5)
            painter.setFont(font)
            painter.setPen(QColor(theme.MUTED))
            sub_rect = text_rect.translated(0, 19)
            painter.drawText(
                sub_rect,
                align,
                QFontMetrics(font).elidedText(
                    sub, Qt.TextElideMode.ElideRight, int(sub_rect.width())
                ),
            )
        painter.restore()


# -- views ------------------------------------------------------------------------------


class CardView(QListView):
    """Grid of cards. `horizontal=True` gives a single scrolling row (home page);
    `expanding=True` grows to show every card (no own scrollbar, inside a page)."""

    item_activated = Signal(object)
    near_end = Signal()

    def __init__(
        self,
        model: ItemsModel,
        *,
        horizontal: bool = False,
        expanding: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.horizontal = horizontal
        self.expanding = expanding
        kind = model.kind
        self.kind = kind
        self.setModel(model)
        self.setItemDelegate(CardDelegate(kind, self))
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setDragEnabled(False)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setMouseTracking(True)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.setGridSize(kind.size + QSize(GAP, GAP))
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setFlow(QListView.Flow.LeftToRight)
        if horizontal:
            self.setWrapping(False)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            # No bar: ‹ › arrows, touchpad, Shift+wheel or the keyboard.
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setFixedHeight(self.gridSize().height())
            self._make_arrows()
        else:
            self.setWrapping(True)
            self.setResizeMode(QListView.ResizeMode.Adjust)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.verticalScrollBar().setSingleStep(40)
            self.verticalScrollBar().valueChanged.connect(self._check_near_end)
            if expanding:
                self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                model.modelReset.connect(self._fit_height)
                model.rowsInserted.connect(self._fit_height)
                self._fit_height()
        self.clicked.connect(self._emit_item)
        # Hover growth (row -> 0..1) and image fade-in, animated by one timer.
        self._hover_row = -1
        self._hover: dict[int, float] = {}
        self._frame = QTimer(self)
        self._frame.setInterval(FRAME_MS)
        self._frame.timeout.connect(self._animate)
        model.dataChanged.connect(self._start_frames)
        model.modelReset.connect(self._reset_hover)

    def hover_amount(self, row: int) -> float:
        return self._hover.get(row, 0.0)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        index = self.indexAt(event.position().toPoint())
        self._set_hover_row(index.row() if index.isValid() else -1)
        super().mouseMoveEvent(event)

    def _set_hover_row(self, row: int) -> None:
        if row != self._hover_row:
            self._hover_row = row
            self._start_frames()

    def _reset_hover(self) -> None:
        self._hover_row = -1
        self._hover.clear()

    def _start_frames(self, *_: Any) -> None:
        if not self._frame.isActive():
            self._frame.start()

    def _animate(self) -> None:
        step = FRAME_MS / HOVER_MS
        rows = set(self._hover) | ({self._hover_row} if self._hover_row >= 0 else set())
        for row in rows:
            target = 1.0 if row == self._hover_row else 0.0
            value = self._hover.get(row, 0.0)
            value = min(target, value + step) if target > value else max(target, value - step)
            if value <= 0.0:
                self._hover.pop(row, None)
            else:
                self._hover[row] = value
        model = self.model()
        settled = all(
            v == (1.0 if r == self._hover_row else 0.0) for r, v in self._hover.items()
        ) and (self._hover_row < 0 or self._hover.get(self._hover_row) == 1.0)
        self.viewport().update()
        if settled and not getattr(model, "fading", False):
            self._frame.stop()

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._set_hover_row(-1)
        super().leaveEvent(event)

    def _emit_item(self, index: QModelIndex) -> None:
        item = index.data(ITEM_ROLE)
        if item:
            self.item_activated.emit(item)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentIndex().isValid():
            self._emit_item(self.currentIndex())
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        """Right click: the menu is made by the first parent that knows how (the shell)."""
        item = self.indexAt(event.pos()).data(ITEM_ROLE)
        parent = self.parentWidget()
        while item and parent is not None:
            show = getattr(parent, "show_item_menu", None)
            if show is not None:
                show(item, event.globalPos())
                return
            parent = parent.parentWidget()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        if self.horizontal:
            # The vertical wheel always scrolls the page; a row only scrolls sideways with
            # a horizontal wheel / touchpad swipe, Shift+wheel or its ‹ › arrows.
            dx = event.angleDelta().x()
            if dx == 0 and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                dx = event.angleDelta().y()
            if dx == 0:
                event.ignore()
                return
            bar = self.horizontalScrollBar()
            self._scroll_anim.stop()
            bar.setValue(bar.value() - dx)
            event.accept()
            return
        if self.expanding:
            event.ignore()
            return
        super().wheelEvent(event)

    # -- row arrows (horizontal rows only) ---------------------------------------------

    def _make_arrows(self) -> None:
        self._scroll_anim = QPropertyAnimation(self.horizontalScrollBar(), b"value", self)
        self._scroll_anim.setDuration(350)
        self._scroll_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.arrow_left = QToolButton(self)
        self.arrow_right = QToolButton(self)
        for button, text, step in ((self.arrow_left, "‹", -1), (self.arrow_right, "›", 1)):
            button.setObjectName("RowArrow")
            button.setText(text)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _c=False, s=step: self.scroll_page(s))
            button.hide()
        self.horizontalScrollBar().valueChanged.connect(self._update_arrows)
        self.horizontalScrollBar().rangeChanged.connect(self._update_arrows)

    def scroll_page(self, direction: int) -> None:
        """Scroll a row by ~one screen of cards to the left (-1) or right (1)."""
        bar = self.horizontalScrollBar()
        step = self.gridSize().width()
        page = max(step, (self.viewport().width() // step - 1) * step)
        running = self._scroll_anim.state() == QPropertyAnimation.State.Running
        start = int(self._scroll_anim.endValue()) if running else bar.value()
        target = max(bar.minimum(), min(bar.maximum(), start + direction * page))
        self._scroll_anim.stop()
        self._scroll_anim.setStartValue(bar.value())
        self._scroll_anim.setEndValue(target)
        self._scroll_anim.start()

    def _place_arrows(self) -> None:
        h = self.kind.image_h + 2 * PAD
        w = 40
        self.arrow_left.setGeometry(0, PAD, w, h)
        self.arrow_right.setGeometry(self.viewport().width() - w, PAD, w, h)

    def _update_arrows(self, *_: Any) -> None:
        bar = self.horizontalScrollBar()
        hovered = self.underMouse()
        self.arrow_left.setVisible(hovered and bar.value() > bar.minimum())
        self.arrow_right.setVisible(hovered and bar.value() < bar.maximum())

    def event(self, e: QEvent) -> bool:
        if self.horizontal and e.type() in (QEvent.Type.Enter, QEvent.Type.Leave):
            QTimer.singleShot(0, self._update_arrows)
        return super().event(e)

    def _check_near_end(self, value: int) -> None:
        bar = self.verticalScrollBar()
        if bar.maximum() > 0 and value >= bar.maximum() - 2 * self.gridSize().height():
            self.near_end.emit()

    def columns(self) -> int:
        return max(1, self.viewport().width() // self.gridSize().width())

    def _fit_height(self, *_: Any) -> None:
        rows = math.ceil(self.model().rowCount() / self.columns()) if self.model() else 0
        self.setFixedHeight(max(1, rows) * self.gridSize().height() + 8)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.expanding:
            self._fit_height()
        if self.horizontal:
            self._place_arrows()
            self._update_arrows()


# -- library / search page --------------------------------------------------------------

SORTS: list[tuple[str, list[str], str]] = [
    ("Nom", ["SortName"], "Ascending"),
    ("Date d'ajout", ["DateCreated", "SortName"], "Descending"),
    ("Année", ["ProductionYear", "SortName"], "Descending"),
    ("Note", ["CommunityRating", "SortName"], "Descending"),
]


# Seen / not seen choice: label, Jellyfin filters.
FILTERS: list[tuple[str, list[str]]] = [
    ("Tous", []),
    ("Non vus", ["IsUnplayed"]),
    ("Vus", ["IsPlayed"]),
    ("En cours", ["IsResumable"]),
]


def library_query(view: Item) -> dict[str, Any]:
    """Item query showing a library's content (movies, series, or plain folders)."""
    ctype = view.get("CollectionType")
    if ctype == "movies":
        return {"include_item_types": ["Movie"], "recursive": True}
    if ctype == "tvshows":
        return {"include_item_types": ["Series"], "recursive": True}
    return {}


class GridPage(QWidget):
    """Poster grid of a library, a folder or search results, with filter and sort."""

    item_activated = Signal(object)

    def __init__(
        self,
        session: Any,
        title: str,
        *,
        parent_id: str | None = None,
        include_item_types: list[str] | None = None,
        recursive: bool | None = None,
        search_term: str | None = None,
        genres: list[str] | None = None,
        person_ids: list[str] | None = None,
        filters: list[str] | None = None,
        show_tools: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self.parent_id = parent_id
        self.genres = genres
        self.person_ids = person_ids
        self.filters = filters or []
        self.include_item_types = include_item_types
        self.recursive = recursive
        self.search_term = search_term
        self._generation = 0
        self._loading = False
        self._total: int | None = None
        self._sort_index = 0
        self._descending = SORTS[0][2] == "Descending"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 16, 0)
        layout.setSpacing(12)

        header = QHBoxLayout()
        self.title_label = QLabel(title)
        self.title_label.setObjectName("PageTitle")
        self.count_label = QLabel("")
        self.count_label.setObjectName("Muted")
        header.addWidget(self.title_label)
        header.addSpacing(10)
        header.addWidget(self.count_label, 0, Qt.AlignmentFlag.AlignBottom)
        header.addStretch(1)

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filtrer…")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setFixedWidth(220)
        self.seen_combo = QComboBox()
        for label, _filters in FILTERS:
            self.seen_combo.addItem(label)
        self.sort_combo = QComboBox()
        for label, _, _ in SORTS:
            self.sort_combo.addItem(label)
        self.order_button = QToolButton()
        self.order_button.setToolTip("Inverser l'ordre")
        self._update_order_button()
        if show_tools:
            header.addWidget(self.filter_edit)
            header.addWidget(self.seen_combo)
            header.addWidget(self.sort_combo)
            header.addWidget(self.order_button)
        else:
            for w in (self.filter_edit, self.seen_combo, self.sort_combo, self.order_button):
                w.hide()
        layout.addLayout(header)

        self.status = QLabel("Chargement…")
        self.status.setObjectName("Status")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.status)

        self.model = ItemsModel(session.images, POSTER, parent=self)
        self.view = CardView(self.model)
        self.view.item_activated.connect(self.item_activated)
        self.view.near_end.connect(self._fetch_more)
        layout.addWidget(self.view, 1)

        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(300)
        self._filter_timer.timeout.connect(self.reload)
        self.filter_edit.textChanged.connect(lambda _t: self._filter_timer.start())
        self.seen_combo.currentIndexChanged.connect(lambda _i: self.reload())
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        self.order_button.clicked.connect(self._toggle_order)

        self.reload()

    # -- query ------------------------------------------------------------------------

    def _on_sort_changed(self, index: int) -> None:
        self._sort_index = index
        self._descending = SORTS[index][2] == "Descending"
        self._update_order_button()
        self.reload()

    def _toggle_order(self) -> None:
        self._descending = not self._descending
        self._update_order_button()
        self.reload()

    def _update_order_button(self) -> None:
        self.order_button.setText("↓" if self._descending else "↑")

    def _query(self, start: int) -> dict[str, Any]:
        term = self.search_term or self.filter_edit.text().strip() or None
        return {
            "parent_id": self.parent_id,
            "recursive": True if term and self.parent_id else self.recursive,
            "include_item_types": self.include_item_types,
            "sort_by": SORTS[self._sort_index][1],
            "sort_order": "Descending" if self._descending else "Ascending",
            "search_term": term,
            "start_index": start,
            "limit": PAGE_SIZE,
            "genres": self.genres,
            "person_ids": self.person_ids,
            "filters": (self.filters + FILTERS[self.seen_combo.currentIndex()][1]) or None,
        }

    def reload(self) -> None:
        self._generation += 1
        self._loading = False
        self._total = None
        self.model.clear()
        self._set_status("Chargement…")
        self._fetch_more()

    def _fetch_more(self) -> None:
        loaded = self.model.rowCount()
        if self._loading or (self._total is not None and loaded >= self._total):
            return
        self._loading = True
        gen = self._generation
        query = self._query(loaded)
        client = self.session.client
        self.session.run(
            lambda: client.items(**query),
            lambda result: self._on_page(gen, result),
            lambda exc: self._on_error(gen, exc),
            owner=self,
        )

    def _on_page(self, gen: int, result: dict[str, Any]) -> None:
        if gen != self._generation:
            return
        self._loading = False
        items = result.get("Items") or []
        self._total = int(result.get("TotalRecordCount", len(items)))
        if not items:
            self._total = self.model.rowCount()
        self.model.append_items(items)
        n = self._total
        self.count_label.setText(f"{n} élément{'s' if n > 1 else ''}")
        if self.model.rowCount() == 0:
            self._set_status("Aucun résultat." if self._query(0)["search_term"] else "Vide.")
        else:
            self._set_status(None)
            # A page may not fill a large window: keep loading until it scrolls.
            QTimer.singleShot(0, self._fill_viewport)

    def _fill_viewport(self) -> None:
        bar = self.view.verticalScrollBar()
        if bar.maximum() == 0 or bar.value() >= bar.maximum() - 2 * self.view.gridSize().height():
            self._fetch_more()

    def _set_status(self, text: str | None, *, error: bool = False) -> None:
        if text is None:
            self.status.hide()
            return
        self.status.setText(text)
        self.status.setObjectName("Error" if error else "Status")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.show()

    def _on_error(self, gen: int, exc: Exception) -> None:
        if gen != self._generation:
            return
        self._loading = False
        msg = str(exc) if isinstance(exc, JellyfinError) else f"Erreur : {exc}"
        self._set_status(msg, error=True)

    def refresh(self, item_id: str | None = None) -> None:
        """Update one item's user data (played / progress) without reloading the grid."""
        if item_id and "IsFavorite" in self.filters:  # a title joined or left the list
            self.reload()
            return
        if not item_id:
            return
        if not any(it.get("Id") == item_id for it in self.model.items):
            return
        client = self.session.client
        self.session.run(lambda: client.item(item_id), self.model.update_item, owner=self)
