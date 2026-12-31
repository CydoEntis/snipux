"""The timeline as a widget: what is on it, and dragging it."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QWidget

from ...design import tokens
from ..effects.model import Segment
from ..tracks import SoundTracks, Track
from ..trim import TrimState
from . import metrics as m
from . import paint
from .effectsrow import EffectsRow
from .film import Film
from .handle import RailHandle
from .layout import RailLayout
from .tracksrow import TracksRow

_MIN_RANGE_S = tokens.PlayerMetric.MIN_RANGE_S


class TimelineRail(QWidget):
    """Ruler, filmstrip, effects, waveform and playhead in one paint.

    One widget rather than one a row because they share a single horizontal
    mapping (`RailLayout`), and several would each have to be told the same
    numbers and kept in step. The two trim handles are the exception.
    """

    trim_changed = Signal()
    # A row has come or gone, and the names beside them must follow.
    rows_changed = Signal()
    scrubbed = Signal(float)
    # An effect was taken hold of: which, by what part, and at what time.
    effect_pressed = Signal(object, str, float)
    effect_dragged = Signal(float)
    effect_released = Signal()
    # A sound's clip was taken hold of: which, by what part, and at what time.
    track_pressed = Signal(object, str, float)
    track_dragged = Signal(float)
    track_released = Signal()

    def __init__(self, state: TrimState, parent: QWidget | None = None):
        super().__init__(parent)
        self.state = state
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)

        self.geo = RailLayout(self, state)
        self.film = Film(self.geo)
        self.effects = EffectsRow(self.geo)
        self.sounds = TracksRow(self.geo)
        # Where a cut or a faster stretch that is not finished yet starts.
        self.pending_cut: float | None = None
        self.pending_stretch: float | None = None
        self._drag: str | None = None
        self.handle_in = RailHandle("in", self)
        self.handle_out = RailHandle("out", self)
        self.setFixedHeight(self.geo.height)

    # -- what there is to show -----------------------------------------

    def set_thumbnail(self, index: int, image: QImage) -> None:
        self.film.set_thumbnail(index, image)
        self.update()

    def set_peaks(self, peaks: list[float]) -> None:
        self.film.set_peaks(peaks)
        self._fit_height()

    def expect_audio(self) -> None:
        """Make the waveform's row before there is a waveform to put in it,
        which can take seconds: nothing then moves when it comes."""
        self.geo.has_audio = True
        self._fit_height()

    def set_tracks(self, tracks: SoundTracks | None) -> None:
        """A row for each of the recording's sounds, or the one waveform."""
        self.sounds.set_tracks(tracks)
        self._fit_height()

    def set_track_peaks(self, kind: str, peaks: list[float]) -> None:
        self.sounds.peaks[kind] = peaks
        self.update()

    def select_track(self, track: Track | None) -> None:
        self.sounds.selected = track
        self.update()

    def clear(self) -> None:
        self.film.clear()
        self.sounds.set_tracks(None)
        self._fit_height()

    def _fit_height(self) -> None:
        self.setFixedHeight(self.geo.height)
        self.sync()
        self.rows_changed.emit()

    def set_muted(self, muted: bool) -> None:
        self.film.muted = muted
        self.update()

    def set_pending_cut(self, start: float | None) -> None:
        """A cut from `start` to wherever the playhead gets to."""
        self.pending_cut = start
        self.update()

    def set_pending_stretch(self, start: float | None) -> None:
        """A stretch played faster from `start` to wherever the playhead
        gets to."""
        self.pending_stretch = start
        self.update()

    def set_effects(self, segments: list[Segment], selected: Segment | None) -> None:
        self.effects.segments, self.effects.selected = segments, selected
        self.update()

    def set_shelf_open(self, open_: bool) -> None:
        self.effects.shelf_open = open_
        self.update()

    def time_under(self, global_pos: QPoint) -> float | None:
        """The time at `global_pos`, or None where it is not over the
        timeline: where an effect dragged from the shelf would land."""
        local = self.mapFromGlobal(global_pos)
        if not self.rect().adjusted(0, -12, 0, 12).contains(local):
            return None
        return self.geo.time_at(local.x())

    def show_drop(self, drop: tuple[str, float, float] | None) -> None:
        self.effects.drop = drop
        self.update()

    # -- dragging -------------------------------------------------------

    def begin_drag(self, kind: str, global_pos: QPointF) -> None:
        self.take(kind)
        self.drag_to(global_pos)

    def take(self, kind: str) -> None:
        """Take hold of an end of the trim ("in", "out") or the playhead
        ("now"), which moves with the next `drag_to_time`."""
        self._drag = kind

    def take_effect(self, segment: Segment, grip: str, seconds: float) -> None:
        self._drag = "effect"
        self.effect_pressed.emit(segment, grip, seconds)

    def take_track(self, track: Track, grip: str, seconds: float) -> None:
        self._drag = "track"
        self.track_pressed.emit(track, grip, seconds)

    def drag_to(self, global_pos: QPointF) -> None:
        # Against the rail, always -- never against whatever widget the
        # press landed on. See RailHandle's docstring.
        local_x = self.mapFromGlobal(global_pos.toPoint()).x()
        self.drag_to_time(self.geo.time_at(local_x))

    def drag_to_time(self, seconds: float) -> None:
        if self._drag is None:
            return
        self._DRAGS[self._drag](self, seconds)
        self.sync()

    def end_drag(self) -> None:
        drag, self._drag = self._drag, None
        if drag == "effect":
            self.effect_released.emit()
        elif drag == "track":
            self.track_released.emit()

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

    def _drag_effect(self, seconds: float) -> None:
        self.effect_dragged.emit(seconds)

    _DRAGS = {
        "in": _drag_in, "out": _drag_out, "now": _drag_playhead, "effect": _drag_effect,
        "track": lambda self, seconds: self.track_dragged.emit(seconds),
    }

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        position = event.position()
        hit = self.effects.at(position)
        sound = self.sounds.at(position) if hit is None else None
        if hit is not None:
            self.take_effect(*hit, self.geo.time_at(position.x()))
        elif sound is not None:
            self.take_track(*sound, self.geo.time_at(position.x()))
        else:
            self.begin_drag("now", event.globalPosition())
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag is None:
            self.setCursor(self._cursor_at(event.position()))
        self.drag_to(event.globalPosition())
        event.accept()

    def _cursor_at(self, position: QPointF) -> Qt.CursorShape:
        hit = self.effects.at(position)
        if hit is None:
            return Qt.CursorShape.PointingHandCursor
        return (
            Qt.CursorShape.SizeAllCursor if hit[1] == "move"
            else Qt.CursorShape.SizeHorCursor
        )

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.end_drag()
        event.accept()

    # -- layout ---------------------------------------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.sync()

    def sync(self) -> None:
        """Put the handles where the state says, and repaint."""
        top, height = m.VIDEO
        for handle, seconds, inward in (
            (self.handle_in, self.state.start, 1),
            (self.handle_out, self.state.end, -1),
        ):
            # Its tab is wholly on the timeline even at an end of it.
            x = self.geo.x_for(seconds)
            x = max(0.0, min(float(self.width()), x))
            left = round(x - m.TAB_HIT / 2)
            if inward > 0:
                left = max(left, -m.TAB_HIT // 2)
            else:
                left = min(left, self.width() - m.TAB_HIT // 2)
            handle.setGeometry(left, top, m.TAB_HIT, height)
            handle.raise_()
        self.update()

    # -- paint ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint.ruler(painter, self.geo)
        paint.filmstrip(painter, self.geo, self.film)
        paint.waveform(painter, self.geo, self.film)
        self.sounds.paint(painter)
        paint.cuts(painter, self.geo)
        self.effects.paint(painter)
        paint.outside_trim(painter, self.geo)
        paint.kept_outline(painter, self.geo)
        if self.pending_cut is not None:
            paint.pending(painter, self.geo, self.pending_cut, m.CUT)
        if self.pending_stretch is not None:
            paint.pending(painter, self.geo, self.pending_stretch, m.PENDING)
        paint.playhead(painter, self.geo)
        painter.end()
