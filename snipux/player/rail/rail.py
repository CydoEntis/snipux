"""The rail as a widget: what is on it, and dragging it."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QMouseEvent, QPainter, QPainterPath
from PyQt6.QtWidgets import QWidget

from ...design import tokens
from ..trim import TrimState
from . import paint
from .cuts import RailCuts
from .film import Film
from .handle import RailHandle
from .lane import MarkLane, Span
from .layout import RailLayout
from .stretches import RailStretches

_M = tokens.PlayerMetric
_MIN_RANGE_S = _M.MIN_RANGE_S


class TimelineRail(QWidget):
    """Ruler, filmstrip, waveform, veil, range edges and playhead in one paint.

    One widget rather than four stacked ones because they share a single
    horizontal mapping (`RailLayout`), and four widgets would each have to
    be told the same three numbers and kept in step. The two handles are the
    exception.
    """

    trim_changed = pyqtSignal()
    scrubbed = pyqtSignal(float)
    # The selected mark's time, dragged in the lane: from, to.
    span_changed = pyqtSignal(float, float)
    # The label of a stretch played faster was clicked: which one.
    stretch_clicked = pyqtSignal(int)

    def __init__(self, state: TrimState, parent: QWidget | None = None):
        super().__init__(parent)
        self.state = state
        self.setFixedHeight(_M.RAIL_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)

        self.geo = RailLayout(self, state)
        self.film = Film(self.geo)
        self.cuts = RailCuts(self.geo)
        self.stretches = RailStretches(self.geo)
        self.lane = MarkLane(self.geo)
        # What is being dragged, and of which cut where it is an edge of one.
        self._drag: str | None = None
        self._dragged_cut = 0
        self.handle_in = RailHandle("in", self)
        self.handle_out = RailHandle("out", self)

    # -- what there is to show -----------------------------------------

    def set_thumbnail(self, index: int, image: QImage) -> None:
        self.film.set_thumbnail(index, image)
        self.update()

    def set_peaks(self, peaks: list[float]) -> None:
        self.film.set_peaks(peaks)
        self.update()

    def clear(self) -> None:
        self.film.clear()
        self.update()

    def set_muted(self, muted: bool) -> None:
        self.film.muted = muted
        self.update()

    def set_pending_cut(self, start: float | None) -> None:
        """A cut from `start` to wherever the playhead gets to."""
        self.cuts.pending = start
        self.update()

    def set_pending_stretch(self, start: float | None) -> None:
        """A stretch played faster from `start` to wherever the playhead
        gets to."""
        self.stretches.pending = start
        self.update()

    def set_lane(self, shown: bool) -> None:
        """Room under the rail for when each mark shows."""
        if shown != self.geo.has_lane:
            self.geo.has_lane = shown
            self.setFixedHeight(_M.RAIL_H + (_M.LANE_H if shown else 0))
            self.sync()

    def set_spans(self, others: list[Span], selected: Span | None) -> None:
        self.lane.set_spans(others, selected)
        self.update()

    # -- dragging -------------------------------------------------------

    def begin_drag(self, kind: str, global_pos: QPointF) -> None:
        self._drag = kind
        self.drag_to(global_pos)

    def drag_to(self, global_pos: QPointF) -> None:
        if self._drag is None:
            return
        # Against the rail, always -- never against whatever widget the
        # press landed on. See RailHandle's docstring.
        local_x = self.mapFromGlobal(global_pos.toPoint()).x()
        self._DRAGS[self._drag](self, self.geo.time_at(local_x))
        self.sync()

    def end_drag(self) -> None:
        self._drag = None

    def _drag_in(self, seconds: float) -> None:
        state = self.state
        state.start = max(0.0, min(seconds, state.end - _MIN_RANGE_S))
        state.position = state.start
        self.trim_changed.emit()

    def _drag_out(self, seconds: float) -> None:
        state = self.state
        state.end = min(state.duration, max(seconds, state.start + _MIN_RANGE_S))
        state.position = state.end
        self.trim_changed.emit()

    def _drag_playhead(self, seconds: float) -> None:
        self.state.position = seconds
        self.scrubbed.emit(seconds)

    def _drag_span(self, seconds: float) -> None:
        self.state.position = shown = self.lane.drag(self._drag, seconds)
        self.span_changed.emit(*self.lane.selected)
        self.scrubbed.emit(shown)

    def _drag_cut(self, seconds: float) -> None:
        shown = self.cuts.drag(self._drag, self._dragged_cut, seconds)
        if shown is not None:
            self.state.position = shown
            self.trim_changed.emit()
            self.scrubbed.emit(shown)

    _DRAGS = {
        "in": _drag_in, "out": _drag_out, "now": _drag_playhead,
        "span": _drag_span, "span-in": _drag_span, "span-out": _drag_span,
        "cut-in": _drag_cut, "cut-out": _drag_cut,
    }

    def mousePressEvent(self, event: QMouseEvent) -> None:
        position = event.position()
        span = self.lane.grip_at(position)
        cut = self.cuts.grip_at(position)
        stretch = self.stretches.label_at(position)
        if stretch is not None:
            self.stretch_clicked.emit(stretch)
        elif cut is not None and cut[0] == "restore":
            self.cuts.restore(cut[1])
            self.trim_changed.emit()
        elif cut is not None:
            self._drag, self._dragged_cut = cut
        elif span is not None:
            self._drag = span
            self.lane.hold(position)
        else:
            self.begin_drag("now", event.globalPosition())
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag is None:
            self.setCursor(self._cursor_at(event.position()))
        self.drag_to(event.globalPosition())
        event.accept()

    def _cursor_at(self, position: QPointF) -> Qt.CursorShape:
        span, cut = self.lane.grip_at(position), self.cuts.grip_at(position)
        if self.stretches.label_at(position) is not None:
            return Qt.CursorShape.PointingHandCursor
        if span == "span":
            return Qt.CursorShape.SizeAllCursor
        if span or cut is not None and cut[0] != "restore":
            return Qt.CursorShape.SizeHorCursor
        return Qt.CursorShape.PointingHandCursor

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.end_drag()
        event.accept()

    # -- layout ---------------------------------------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.sync()

    def sync(self) -> None:
        """Put the handles where the state says, and repaint."""
        top = self.geo.film_top
        height = self.geo.bottom - top
        for handle, seconds in (
            (self.handle_in, self.state.start),
            (self.handle_out, self.state.end),
        ):
            x = round(self.geo.x_for(seconds) - _M.HANDLE_HIT_W / 2)
            handle.setGeometry(x, top, _M.HANDLE_HIT_W, height)
            handle.raise_()
        self.update()

    # -- paint ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = paint.body_rect(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(body, _M.RAIL_RADIUS, _M.RAIL_RADIUS)
        painter.setClipPath(clip)
        paint.background(painter, self.rect())
        paint.filmstrip(painter, self.geo, self.film)
        paint.waveform(painter, self.geo, self.film)
        paint.ruler(painter, self.geo)
        paint.kept_range(painter, self.geo)
        paint.stretches(painter, self.geo, self.stretches)
        paint.cuts(painter, self.geo, self.cuts)
        if self.geo.has_lane:
            paint.lane(painter, self.geo, self.lane)
        paint.playhead(painter, self.geo, self.height())
        painter.setClipping(False)
        paint.border(painter, body)
        painter.end()
