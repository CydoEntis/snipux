"""One of the transport bar's buttons."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ... import design
from ...design import tokens
from ...winchrome import ui_font
from ...annotate.colours import rgba

_M = tokens.PlayerMetric
_C = tokens.PlayerColor

_LEFT_MIDDLE = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


class BarButton(QWidget):
    """A 28px control in the transport row.

    `tone` is the whole state model -- "idle", "bare" (no ground until
    hovered), "outlined" (Effects, so that it reads as a button), "accent"
    (on) or "danger" (muted).
    """

    clicked = Signal()

    def __init__(
        self,
        glyph: str | None,
        *,
        text: str = "",
        tone: str = "idle",
        rotate: int = 0,
        caret: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._glyph = glyph
        self._text = text
        self._tone = tone
        self._rotate = rotate
        self._caret = caret
        self._hover = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedHeight(_M.BTN)
        self.setFixedWidth(self._natural_width())

    def _natural_width(self) -> int:
        if not self._text:
            return _M.BTN
        width = 18 + QFontMetrics(self._text_font()).horizontalAdvance(self._text)
        if self._glyph:
            width += _M.ICON - 1 + 5
        if self._caret:
            width += 12 + 2
        return width

    def _text_font(self) -> QFont:
        return ui_font(12, 500)

    def set_glyph(self, glyph: str) -> None:
        self._glyph = glyph
        self.update()

    def set_text(self, text: str) -> None:
        self._text = text
        self.setFixedWidth(self._natural_width())
        self.update()

    def set_tone(self, tone: str) -> None:
        self._tone = tone
        self.update()

    def _colours(self) -> tuple[QColor, QColor]:
        background, foreground = _tone_colours(self._tone)
        if self._hover and self._tone in ("idle", "bare", "outlined"):
            background = rgba("#ffffff", 0.11)
        elif self._hover:
            background = background.lighter(115)
        return background, foreground

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        event.accept()

    # -- paint ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        background, foreground = self._colours()
        self._paint_ground(painter, background)
        x = 9.0 if self._text else (self.width() - _M.ICON) / 2
        if self._glyph:
            self._paint_glyph(painter, x, foreground)
            x += _M.ICON + 5
        if self._text:
            x += self._paint_text(painter, x, foreground)
        if self._caret:
            caret = design.icon("chevron", QColor("#8f9689")).pixmap(QSize(12, 12))
            painter.drawPixmap(QPointF(x, (self.height() - 12) / 2), caret)
        painter.end()

    def _paint_ground(self, painter: QPainter, background: QColor) -> None:
        body = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(body, _M.BTN_RADIUS, _M.BTN_RADIUS)
        if background.alpha():
            painter.fillPath(path, background)
        if self._tone in ("outlined", "lit"):
            edge = rgba("#b6e34d", 0.30) if self._tone == "lit" else rgba("#ffffff", 0.14)
            painter.setPen(QPen(edge, 1))
            painter.drawPath(path)

    def _paint_glyph(self, painter: QPainter, x: float, colour: QColor) -> None:
        pixmap = design.icon(self._glyph, colour).pixmap(QSize(_M.ICON, _M.ICON))
        painter.save()
        if self._rotate:
            painter.translate(x + _M.ICON / 2, self.height() / 2)
            painter.rotate(self._rotate)
            painter.translate(-_M.ICON / 2, -_M.ICON / 2)
            painter.drawPixmap(0, 0, pixmap)
        else:
            painter.drawPixmap(QPointF(x, (self.height() - _M.ICON) / 2), pixmap)
        painter.restore()

    def _paint_text(self, painter: QPainter, x: float, colour: QColor) -> float:
        painter.setFont(self._text_font())
        painter.setPen(colour)
        width = self.width() - x - (14 if self._caret else 9)
        painter.drawText(QRectF(x, 0, width, self.height()), _LEFT_MIDDLE, self._text)
        return width


def _tone_colours(tone: str) -> tuple[QColor, QColor]:
    """Its background and its foreground."""
    if tone == "accent":
        return rgba("#b6e34d", 0.16), QColor("#d4f08a")
    if tone == "lit":
        return rgba("#b6e34d", 0.14), QColor("#d4f08a")
    if tone == "danger":
        return rgba(_C.MUTED_BG, 0.20), QColor(_C.MUTED_FG)
    if tone == "idle":
        return rgba("#ffffff", 0.06), QColor("#e6e7e9")
    return QColor(Qt.GlobalColor.transparent), QColor("#e6e7e9")
