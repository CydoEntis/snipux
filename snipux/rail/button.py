"""The button every rail and bar of the redesign is made of."""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractAnimation,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QWidget

from . import icons, motion, style, tooltip

_TONES = {
    "go": ("accent", "accent_hover", "accent_ink"),
    "stop": ("stop", "stop_hover", "on_stop"),
}
_PAD_H = 10             # round a label
_PART_GAP = 7           # between a glyph, its label and its chevron
_CHEVRON = 12
_DIVIDER_INSET = 8


class RailButton(QAbstractButton):
    """An icon button, 34px square unless it has a label or a chevron.

    `menu` puts the small corner triangle on it, for a button with options.
    `chevron`, "up" or "down", draws an arrow that turns over while open;
    "right", a split button's, points right and turns to point up or down
    at its menu while that is open (`set_open`'s `side`).
    `tone` is "plain", "go" (the accent fill) or "stop" (red). `corners` is
    which side is rounded, for the two halves of a split button: "all",
    "left" or "right"; the right half draws the line between them.

    On, or with its menu up, a plain button shows its glyph in the accent.

    The tooltip is the design's own (`tooltip`), never Qt's.
    """

    rightClicked = Signal()
    hoverChanged = Signal(bool)

    def __init__(
        self,
        icon: str | None = None,
        tip: str = "",
        key: str = "",
        *,
        menu: bool = False,
        tone: str = "plain",
        label: str = "",
        chevron: str | None = None,
        size: int = style.Metric.BUTTON,
        width: int | None = None,
        corners: str = "all",
        icon_size: int = style.Metric.ICON,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._icon = icon
        self._has_menu = menu
        self._tone = tone
        self._label = label
        self._chevron = chevron
        self._size = size
        self._width = width
        self._corners = corners
        self._icon_size = icon_size
        self._off = False
        self.badge = ""
        self._on = False
        self._open = False
        self._menu_side = "up"
        self._hover = 0.0
        self.icon_colour: QColor | None = None
        # On a row whose highlight glides from button to button (`pill`):
        # it paints no ground of its own for being on, and is lit in white.
        self.glides = False
        self.tip_text, self.tip_key = tip, key
        self.setAccessibleName(tip or label)
        self._fade = _animation(self, style.Metric.HOVER_MS, self._set_hover)
        self._turn = _animation(self, style.Metric.CHEVRON_MS, lambda _value: self.update())
        self._refit()

    # -- what it shows -----------------------------------------------------

    @property
    def icon_name(self) -> str | None:
        return self._icon

    @property
    def label(self) -> str:
        return self._label

    @property
    def is_on(self) -> bool:
        return self._on

    @property
    def is_open(self) -> bool:
        return self._open

    @property
    def has_menu(self) -> bool:
        return self._has_menu

    @property
    def is_off(self) -> bool:
        return self._off

    def set_off(self, off: bool) -> None:
        """A device that is off: its glyph is greyed, and still pressed."""
        self._off = bool(off)
        self.update()

    def set_badge(self, text: str) -> None:
        """A few characters in a dot at the top right, or "" for none."""
        self.badge = text
        self.update()

    def set_icon(self, icon: str | None, colour: QColor | None = None) -> None:
        self._icon, self.icon_colour = icon, colour
        self.update()

    def set_label(self, label: str) -> None:
        self._label = label
        self._refit()

    def set_tip(self, tip: str, key: str = "") -> None:
        self.tip_text, self.tip_key = tip, key
        self.setAccessibleName(tip or self._label)
        tooltip.refresh(self)

    def set_on(self, on: bool) -> None:
        self._on = bool(on)
        self.update()

    def set_open(self, open_: bool, side: str | None = None) -> None:
        """Whether its menu is up, and on which `side` of it ("up" or
        "down") it opened. `MenuHost` calls this."""
        if side is not None:
            self._menu_side = side
        if bool(open_) == self._open:
            return
        self._open = bool(open_)
        motion.run(self._turn, 0.0 if open_ else 1.0, 1.0 if open_ else 0.0)
        if open_:
            tooltip.hide(self)
        self.update()

    def sizeHint(self) -> QSize:
        if self._width is not None:
            return QSize(self._width, self._size)
        if not self._label:
            return QSize(self._size, self._size)
        wide = QFontMetricsF(self._label_font()).horizontalAdvance(self._label)
        if self._icon:
            wide += self._icon_size + _PART_GAP
        if self._chevron:
            wide += _CHEVRON + _PART_GAP
        return QSize(max(self._size, round(wide) + 2 * _PAD_H), self._size)

    def _refit(self) -> None:
        self.setFixedSize(self.sizeHint())
        self.update()

    # -- events ------------------------------------------------------------

    def enterEvent(self, event) -> None:
        motion.run(self._fade, self._hover, 1.0)
        tooltip.schedule(self)
        self.hoverChanged.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        motion.run(self._fade, self._hover, 0.0)
        tooltip.hide(self)
        self.hoverChanged.emit(False)
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:
        tooltip.hide(self)
        self._hover = 0.0
        super().hideEvent(event)

    def mousePressEvent(self, event) -> None:
        tooltip.hide(self)
        if event.button() == Qt.MouseButton.RightButton:
            self.rightClicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)
        event.accept()

    def _set_hover(self, value: float) -> None:
        self._hover = value
        self.update()

    # -- painting ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(style.Metric.DISABLED_OPACITY)
        self._paint_ground(painter)
        self.paint_content(painter, QRectF(self.rect()), self.content_colour())
        if self._tone in _TONES and self._corners == "right":
            self._paint_divider(painter)
        if self._has_menu:
            self._paint_triangle(painter)
        if self.badge:
            self._paint_badge(painter)
        painter.end()

    def content_colour(self) -> QColor:
        if self.icon_colour is not None:
            return self.icon_colour
        if self._tone in _TONES:
            return style.colour(_TONES[self._tone][2])
        if self.isEnabled() and self._on and self.glides:
            return style.colour("icon_hover")
        if self.isEnabled() and (self._on or self._open):
            return style.colour("accent")
        if self.isEnabled() and self._hover > 0.5:
            return style.colour("icon_hover")
        return style.colour("off" if self._off else "icon")

    def paint_content(self, painter: QPainter, rect: QRectF, colour: QColor) -> None:
        """The glyph, the label and the chevron, centred. A subclass with
        something else to show overrides this."""
        parts = []
        if self._icon:
            side = self._icon_size
            parts.append((side, lambda x: icons.paint(
                painter, self._icon, colour,
                QRectF(x, rect.center().y() - side / 2, side, side),
            )))
        if self._label:
            width = QFontMetricsF(self._label_font()).horizontalAdvance(self._label)
            parts.append((width, lambda x: self._paint_label(painter, rect, x, width, colour)))
        if self._chevron:
            parts.append((_CHEVRON, lambda x: self._paint_chevron(painter, rect, x, colour)))
        total = sum(width for width, _paint in parts) + _PART_GAP * max(0, len(parts) - 1)
        x = rect.center().x() - total / 2
        for width, paint_part in parts:
            paint_part(x)
            x += width + _PART_GAP

    def _label_font(self):
        return style.font(13, 600 if self._tone in _TONES else 500)

    def _paint_label(self, painter, rect: QRectF, x: float, width: float, colour) -> None:
        painter.setFont(self._label_font())
        painter.setPen(colour)
        painter.drawText(
            QRectF(x, rect.top(), width + 1, rect.height()),
            Qt.AlignmentFlag.AlignVCenter, self._label,
        )

    def _paint_chevron(self, painter, rect: QRectF, x: float, colour) -> None:
        running = self._turn.state() == QAbstractAnimation.State.Running
        turned = self._turn.currentValue() if running else float(self._open)
        painter.save()
        painter.translate(x + _CHEVRON / 2, rect.center().y())
        path = QPainterPath()
        if self._chevron == "right":
            painter.rotate(turned * (-90 if self._menu_side == "up" else 90))
            path.moveTo(QPointF(-1.75, -3.5))
            path.lineTo(QPointF(1.75, 0))
            path.lineTo(QPointF(-1.75, 3.5))
        else:
            painter.rotate(180 * turned)
            point = -1.75 if self._chevron == "up" else 1.75
            path.moveTo(QPointF(-3.5, -point))
            path.lineTo(QPointF(0, point))
            path.lineTo(QPointF(3.5, -point))
        if self._tone == "plain":
            colour = style.colour("chevron")
        pen = QPen(colour, 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.restore()

    def _paint_ground(self, painter: QPainter) -> None:
        if self._tone in _TONES:
            base, hover = (style.colour(name) for name in _TONES[self._tone][:2])
            fill = _mixed(base, hover, 1.0 if self._open else self._hover)
        elif (self._on and not self.glides) or self._open:
            fill = style.colour("button_on")
        else:
            fill = style.colour("button_hover")
            fill.setAlphaF(self._hover if self.isEnabled() else 0.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawPath(self._ground_path())

    def _ground_path(self) -> QPainterPath:
        toned = self._tone in _TONES
        radius = style.Metric.PILL_RADIUS if toned else style.Metric.BUTTON_RADIUS
        rect = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        if self._corners == "all":
            return path
        square = QRectF(rect)
        if self._corners == "left":
            square.setLeft(rect.right() - radius)
        else:
            square.setRight(rect.left() + radius)
        flat = QPainterPath()
        flat.addRect(square)
        return path.united(flat)

    def _paint_divider(self, painter: QPainter) -> None:
        line = style.colour("accent_ink")
        line.setAlphaF(0.25)
        painter.fillRect(QRectF(0, _DIVIDER_INSET, 1, self.height() - 2 * _DIVIDER_INSET), line)

    def _paint_triangle(self, painter: QPainter) -> None:
        fill = QColor(self.content_colour())
        lit = self._on or self._open or self._hover > 0.5
        fill.setAlphaF(0.9 if lit else 0.45)
        leg, inset = style.Metric.TRIANGLE, style.Metric.TRIANGLE_INSET
        right, bottom = self.width() - inset, self.height() - inset
        path = QPainterPath()
        path.moveTo(right, bottom - leg)
        path.lineTo(right, bottom)
        path.lineTo(right - leg, bottom)
        path.closeSubpath()
        painter.fillPath(path, fill)

    def _paint_badge(self, painter: QPainter) -> None:
        font = style.font(9, 700)
        wide = max(13.0, QFontMetricsF(font).horizontalAdvance(self.badge) + 6)
        dot = QRectF(self.width() - 3 - wide, 3, wide, 13)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(style.colour("accent"))
        painter.drawRoundedRect(dot, 6.5, 6.5)
        painter.setFont(font)
        painter.setPen(style.colour("accent_ink"))
        painter.drawText(dot, Qt.AlignmentFlag.AlignCenter, self.badge)


def _animation(owner: QAbstractButton, ms: int, on_value) -> QVariantAnimation:
    animation = QVariantAnimation(owner)
    animation.setDuration(ms)
    animation.valueChanged.connect(on_value)
    return animation


def _mixed(a: QColor, b: QColor, share: float) -> QColor:
    return QColor.fromRgbF(
        *(x + (y - x) * share for x, y in zip(a.getRgbF(), b.getRgbF()))
    )
