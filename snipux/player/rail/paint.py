"""The rail, painted: each layer of it, from the bottom up."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen

from ...design import tokens
from ...winchrome import mono_font
from ...annotate.colours import rgba
from ..times import format_clock, format_timecode
from .cuts import RailCuts
from .film import Film
from .lane import MarkLane
from .layout import RailLayout
from .stretches import RailStretches, label_font, label_text

_M = tokens.PlayerMetric
_C = tokens.PlayerColor


def body_rect(rect: QRect) -> QRectF:
    return QRectF(0.5, 0.5, rect.width() - 1, rect.height() - 1)


def background(painter: QPainter, rect: QRect) -> None:
    painter.fillRect(rect, QColor(_C.RAIL_BG))


def border(painter: QPainter, body: QRectF) -> None:
    painter.setPen(QColor(_C.RAIL_BORDER))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(body, _M.RAIL_RADIUS, _M.RAIL_RADIUS)


def ruler(painter: QPainter, layout: RailLayout) -> None:
    painter.setPen(QColor(_C.RULER_RULE))
    painter.drawLine(0, _M.RULER_H, layout.width, _M.RULER_H)
    if layout.state.duration <= 0:
        return
    painter.setFont(mono_font(9))
    second = 0
    while second <= layout.state.duration:
        x = layout.x_for(second)
        painter.setPen(QColor(_C.TICK))
        painter.drawLine(int(x), _M.RULER_H - 5, int(x), _M.RULER_H)
        painter.setPen(QColor(_C.TICK_FG))
        painter.drawText(
            QRectF(x + 3, 0, 44, _M.RULER_H - 5),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            format_clock(second),
        )
        second += _M.TICK_EVERY_S


def _is_kept(layout: RailLayout, x: float, pieces: list[tuple[float, float]]) -> bool:
    seconds = layout.time_at(x)
    return any(start <= seconds <= end for start, end in pieces)


def filmstrip(painter: QPainter, layout: RailLayout, film: Film) -> None:
    pieces = layout.state.segments
    for index in range(_M.FILMSTRIP_CELLS):
        cell = layout.cell_rect(index)
        # Outside cells dim rather than vanish: the trim has to read at
        # a glance, but what was cut still has to be findable to be
        # dragged back in.
        inside = _is_kept(layout, cell.center().x(), pieces)
        painter.setOpacity(1.0 if inside else _C.OUTSIDE_OPACITY)
        _film_cell(painter, cell, film.thumbnails.get(index))
        painter.setPen(rgba(_C.FILM_SEAM, 0.35))
        painter.drawLine(
            int(cell.right()), layout.film_top,
            int(cell.right()), layout.film_top + layout.film_height,
        )
    painter.setOpacity(1.0)


def _film_cell(painter: QPainter, cell: QRectF, thumbnail) -> None:
    if thumbnail is None or thumbnail.isNull():
        painter.fillRect(cell, QColor(_C.FILM_CELL))
        return
    painter.save()
    painter.setClipRect(cell.toRect())
    target = QRectF(thumbnail.rect())
    target.moveCenter(cell.center())
    painter.drawPixmap(target.topLeft(), thumbnail)
    painter.restore()


def waveform(painter: QPainter, layout: RailLayout, film: Film) -> None:
    top = layout.wave_top
    height = layout.bottom - top
    if not film.peaks or height <= 0:
        return
    width = layout.width / len(film.peaks)
    pieces = layout.state.segments
    kept, left_out = (
        (_C.WAVE_MUTED_IN, _C.WAVE_MUTED_OUT) if film.muted
        else (_C.WAVE_IN, _C.WAVE_OUT)
    )
    painter.setPen(Qt.PenStyle.NoPen)
    for index, peak in enumerate(film.peaks):
        inside = _is_kept(layout, (index + 0.5) * width, pieces)
        bar_h = max(2.0, peak * (height - 4))
        bar = QRectF(
            index * width + 0.5, top + (height - bar_h) / 2, max(1.0, width - 1), bar_h
        )
        painter.setBrush(QColor(kept if inside else left_out))
        painter.drawRoundedRect(bar, 1, 1)


def kept_range(painter: QPainter, layout: RailLayout) -> None:
    top = _M.RULER_H
    height = layout.bottom - top
    left = layout.x_for(layout.state.start)
    right = layout.x_for(layout.state.end)
    veil = rgba(_C.OUTSIDE_VEIL, 0.72)
    painter.fillRect(QRectF(0, top, left, height), veil)
    painter.fillRect(QRectF(right, top, layout.width - right, height), veil)

    painter.setBrush(Qt.BrushStyle.NoBrush)
    for x in (left, right):
        painter.fillRect(
            QRectF(x - _M.RANGE_EDGE_W / 2, top, _M.RANGE_EDGE_W, height),
            QColor(_C.TRIM),
        )
    painter.setPen(rgba(_C.TRIM_INNER, 0.18))
    painter.drawRect(
        QRectF(left + 1, top + 0.5, max(0.0, right - left - 2), height - 1)
    )


def cuts(painter: QPainter, layout: RailLayout, of: RailCuts) -> None:
    if of.pending is not None:
        _pending_cut(painter, layout, of)
    for cut in layout.state.cuts:
        rect = of.rect(cut)
        _cut_veil(painter, rect)
        for x in (rect.left(), rect.right()):
            painter.fillRect(
                QRectF(x - 1, rect.top(), 2, rect.height()), QColor(_C.CUT_EDGE)
            )
        _restore_button(painter, of.restore_rect(cut))


def _pending_cut(painter: QPainter, layout: RailLayout, of: RailCuts) -> None:
    left, right = sorted((of.pending, layout.state.position))
    painter.fillRect(of.rect((left, right)), rgba(_C.CUT_PENDING, 0.25))
    painter.fillRect(
        QRectF(
            layout.x_for(of.pending) - 1, _M.RULER_H, 2, layout.bottom - _M.RULER_H
        ),
        QColor(_C.CUT_EDGE),
    )


def _cut_veil(painter: QPainter, rect: QRectF) -> None:
    painter.save()
    painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
    painter.fillRect(rect, rgba(_C.OUTSIDE_VEIL, 0.72))
    painter.setPen(rgba(_C.CUT_HATCH, 0.45))
    x = rect.left() - rect.height()
    while x < rect.right():
        painter.drawLine(
            QPointF(x, rect.bottom()), QPointF(x + rect.height(), rect.top())
        )
        x += _M.CUT_HATCH
    painter.restore()


def _restore_button(painter: QPainter, rect: QRectF) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(_C.CUT_EDGE))
    painter.drawEllipse(rect)
    pen = QPen(QColor(_C.PLAYHEAD_FG))
    pen.setWidthF(1.6)
    painter.setPen(pen)
    cross = rect.adjusted(5, 5, -5, -5)
    painter.drawLine(cross.topLeft(), cross.bottomRight())
    painter.drawLine(cross.topRight(), cross.bottomLeft())


def stretches(painter: QPainter, layout: RailLayout, of: RailStretches) -> None:
    """A tinted band over each stretch played faster, edged, with its speed
    on a label at the bottom."""
    if of.pending is not None:
        left, right = sorted((of.pending, layout.state.position))
        painter.fillRect(of.rect(left, right), rgba(_C.SPEED_BAND, 0.16))
        _speed_edge(painter, of.rect(of.pending, of.pending).left(), layout)
    for stretch in layout.state.stretches:
        rect = of.rect(stretch.start, stretch.end)
        painter.fillRect(rect, rgba(_C.SPEED_BAND, 0.16))
        for x in (rect.left(), rect.right()):
            _speed_edge(painter, x, layout)
        _speed_label(painter, of.label_rect(stretch), label_text(stretch))


def _speed_edge(painter: QPainter, x: float, layout: RailLayout) -> None:
    painter.fillRect(
        QRectF(x - 1, _M.RULER_H, 2, layout.bottom - _M.RULER_H), QColor(_C.SPEED)
    )


def _speed_label(painter: QPainter, rect: QRectF, text: str) -> None:
    path = QPainterPath()
    path.addRoundedRect(rect, 4, 4)
    painter.fillPath(path, QColor(_C.SPEED))
    painter.setFont(label_font())
    painter.setPen(QColor(_C.SPEED_FG))
    painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)


def lane(painter: QPainter, layout: RailLayout, of: MarkLane) -> None:
    painter.setPen(QColor(_C.RULER_RULE))
    painter.drawLine(0, layout.bottom, layout.width, layout.bottom)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(rgba(_C.LANE_BAR, 0.55))
    for span in of.others:
        painter.drawRoundedRect(of.bar(span), 3, 3)
    if of.selected is not None:
        painter.setBrush(QColor(_C.LANE_BAR_ON))
        painter.drawRoundedRect(of.bar(of.selected), 3, 3)


def playhead(painter: QPainter, layout: RailLayout, height: int) -> None:
    x = layout.x_for(layout.state.position)
    painter.fillRect(
        QRectF(x - _M.PLAYHEAD_W / 2, 0, _M.PLAYHEAD_W, height), QColor(_C.PLAYHEAD)
    )

    label = format_timecode(layout.state.position)
    font = mono_font(9.5, 600)
    width = QFontMetrics(font).horizontalAdvance(label) + 10
    # Kept inside the rail: at either end the flag would otherwise hang
    # off the edge and be clipped by the rounded corner.
    flag = QRectF(max(0.0, min(layout.width - width, x - width / 2)), 0, width, 14)
    path = QPainterPath()
    path.addRoundedRect(flag, 4, 4)
    painter.fillPath(path, QColor(_C.PLAYHEAD))
    painter.setFont(font)
    painter.setPen(QColor(_C.PLAYHEAD_FG))
    painter.drawText(flag, int(Qt.AlignmentFlag.AlignCenter), label)
