"""The pieces the style popup's rows are made of."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QSlider, QWidget

from snipux.design import tokens
from snipux.rail import RailButton, icons, style
from snipux.shapes.fonts import text_font

_SWATCH = 24        # an 18px dot and the room its ring needs
_SLIDER_MIN_W = 130


class Swatch(QAbstractButton):
    """One ink colour, ringed in itself while chosen."""

    def __init__(self, colour: str, name: str, parent=None):
        super().__init__(parent)
        self.colour = colour.lower()
        self.selected = False
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setFixedSize(_SWATCH, _SWATCH)

    def set_selected(self, selected: bool) -> None:
        self.selected = selected
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre = QRectF(self.rect()).center()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.colour))
        radius = 8 if self.selected else 9
        painter.drawEllipse(centre, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.selected:
            painter.setPen(QPen(QColor(self.colour), 1.5))
            painter.drawEllipse(centre, 11, 11)
        else:
            painter.setPen(QPen(QColor(255, 255, 255, 46), 1))
            painter.drawEllipse(centre, 8.5, 8.5)
        painter.end()


class AddColour(QAbstractButton):
    """The "+" that opens the system's colour picker."""

    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(label)
        self.setToolTip(label)
        self.setFixedSize(_SWATCH + 4, _SWATCH)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre = QRectF(self.rect()).center()
        painter.setPen(QPen(QColor(255, 255, 255, 128 if self.underMouse() else 64), 1))
        painter.drawEllipse(centre, 10.5, 10.5)
        icons.paint(
            painter, "plus", style.colour("icon"),
            QRectF(centre.x() - 6, centre.y() - 6, 12, 12), weight=2.4,
        )
        painter.end()


class Option(RailButton):
    """One choice in a row: lit, with its content in the accent, while it is
    the one chosen. `draw(painter, rect, colour)` paints what a glyph or a
    label cannot."""

    def __init__(self, tip: str, *, icon=None, label="", draw=None, width=None, parent=None):
        self._draw = draw
        super().__init__(
            icon, tip, label=label, width=width, size=style.Metric.BUTTON_SMALL, parent=parent
        )

    def set_selected(self, selected: bool) -> None:
        self.set_on(selected)
        self.icon_colour = style.colour("accent") if selected else None
        self.update()

    def paint_content(self, painter: QPainter, rect: QRectF, colour: QColor) -> None:
        if self._draw is None:
            super().paint_content(painter, rect, colour)
        else:
            self._draw(painter, rect, colour)


def fill_glyph(opacity: float):
    def draw(painter: QPainter, rect: QRectF, colour: QColor) -> None:
        box = QRectF(0, 0, 14, 14)
        box.moveCenter(rect.center())
        fill = QColor(colour)
        fill.setAlphaF(opacity)
        painter.setPen(QPen(colour, 1.5))
        painter.setBrush(fill)
        painter.drawRoundedRect(box, 2, 2)

    return draw


def dash_glyph(pattern: tuple[int, ...]):
    def draw(painter: QPainter, rect: QRectF, colour: QColor) -> None:
        pen = QPen(colour, 2)
        if pattern:
            on, off = pattern
            # Qt counts a pattern in pen widths.
            pen.setDashPattern([on / 3, off / 3])
        painter.setPen(pen)
        y = rect.center().y()
        painter.drawLine(QPointF(rect.left() + 6, y), QPointF(rect.right() - 6, y))

    return draw


def font_glyph(kind: str):
    def draw(painter: QPainter, rect: QRectF, colour: QColor) -> None:
        painter.setFont(text_font(kind, 17 if kind == "hand" else 14, bold=True))
        painter.setPen(colour)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Aa")

    return draw


def box_glyph(painter: QPainter, rect: QRectF, colour: QColor) -> None:
    box = QRectF(0, 0, 16, 13)
    box.moveCenter(rect.center())
    fill = QColor(colour)
    fill.setAlphaF(0.25)
    painter.setPen(QPen(colour, 1.4))
    painter.setBrush(fill)
    painter.drawRoundedRect(box, 3, 3)
    painter.setFont(style.font(10, 700))
    painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "A")


def strength_glyph(step: int):
    """Light, Medium and Strong as a square that grows and darkens."""

    def draw(painter: QPainter, rect: QRectF, colour: QColor) -> None:
        side = 6 + step * 4
        box = QRectF(0, 0, side, side)
        box.moveCenter(rect.center())
        fill = QColor(colour)
        fill.setAlphaF(min(1.0, 0.45 + step * 0.25))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(box, 3, 3)

    return draw


class StrokePreview(QWidget):
    """A short curve in the colour and thickness the next mark will have."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(34, 24)
        self._colour, self._width = style.INK_COLOURS[0][0], 4

    def set_stroke(self, colour: str, width: int) -> None:
        self._colour, self._width = colour, width
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = QColor(self._colour)
        # Black ink on the black menu would not show at all.
        if colour.lightness() < 40:
            colour = QColor("#6b7280")
        pen = QPen(colour, min(self._width, 14))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        path = QPainterPath(QPointF(4, 17))
        path.cubicTo(QPointF(11, 4), QPointF(21, 22), QPointF(30, 7))
        painter.drawPath(path)
        painter.end()


def slider(bounds: tuple[int, int], parent: QWidget) -> QSlider:
    """Never focused: a focused slider would keep the keys from the window."""
    result = QSlider(Qt.Orientation.Horizontal, parent)
    result.setRange(*bounds)
    result.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    result.setCursor(Qt.CursorShape.PointingHandCursor)
    result.setMinimumWidth(_SLIDER_MIN_W)
    accent = tokens.Color.ACCENT
    track = style.colour("option_on").name()
    result.setStyleSheet(
        "QSlider { background: transparent; min-height: 18px; }"
        f" QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {track}; }}"
        f" QSlider::sub-page:horizontal {{ border-radius: 2px; background: {accent}; }}"
        " QSlider::handle:horizontal { width: 14px; margin: -5px 0; border-radius: 7px;"
        f" background: {accent}; }}"
    )
    return result
