"""Making the one picture."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

from snipux.design import tokens
from snipux.winchrome import ui_font

from .layout import lay_out
from .style import Between, Combo, names

_GROUND = "#f3f4f6"
_INK = "#1d1f24"
# The arrow's disc, of the gap it is in, and the name's of the room it has.
_DISC, _PILL = 0.86, 0.74


def join(pictures: list[QImage], combo: Combo) -> QImage:
    layout = lay_out([picture.size() for picture in pictures], combo)
    joined = QImage(layout.size, QImage.Format.Format_RGB32)
    joined.fill(QColor(_GROUND))
    painter = QPainter(joined)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for picture, at in zip(pictures, layout.pictures):
        _paint_picture(painter, picture, at)
    if combo.between is Between.ARROWS:
        for gap in layout.gaps:
            _paint_arrow(painter, gap, combo.stacked)
    elif combo.between is Between.NAMES:
        for name, room in zip(names(len(pictures)), layout.names):
            _paint_name(painter, room, name)
    painter.end()
    return joined


def _paint_picture(painter: QPainter, picture: QImage, at: QRectF) -> None:
    size = at.size().toSize()
    if size != picture.size():
        # Scaled first: a painter's own scaling is not smooth going far down.
        picture = picture.scaled(
            size, Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    painter.drawImage(
        QRectF(at.topLeft(), QSizeF(size)), picture, QRectF(QPointF(0, 0), QSizeF(size))
    )


def _paint_arrow(painter: QPainter, gap: QRectF, stacked: bool) -> None:
    radius = min(gap.width(), gap.height()) * _DISC / 2
    painter.save()
    painter.translate(gap.center())
    if stacked:
        painter.rotate(90)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(_INK))
    painter.drawEllipse(QPointF(0, 0), radius, radius)
    pen = QPen(QColor(tokens.Color.ACCENT), radius * 0.2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    long, barb = radius * 0.46, radius * 0.38
    painter.drawLine(QPointF(-long, 0), QPointF(long, 0))
    painter.drawPolyline(QPolygonF([
        QPointF(long - barb, -barb), QPointF(long, 0), QPointF(long - barb, barb),
    ]))
    painter.restore()


def _paint_name(painter: QPainter, room: QRectF, name: str) -> None:
    tall = room.height() * _PILL
    painter.setFont(ui_font(tall * 0.52, 600))
    wide = painter.fontMetrics().horizontalAdvance(name) + tall
    pill = QRectF(room.left(), room.top(), max(wide, tall), tall)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(_INK))
    painter.drawRoundedRect(pill, tall / 2, tall / 2)
    painter.setPen(QColor("#ffffff"))
    painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, name)
