"""The timeline, painted: each layer of it, from the bottom up."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen

from ...annotate.colours import rgba
from ...winchrome import ui_font
from ..times import format_clock, format_tenths
from . import metrics as m
from .film import Film
from .layout import RailLayout

_CENTRE = int(Qt.AlignmentFlag.AlignCenter)


def _tick_every(layout: RailLayout) -> int:
    """Seconds between the ruler's figures: no closer than they can be read."""
    duration = layout.state.duration
    for step in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600):
        if duration / step * 56 <= layout.width:
            return step
    return max(1, int(duration // 6))


def ruler(painter: QPainter, layout: RailLayout) -> None:
    if layout.state.duration <= 0:
        return
    painter.setFont(ui_font(10, 400))
    painter.setPen(QColor(m.RULER_FG))
    step = _tick_every(layout)
    second = step
    while second <= layout.state.duration:
        x = layout.x_for(second)
        text = format_clock(second)
        width = QFontMetrics(painter.font()).horizontalAdvance(text) + 2
        left = max(0.0, min(layout.width - width, x - width / 2))
        painter.drawText(QRectF(left, 0, width, m.RULER[1]), _CENTRE, text)
        second += step


def filmstrip(painter: QPainter, layout: RailLayout, film: Film) -> None:
    painter.save()
    clip = QPainterPath()
    clip.addRoundedRect(layout.row(m.VIDEO), 5, 5)
    painter.setClipPath(clip)
    for index in range(m.FILM_CELLS):
        cell = layout.cell_rect(index)
        _film_cell(painter, cell, film.thumbnails.get(index))
        painter.fillRect(
            QRectF(cell.right() - 1, cell.top(), 1, cell.height()), rgba(m.FILM_SEAM, 0.35)
        )
    painter.restore()


def _film_cell(painter: QPainter, cell: QRectF, thumbnail) -> None:
    if thumbnail is None or thumbnail.isNull():
        painter.fillRect(cell, QColor(m.FILM_CELL))
        return
    painter.save()
    painter.setClipRect(cell, Qt.ClipOperation.IntersectClip)
    target = QRectF(thumbnail.rect())
    target.moveCenter(cell.center())
    painter.drawPixmap(target.topLeft(), thumbnail)
    painter.restore()


def waveform(painter: QPainter, layout: RailLayout, film: Film) -> None:
    # With a row for each sound, `TracksRow` paints them.
    if not layout.audio_rows or layout.track_rows:
        return
    row = layout.audio_row()
    colour = QColor(m.AUDIO_MUTED if film.muted else m.AUDIO)
    ground = QColor(colour)
    ground.setAlphaF(0.10)
    painter.setPen(QPen(rgba(colour.name(), 0.35), 1))
    painter.setBrush(ground)
    painter.drawRoundedRect(row.adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(colour)
    width = row.width() / max(1, len(film.peaks))
    for index, peak in enumerate(film.peaks):
        height = max(2.0, peak * (row.height() - 10))
        painter.drawRoundedRect(
            QRectF(index * width + 0.5, row.center().y() - height / 2,
                   max(1.0, width - 2), height), 1, 1,
        )


def cuts(painter: QPainter, layout: RailLayout) -> None:
    """What is cut out of the middle, hatched over the picture and its sound."""
    for start, end in layout.state.cuts:
        _hatched(painter, layout.span_rect(start, end, m.VIDEO))
        for index in range(layout.audio_rows):
            row = layout.audio_row(index)
            painter.fillRect(
                layout.span_rect(start, end, (int(row.top()), int(row.height()))),
                rgba(m.DIM, 0.72),
            )


def _hatched(painter: QPainter, rect: QRectF) -> None:
    painter.save()
    painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
    painter.fillRect(rect, rgba(m.DIM, 0.74))
    painter.setPen(QPen(rgba(m.CUT, 0.7), 2))
    x = rect.left() - rect.height()
    while x < rect.right():
        painter.drawLine(QPointF(x, rect.bottom()), QPointF(x + rect.height(), rect.top()))
        x += 8
    painter.restore()


def pending(painter: QPainter, layout: RailLayout, start: float, colour: str) -> None:
    """A cut or a stretch that has been started: from there to the playhead."""
    left, right = sorted((start, layout.state.position))
    top = m.VIDEO[0]
    height = m.EFFECTS[0] + m.EFFECTS[1] - top
    painter.fillRect(layout.span_rect(left, right, (top, height)), rgba(colour, 0.22))
    painter.fillRect(QRectF(layout.x_for(start) - 1, top, 2, height), QColor(colour))


def outside_trim(painter: QPainter, layout: RailLayout) -> None:
    """Dimmed on every row."""
    top = m.VIDEO[0]
    height = layout.height - top
    left = layout.x_for(layout.state.start)
    right = layout.x_for(layout.state.end)
    veil = rgba(m.DIM, 0.72)
    painter.fillRect(QRectF(0, top, left, height), veil)
    painter.fillRect(QRectF(right, top, layout.width - right, height), veil)


def kept_outline(painter: QPainter, layout: RailLayout) -> None:
    rect = layout.span_rect(layout.state.start, layout.state.end, m.VIDEO)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(m.LIME), 2))
    painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 5, 5)


def playhead(painter: QPainter, layout: RailLayout) -> None:
    x = layout.x_for(layout.state.position)
    x = max(1.0, min(layout.width - 1.0, x))
    painter.fillRect(QRectF(x - 1, 2, 2, layout.height - 2), QColor(m.PLAYHEAD))
    label = format_tenths(layout.state.position)
    font = ui_font(10, 600)
    width = QFontMetrics(font).horizontalAdvance(label) + 10
    # Kept inside the timeline at either end.
    flag = QRectF(max(0.0, min(layout.width - width, x - width / 2)), 0, width, 15)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(m.PLAYHEAD))
    painter.drawRoundedRect(flag, 4, 4)
    painter.setFont(font)
    painter.setPen(QColor(m.PLAYHEAD_FG))
    painter.drawText(flag, _CENTRE, label)
