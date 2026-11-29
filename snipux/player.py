"""The recording player / trim editor -- `docs/design/player` (LOCKED 2026-08-27).

The video counterpart of `review.py`, and the window a recording opens into
when Record mode's destination is `Open`. It does five things and
deliberately nothing else: play a recording back, trim it, draw on it, drop
the audio, export it.

Chrome is the review window's, not the overlay's glass, so this builds on
`WinWindow` and only the middle of the window is new: a canvas with a
floating transport over it, and a timeline panel under it.

Three decisions worth knowing before reading:

**The frame is painted, not surfaced.** `QVideoWidget` is a native video
surface, and the design floats a transport bar, two corner badges and a
pause overlay *on top of* the picture; widgets stacked over a native
surface do not composite reliably. Feeding a `QVideoSink` and painting the
frame ourselves in `paintEvent` puts the video in the ordinary widget
stack, where the zoom transform, the 28% pause dim and the play badge are
just more drawing.

**Nothing is decoded during a paint.** The filmstrip's thumbnails and the
waveform's peaks are each read once when the file opens, off their own
media objects, and cached; the rail paints whatever has arrived so far and
placeholders for the rest. Decoding on paint would make scrubbing -- the
one interaction this window exists for -- stutter.

**`muted` drops the audio track on export.** It is not `setVolume(0)`.
Those are two different promises and the greyed-out waveform is making the
first one, so the export path must honour it.
"""

from __future__ import annotations

import functools
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from array import array
from dataclasses import dataclass, field, replace
from pathlib import Path

from PyQt6.QtCore import (
    QByteArray,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QSizeF,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QFontMetrics,
    QImage,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtMultimedia import (
    QAudioDecoder,
    QAudioFormat,
    QAudioOutput,
    QMediaPlayer,
    QVideoSink,
)
from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import design, gif, hostenv, log, markedit, output, platform, setup_desktop
from .annotate import AnnotationTools, InkCanvas
from .design import tokens
from .flowbars import FlowMenu, MenuReopenGuard
from .marks import MarkStore
from .recording import _mp4_is_finalised
from .shapes import Blur, Pixelate, Shape, Spotlight, render
from .winchrome import (
    Badge,
    EmptyState,
    WinWindow,
    ZoomBadge,
    _mono_font,
    _ui_font,
    open_filter,
)

# Past the end of anything recorded: what a mark that is on to the end has for
# the end of its time.
_FOREVER_S = 1_000_000.0

RECORDING_FILTER = open_filter("Recordings", tokens.EDITOR_RECORDING_SUFFIXES)

_M = tokens.PlayerMetric
_C = tokens.PlayerColor


def _rgba(hex_colour: str, alpha: float) -> QColor:
    """`hex_colour` at `alpha` (0..1).

    The handoff writes these as `rgba(255,255,255,.12)`; the tokens keep the
    hex and the alpha separately so a colour is named once, and this is
    where the two are put back together.
    """
    colour = QColor(hex_colour)
    colour.setAlphaF(alpha)
    return colour


def format_timecode(seconds: float, *, fps: int = tokens.PLAYER_FPS) -> str:
    """`mm:ss.ff` -- the frame-accurate form, for the playhead and in/out.

    Frames rather than hundredths because a trim lands on a frame boundary:
    "00:12.18" is a real position in the file, "00:12.60" would not be.
    """
    seconds = max(0.0, seconds)
    minutes = int(seconds // 60)
    whole = int(seconds % 60)
    frames = min(int(round((seconds % 1) * fps)), fps - 1)
    return f"{minutes:02d}:{whole:02d}.{frames:02d}"


def format_clock(seconds: float) -> str:
    """`mm:ss` -- durations, which are read at a glance rather than aimed at."""
    seconds = max(0.0, seconds)
    return f"{int(seconds // 60):02d}:{int(seconds % 60):02d}"


def estimate_size_mb(format_id: str, trimmed_seconds: float) -> float:
    """Rough export size for `format_id` over the trimmed range, in MB.

    A live figure next to each menu row is the point: GIF's "big above ~10
    seconds" is a sentence, "31.2 MB" is the answer. The per-second rates
    are the handoff's and are deliberately approximate -- a real encode
    depends on the content.
    """
    for fid, _glyph, _label, _note, rate in tokens.EXPORT_FORMATS:
        if fid != format_id:
            continue
        if rate is None:
            return tokens.EXPORT_FRAME_MB
        return round(trimmed_seconds * rate, 1)
    return 0.0


# --------------------------------------------------------------------------
# Reading the file: thumbnails and peaks, each once, off to the side.
# --------------------------------------------------------------------------


# What a filmstrip cell can show at most: the rail's whole height, and a
# sixteenth of a window as wide as a 4K screen.
_THUMBNAIL_BOX = QSize(240, _M.RAIL_H)


def _thumbnail(image: QImage) -> QImage:
    """`image` shrunk to cover `_THUMBNAIL_BOX`, in memory of its own.

    A decoded frame is the size of the recording -- 14MB for a 2560x1440
    monitor -- and the rail draws it 44 pixels tall. Sixteen were copied
    at full size and, when they arrived before the window had been laid
    out, held at full size. Shrinking is cheaper than the copy it replaces
    (measured: 0.23ms against 1.47ms for that frame), and the rail's own
    scaling to the cell then starts from about 130KB. It does not make the
    strip arrive sooner: sixteen seeks and decodes of that recording take
    about 0.9s either way, spread over as many turns of the event loop.

    Covering the box rather than fitting inside it, because the rail fills
    a cell by expanding: a thumbnail any smaller on either side would be
    stretched back up. A frame that does not cover it already is copied as
    it is.
    """
    box = _THUMBNAIL_BOX
    if image.width() <= box.width() or image.height() <= box.height():
        return image.copy()
    return image.scaled(
        box,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )


class FilmstripProbe(QObject):
    """Decodes `cells` evenly-spaced thumbnails from a video, one at a time.

    Its own `QMediaPlayer`, paused, with no audio output: seeking a paused
    player makes the ffmpeg backend deliver exactly one frame for the seek
    target, which is the cheapest frame grab Qt offers and lands within a
    frame of where it was asked (measured: 200ms asked, 166ms delivered).

    One at a time, chained through the frame signal rather than fired as a
    batch, because a burst of seeks coalesces -- the backend is free to drop
    an outstanding seek when a newer one arrives, and the strip comes back
    with holes.

    Failure is silent by design: a cell that never arrives stays a flat tone
    in the rail. A thumbnail is decoration on a control that works without
    it, and a codec this build cannot decode must not stop the window from
    opening.
    """

    cell_ready = pyqtSignal(int, QImage)
    finished = pyqtSignal()

    def __init__(self, path: Path, duration_s: float, cells: int, parent=None):
        super().__init__(parent)
        self._duration_s = duration_s
        self._cells = cells
        self._wanted: int | None = None
        self._done = False

        self._sink = QVideoSink(self)
        self._player = QMediaPlayer(self)
        self._player.setVideoSink(self._sink)
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(lambda *_: self._finish())
        self._player.setSource(QUrl.fromLocalFile(str(path)))

    def _target_ms(self, index: int) -> int:
        # Mid-cell rather than cell-start: a cell shows what is in the
        # middle of the slice it represents, and the frame at t=0 of a
        # screen recording is often the desktop before anything happened.
        fraction = (index + 0.5) / self._cells
        return int(fraction * self._duration_s * 1000)

    def _on_status(self, status) -> None:
        if self._done or self._wanted is not None:
            return
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            self._player.pause()
            self._request(0)

    def _request(self, index: int) -> None:
        self._wanted = index
        self._player.setPosition(self._target_ms(index))

    def _on_frame(self, frame) -> None:
        index = self._wanted
        if self._done or index is None or not frame.isValid():
            return
        image = frame.toImage()
        self._wanted = None
        if not image.isNull():
            self.cell_ready.emit(index, _thumbnail(image))
        if index + 1 < self._cells:
            QTimer.singleShot(0, lambda: self._request(index + 1))
        else:
            self._finish()

    def _finish(self) -> None:
        if self._done:
            return
        self._done = True
        self._player.stop()
        self._player.setSource(QUrl())
        self.finished.emit()


def _loudest(raw: bytes) -> float | None:
    """The largest swing, either way, among the float samples in `raw`, or
    None if `raw` is not a whole number of them.

    `array` reads the samples and finds both extremes in C. This was a
    Python expression evaluated once per sample -- 8,000 a second of
    audio -- on the UI thread; measured at 36 microseconds a buffer
    against 16 this way. `array` is native-endian, which is also what a
    `QAudioBuffer` of floats is.
    """
    if not raw or len(raw) % 4:
        return None
    samples = array("f", raw)
    return max(max(samples), -min(samples))


class WaveformProbe(QObject):
    """Decodes a file's audio down to `bars` peak values in 0..1.

    Forces the decoder to mono float at a low sample rate: the waveform is
    120 bars tall-or-short, so decoding at the source's 44.1kHz stereo would
    read forty times the data to answer the same question, and the mixdown
    Qt does for us is exactly the one a single-row waveform wants.

    Emits an empty list when the file has no audio track or the decode
    fails, which the rail reads as "hide the band" rather than "draw a flat
    line" -- a flat line looks like silence, and silence is not the same
    fact as no audio at all.
    """

    ready = pyqtSignal(list)

    _SAMPLE_RATE = 8000

    def __init__(self, path: Path, duration_s: float, bars: int, parent=None):
        super().__init__(parent)
        self._duration_s = max(duration_s, 0.001)
        self._bars = bars
        self._peaks: list[tuple[float, float]] = []
        self._done = False

        audio_format = QAudioFormat()
        audio_format.setSampleFormat(QAudioFormat.SampleFormat.Float)
        audio_format.setSampleRate(self._SAMPLE_RATE)
        audio_format.setChannelCount(1)

        self._decoder = QAudioDecoder(self)
        self._decoder.setAudioFormat(audio_format)
        self._decoder.bufferReady.connect(self._drain)
        self._decoder.finished.connect(self._emit)
        self._decoder.error.connect(lambda *_: self._emit(empty=True))
        self._decoder.setSource(QUrl.fromLocalFile(str(path)))
        self._decoder.start()

    def _drain(self) -> None:
        while self._decoder.bufferAvailable():
            buffer = self._decoder.read()
            frames = buffer.frameCount()
            if frames <= 0:
                continue
            peak = _loudest(buffer.constData().asstring(buffer.byteCount()))
            if peak is None:
                continue
            start_s = buffer.startTime() / 1_000_000
            self._peaks.append((start_s, peak))

    def _emit(self, empty: bool = False) -> None:
        if self._done:
            return
        self._done = True
        self._decoder.stop()
        self.ready.emit([] if empty else self._bucket())

    def _bucket(self) -> list[float]:
        """Fold the per-buffer peaks into exactly `bars` values.

        The decoder hands back a few hundred short buffers (measured: 259
        over six seconds), so bucketing by time gives every bar several
        samples to take a maximum over. Normalised against the loudest bar
        rather than 1.0 -- a quiet recording should still show a shape.
        """
        if not self._peaks:
            return []
        buckets = [0.0] * self._bars
        for start_s, peak in self._peaks:
            index = int(start_s / self._duration_s * self._bars)
            index = max(0, min(self._bars - 1, index))
            buckets[index] = max(buckets[index], peak)
        loudest = max(buckets)
        if loudest <= 0:
            return []
        return [value / loudest for value in buckets]


# --------------------------------------------------------------------------
# The timeline
# --------------------------------------------------------------------------


@dataclass
class TrimState:
    """What the rail draws and the export reads.

    `duration` is the source's; `start`/`end` are the range being kept, and
    `cuts` what is left out of the middle of it: from the first time up to
    the second, in order and clear of one another.
    Kept as one object because every readout in the window -- the canvas
    badge, the transport's time, the trim row's sentence, the export
    estimate -- is a different phrasing of these three numbers, and they
    must never disagree.
    """

    duration: float = 0.0
    start: float = 0.0
    end: float = 0.0
    position: float = 0.0
    cuts: list[tuple[float, float]] = field(default_factory=list)
    # The source's own rate: nothing shorter than a frame is a piece of it.
    fps: float = float(tokens.PLAYER_FPS)

    @property
    def segments(self) -> list[tuple[float, float]]:
        """What is kept, piece by piece."""
        least = 0.5 / self.fps
        pieces, at = [], self.start
        for start, end in self.cuts:
            if end <= at or start >= self.end:
                continue
            if start - at > least:
                pieces.append((at, start))
            at = end
        if self.end - at > least:
            pieces.append((at, self.end))
        return pieces

    @property
    def gaps(self) -> list[tuple[float, float]]:
        """What is left out between those."""
        pieces = self.segments
        return [(one[1], two[0]) for one, two in zip(pieces, pieces[1:])]

    @property
    def span(self) -> tuple[float, float]:
        """From the first that is kept to the last. Not `start` and `end`
        where a cut reaches one of them."""
        pieces = self.segments
        return (pieces[0][0], pieces[-1][1]) if pieces else (self.start, self.end)

    def within(self, seconds: float) -> float:
        """How far into what is kept `seconds` of the source is."""
        return sum(
            max(0.0, min(seconds, end) - start) for start, end in self.segments
        )

    def in_gap(self, seconds: float) -> bool:
        """Whether a frame from `seconds` is left out. A frame's own time is
        rounded on its way here, hence the slack."""
        seconds += 0.4 / self.fps
        return any(start <= seconds < end for start, end in self.gaps)

    def cut_out(self, start: float, end: float) -> bool:
        """Leave `start` up to `end` out as well. False, and nothing is,
        where that would leave next to nothing."""
        start, end = max(0.0, start), min(self.duration, end)
        before = self.cuts
        apart = [cut for cut in before if cut[1] < start or cut[0] > end]
        for cut in before:
            if cut not in apart:
                start, end = min(start, cut[0]), max(end, cut[1])
        self.cuts = sorted([*apart, (start, end)])
        if self.kept < tokens.PlayerMetric.MIN_RANGE_S:
            self.cuts = before
            return False
        return True

    @property
    def kept(self) -> float:
        return sum(end - start for start, end in self.segments)

    @property
    def cut(self) -> float:
        return max(0.0, self.duration - self.kept)

    @property
    def trimmed(self) -> bool:
        # A hair of slack: dragging a handle to the very end lands within a
        # rounding error of the duration, and calling that "trimmed" would
        # claim a cut nobody made.
        return bool(self.gaps) or self.kept < self.duration - 0.05

    @property
    def cut_is_reportable(self) -> bool:
        """Whether the cut figure is worth printing.

        `cut` is shown as mm:ss, so anything under a second renders as
        "−00:00 cut" -- a clause that says a cut happened and then reports
        nothing, which reads as a bug. Below a second the trim is real but
        not sayable at this precision, so the clause is left off.
        """
        return self.trimmed and self.cut >= 1.0


class _RailHandle(QWidget):
    """One of the two trim grips.

    A child widget rather than something the rail paints and hit-tests
    itself, so it can carry its own `ew-resize` cursor and its own 14px hit
    area -- 8px of visible bar is not enough to grab.

    Every one of its mouse handlers hands the *global* position back to the
    rail. Deriving the fraction from a position local to this widget is the
    bug the handoff warns about: this widget is 14px wide, so every drag
    would resolve to 0 or 1 and the handle would teleport to whichever end
    it was nearest.
    """

    def __init__(self, kind: str, rail: "TimelineRail"):
        super().__init__(rail)
        self._kind = kind
        self._rail = rail
        self.setFixedWidth(_M.HANDLE_HIT_W)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bar = QRectF(
            (self.width() - _M.HANDLE_W) / 2,
            (self.height() - _M.HANDLE_H) / 2,
            _M.HANDLE_W,
            _M.HANDLE_H,
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(_C.TRIM))
        painter.drawRoundedRect(bar, _M.HANDLE_RADIUS, _M.HANDLE_RADIUS)
        grip = QRectF(bar.center().x() - 1, bar.center().y() - 7, 2, 14)
        painter.setBrush(_rgba(_C.HANDLE_GRIP, 0.5))
        painter.drawRect(grip)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._rail.begin_drag(self._kind, event.globalPosition())
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._rail.drag_to(event.globalPosition())
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._rail.end_drag()
        event.accept()


class TimelineRail(QWidget):
    """Ruler, filmstrip, waveform, veil, range edges and playhead in one paint.

    One widget rather than four stacked ones because they share a single
    horizontal mapping -- a pixel is a time, everywhere in here -- and four
    widgets would each have to be told the same three numbers and kept in
    step. The two handles are the exception, above.
    """

    trim_changed = pyqtSignal()
    scrubbed = pyqtSignal(float)
    # The selected mark's time, dragged in the lane: from, to.
    span_changed = pyqtSignal(float, float)

    def __init__(self, state: TrimState, parent: QWidget | None = None):
        super().__init__(parent)
        self.state = state
        self.setFixedHeight(_M.RAIL_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)

        self._thumbs: dict[int, QPixmap] = {}
        self._peaks: list[float] = []
        self._muted = False
        self._drag: str | None = None
        # Which cut an edge being dragged is of, and where one that is not
        # finished yet starts.
        self._dragged_cut = 0
        self._pending_cut: float | None = None
        # The lane under the rail: the marks' times, and the selected mark's.
        self._lane = False
        self._spans: list[tuple[float, float]] = []
        self._span: tuple[float, float] | None = None
        # Seconds between the press and the start of the bar it is dragging.
        self._held = 0.0

        self._handle_in = _RailHandle("in", self)
        self._handle_out = _RailHandle("out", self)

    # -- what the probes deliver ---------------------------------------

    def set_thumbnail(self, index: int, image: QImage) -> None:
        cell = self._cell_rect(index)
        if cell.width() < 1 or cell.height() < 1:
            # Laid out at zero width (the window has not been shown yet):
            # keep the image at a size the first real paint can scale from
            # rather than dropping it.
            self._thumbs[index] = QPixmap.fromImage(image)
        else:
            self._thumbs[index] = QPixmap.fromImage(
                image.scaled(
                    cell.size().toSize(),
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        self.update()

    def set_peaks(self, peaks: list[float]) -> None:
        self._peaks = peaks
        self.update()

    def clear(self) -> None:
        """Forget the last file's thumbnails and waveform."""
        self._thumbs = {}
        self._peaks = []
        self._muted = False
        self.update()

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        self.update()

    @property
    def has_audio(self) -> bool:
        return bool(self._peaks)

    # -- what is cut out -------------------------------------------------

    def set_pending_cut(self, start: float | None) -> None:
        """A cut from `start` to wherever the playhead gets to."""
        self._pending_cut = start
        self.update()

    def _cut_rect(self, cut: tuple[float, float]) -> QRectF:
        left, right = self.x_for(cut[0]), self.x_for(cut[1])
        return QRectF(left, _M.RULER_H, right - left, self._bottom() - _M.RULER_H)

    def _restore_rect(self, cut: tuple[float, float]) -> QRectF:
        rect = QRectF(0, 0, _M.CUT_RESTORE_D, _M.CUT_RESTORE_D)
        rect.moveCenter(QPointF(self._cut_rect(cut).center().x(), _M.RULER_H + 14))
        # A cut narrower than it, at either end of the rail.
        rect.moveLeft(max(2.0, min(rect.left(), self.width() - rect.width() - 2)))
        return rect

    def _cut_grip(self, pos: QPointF) -> tuple[str, int] | None:
        """What a press at `pos` takes hold of, and of which cut."""
        if not _M.RULER_H <= pos.y() < self._bottom():
            return None
        for index, cut in enumerate(self.state.cuts):
            if self._restore_rect(cut).contains(pos):
                return "restore", index
        for index, cut in enumerate(self.state.cuts):
            rect = self._cut_rect(cut)
            to_left, to_right = abs(pos.x() - rect.left()), abs(pos.x() - rect.right())
            if min(to_left, to_right) <= _M.CUT_GRAB:
                return ("cut-in" if to_left < to_right else "cut-out"), index
        return None

    def _drag_cut(self, seconds: float) -> None:
        state, index = self.state, self._dragged_cut
        # To a frame, so that what is left out is a whole number of them.
        seconds = round(seconds * state.fps) / state.fps
        start, end = state.cuts[index]
        frame = 1 / state.fps
        if self._drag == "cut-in":
            floor = state.cuts[index - 1][1] + frame if index else 0.0
            start = shown = max(floor, min(seconds, end - frame))
        else:
            after = state.cuts[index + 1:index + 2]
            ceiling = after[0][0] - frame if after else state.duration
            end = shown = min(ceiling, max(seconds, start + frame))
        before, state.cuts[index] = state.cuts[index], (start, end)
        if state.kept < _M.MIN_RANGE_S:
            state.cuts[index] = before
            return
        state.position = shown
        self.trim_changed.emit()
        self.scrubbed.emit(shown)

    # -- the marks' times -------------------------------------------------

    def set_lane(self, shown: bool) -> None:
        """Room under the rail for when each mark shows."""
        if shown != self._lane:
            self._lane = shown
            self.setFixedHeight(_M.RAIL_H + (_M.LANE_H if shown else 0))
            self.sync()

    def set_spans(
        self, spans: list[tuple[float, float]], selected: tuple[float, float] | None
    ) -> None:
        self._spans, self._span = spans, selected
        self.update()

    def _lane_bar(self, span: tuple[float, float]) -> QRectF:
        left, right = self.x_for(span[0]), self.x_for(span[1])
        top = self._bottom() + (_M.LANE_H - _M.LANE_BAR_H) / 2
        # Never so thin that there is no seeing it.
        return QRectF(left, top, max(3.0, right - left), _M.LANE_BAR_H)

    def _lane_grip(self, pos: QPointF) -> str | None:
        """What a press at `pos` takes hold of in the lane."""
        if not self._lane or self._span is None or pos.y() < self._bottom():
            return None
        bar = self._lane_bar(self._span)
        to_left, to_right = abs(pos.x() - bar.left()), abs(pos.x() - bar.right())
        if min(to_left, to_right) <= _M.LANE_GRAB:
            return "span-in" if to_left < to_right else "span-out"
        return "span" if bar.left() < pos.x() < bar.right() else None

    def _drag_span(self, seconds: float) -> None:
        start, end = self._span
        length, floor = end - start, _M.MIN_SPAN_S
        if self._drag == "span-in":
            start = max(0.0, min(seconds, end - floor))
            shown = start
        elif self._drag == "span-out":
            end = min(self.state.duration, max(seconds, start + floor))
            shown = end
        else:
            start = max(0.0, min(seconds - self._held, self.state.duration - length))
            end = start + length
            shown = start
        self._span = (start, end)
        self.state.position = shown
        self.span_changed.emit(start, end)
        self.scrubbed.emit(shown)

    # -- geometry -------------------------------------------------------

    def _bottom(self) -> int:
        """Where the rail ends and the lane under it starts."""
        return self.height() - (_M.LANE_H if self._lane else 0)

    def _film_top(self) -> int:
        return _M.RULER_H

    def _film_height(self) -> int:
        # With no audio track the filmstrip takes the waveform's height
        # rather than leaving a dead band -- there is nothing to say there.
        if self.has_audio:
            return _M.FILMSTRIP_H
        return self._bottom() - _M.RULER_H

    def _wave_top(self) -> int:
        return _M.RULER_H + _M.FILMSTRIP_H

    def _cell_rect(self, index: int) -> QRectF:
        cells = _M.FILMSTRIP_CELLS
        width = self.width() / cells
        return QRectF(index * width, self._film_top(), width, self._film_height())

    def x_for(self, seconds: float) -> float:
        if self.state.duration <= 0:
            return 0.0
        return seconds / self.state.duration * self.width()

    def time_at(self, x: float) -> float:
        if self.width() <= 0:
            return 0.0
        fraction = max(0.0, min(1.0, x / self.width()))
        return fraction * self.state.duration

    # -- dragging -------------------------------------------------------

    def begin_drag(self, kind: str, global_pos: QPointF) -> None:
        self._drag = kind
        self.drag_to(global_pos)

    def drag_to(self, global_pos: QPointF) -> None:
        if self._drag is None:
            return
        # Against the rail, always -- never against whatever widget the
        # press landed on. See _RailHandle's docstring.
        local_x = self.mapFromGlobal(global_pos.toPoint()).x()
        seconds = self.time_at(local_x)
        state = self.state
        floor = _M.MIN_RANGE_S

        if self._drag == "in":
            state.start = max(0.0, min(seconds, state.end - floor))
            state.position = state.start
            self.trim_changed.emit()
        elif self._drag == "out":
            state.end = min(state.duration, max(seconds, state.start + floor))
            state.position = state.end
            self.trim_changed.emit()
        elif self._drag.startswith("span"):
            self._drag_span(seconds)
        elif self._drag.startswith("cut"):
            self._drag_cut(seconds)
        else:
            state.position = seconds
            self.scrubbed.emit(seconds)
        self.sync()

    def end_drag(self) -> None:
        self._drag = None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        grip = self._lane_grip(event.position())
        cut = self._cut_grip(event.position())
        if cut is not None and cut[0] == "restore":
            del self.state.cuts[cut[1]]
            self.trim_changed.emit()
        elif cut is not None:
            self._drag, self._dragged_cut = cut
        elif grip is not None:
            # Held where it was pressed: a click on the bar moves nothing.
            self._drag = grip
            self._held = self.time_at(event.position().x()) - self._span[0]
        else:
            self.begin_drag("now", event.globalPosition())
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag is None:
            grip = self._lane_grip(event.position())
            cut = self._cut_grip(event.position())
            self.setCursor(
                Qt.CursorShape.SizeAllCursor if grip == "span"
                else Qt.CursorShape.SizeHorCursor
                if grip or cut is not None and cut[0] != "restore"
                else Qt.CursorShape.PointingHandCursor
            )
        self.drag_to(event.globalPosition())
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.end_drag()
        event.accept()

    # -- layout ---------------------------------------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.sync()

    def sync(self) -> None:
        """Put the handles where the state says, and repaint."""
        top = self._film_top()
        height = self._bottom() - top
        for handle, seconds in (
            (self._handle_in, self.state.start),
            (self._handle_out, self.state.end),
        ):
            x = round(self.x_for(seconds) - _M.HANDLE_HIT_W / 2)
            handle.setGeometry(x, top, _M.HANDLE_HIT_W, height)
            handle.raise_()
        self.update()

    # -- paint ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        body = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        clip = QPainterPath()
        clip.addRoundedRect(body, _M.RAIL_RADIUS, _M.RAIL_RADIUS)
        painter.setClipPath(clip)

        painter.fillRect(self.rect(), QColor(_C.RAIL_BG))
        self._paint_filmstrip(painter)
        if self.has_audio:
            self._paint_waveform(painter)
        self._paint_ruler(painter)
        self._paint_range(painter)
        self._paint_cuts(painter)
        if self._lane:
            self._paint_lane(painter)
        self._paint_playhead(painter)

        painter.setClipping(False)
        painter.setPen(QColor(_C.RAIL_BORDER))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(body, _M.RAIL_RADIUS, _M.RAIL_RADIUS)
        painter.end()

    def _paint_ruler(self, painter: QPainter) -> None:
        painter.setPen(QColor(_C.RULER_RULE))
        painter.drawLine(0, _M.RULER_H, self.width(), _M.RULER_H)
        if self.state.duration <= 0:
            return

        font = _mono_font(9)
        painter.setFont(font)
        second = 0
        while second <= self.state.duration:
            x = self.x_for(second)
            painter.setPen(QColor(_C.TICK))
            painter.drawLine(int(x), _M.RULER_H - 5, int(x), _M.RULER_H)
            painter.setPen(QColor(_C.TICK_FG))
            painter.drawText(
                QRectF(x + 3, 0, 44, _M.RULER_H - 5),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                format_clock(second),
            )
            second += _M.TICK_EVERY_S

    def _paint_filmstrip(self, painter: QPainter) -> None:
        top = self._film_top()
        height = self._film_height()
        pieces = self.state.segments
        for index in range(_M.FILMSTRIP_CELLS):
            cell = self._cell_rect(index)
            centre = self.time_at(cell.center().x())
            inside = any(a <= centre <= b for a, b in pieces)
            # Outside cells dim rather than vanish: the trim has to read at
            # a glance, but what was cut still has to be findable to be
            # dragged back in.
            painter.setOpacity(1.0 if inside else _C.OUTSIDE_OPACITY)

            thumb = self._thumbs.get(index)
            if thumb is not None and not thumb.isNull():
                painter.save()
                painter.setClipRect(cell.toRect())
                target = QRectF(thumb.rect())
                target.moveCenter(cell.center())
                painter.drawPixmap(target.topLeft(), thumb)
                painter.restore()
            else:
                painter.fillRect(cell, QColor(_C.FILM_CELL))

            painter.setPen(_rgba(_C.FILM_SEAM, 0.35))
            painter.drawLine(
                int(cell.right()), top, int(cell.right()), top + height
            )
        painter.setOpacity(1.0)

    def _paint_waveform(self, painter: QPainter) -> None:
        top = self._wave_top()
        height = self._bottom() - top
        bars = len(self._peaks)
        if bars == 0 or height <= 0:
            return
        width = self.width() / bars
        pieces = self.state.segments
        painter.setPen(Qt.PenStyle.NoPen)
        for index, peak in enumerate(self._peaks):
            centre = self.time_at((index + 0.5) * width)
            inside = any(a <= centre <= b for a, b in pieces)
            if self._muted:
                colour = _C.WAVE_MUTED_IN if inside else _C.WAVE_MUTED_OUT
            else:
                colour = _C.WAVE_IN if inside else _C.WAVE_OUT
            bar_h = max(2.0, peak * (height - 4))
            painter.setBrush(QColor(colour))
            painter.drawRoundedRect(
                QRectF(
                    index * width + 0.5,
                    top + (height - bar_h) / 2,
                    max(1.0, width - 1),
                    bar_h,
                ),
                1,
                1,
            )

    def _paint_range(self, painter: QPainter) -> None:
        top = _M.RULER_H
        height = self._bottom() - top
        left = self.x_for(self.state.start)
        right = self.x_for(self.state.end)
        veil = _rgba(_C.OUTSIDE_VEIL, 0.72)
        painter.fillRect(QRectF(0, top, left, height), veil)
        painter.fillRect(QRectF(right, top, self.width() - right, height), veil)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        for x in (left, right):
            painter.fillRect(
                QRectF(x - _M.RANGE_EDGE_W / 2, top, _M.RANGE_EDGE_W, height),
                QColor(_C.TRIM),
            )
        painter.setPen(_rgba(_C.TRIM_INNER, 0.18))
        painter.drawRect(
            QRectF(left + 1, top + 0.5, max(0.0, right - left - 2), height - 1)
        )

    def _paint_cuts(self, painter: QPainter) -> None:
        if self._pending_cut is not None:
            left, right = sorted((self._pending_cut, self.state.position))
            painter.fillRect(
                self._cut_rect((left, right)), _rgba(_C.CUT_PENDING, 0.25)
            )
            edge = self.x_for(self._pending_cut)
            painter.fillRect(
                QRectF(edge - 1, _M.RULER_H, 2, self._bottom() - _M.RULER_H),
                QColor(_C.CUT_EDGE),
            )
        for cut in self.state.cuts:
            rect = self._cut_rect(cut)
            painter.save()
            painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
            painter.fillRect(rect, _rgba(_C.OUTSIDE_VEIL, 0.72))
            painter.setPen(_rgba(_C.CUT_HATCH, 0.45))
            x = rect.left() - rect.height()
            while x < rect.right():
                painter.drawLine(
                    QPointF(x, rect.bottom()), QPointF(x + rect.height(), rect.top())
                )
                x += _M.CUT_HATCH
            painter.restore()
            for x in (rect.left(), rect.right()):
                painter.fillRect(
                    QRectF(x - 1, rect.top(), 2, rect.height()), QColor(_C.CUT_EDGE)
                )
            restore = self._restore_rect(cut)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(_C.CUT_EDGE))
            painter.drawEllipse(restore)
            pen = QPen(QColor(_C.PLAYHEAD_FG))
            pen.setWidthF(1.6)
            painter.setPen(pen)
            cross = restore.adjusted(5, 5, -5, -5)
            painter.drawLine(cross.topLeft(), cross.bottomRight())
            painter.drawLine(cross.topRight(), cross.bottomLeft())

    def _paint_lane(self, painter: QPainter) -> None:
        painter.setPen(QColor(_C.RULER_RULE))
        painter.drawLine(0, self._bottom(), self.width(), self._bottom())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_rgba(_C.LANE_BAR, 0.55))
        for span in self._spans:
            painter.drawRoundedRect(self._lane_bar(span), 3, 3)
        if self._span is not None:
            painter.setBrush(QColor(_C.LANE_BAR_ON))
            painter.drawRoundedRect(self._lane_bar(self._span), 3, 3)

    def _paint_playhead(self, painter: QPainter) -> None:
        x = self.x_for(self.state.position)
        painter.fillRect(
            QRectF(x - _M.PLAYHEAD_W / 2, 0, _M.PLAYHEAD_W, self.height()),
            QColor(_C.PLAYHEAD),
        )

        label = format_timecode(self.state.position)
        font = _mono_font(9.5, 600)
        metrics = QFontMetrics(font)
        width = metrics.horizontalAdvance(label) + 10
        # Kept inside the rail: at either end the flag would otherwise hang
        # off the edge and be clipped by the rounded corner.
        flag_x = max(0.0, min(self.width() - width, x - width / 2))
        flag = QRectF(flag_x, 0, width, 14)

        path = QPainterPath()
        path.addRoundedRect(flag, 4, 4)
        painter.fillPath(path, QColor(_C.PLAYHEAD))
        painter.setFont(font)
        painter.setPen(QColor(_C.PLAYHEAD_FG))
        painter.drawText(flag, int(Qt.AlignmentFlag.AlignCenter), label)


# --------------------------------------------------------------------------
# The floating transport
# --------------------------------------------------------------------------


class _BarButton(QWidget):
    """A 28px control in the transport shell.

    Painted rather than styled for the same reason the flow bars are: this
    sits on a translucent panel, and a `QPushButton` stylesheet cannot give
    it a background that composites over what is behind the bar without
    also fighting `WA_TranslucentBackground`.

    `tone` is the whole state model -- "idle", "on" (the pre-lit play
    button), "accent" (loop and a non-1x speed) or "danger" (muted). Each
    is a background and a foreground; nothing else about the button
    changes.
    """

    clicked = pyqtSignal()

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
        metrics = QFontMetrics(self._font())
        width = 18 + metrics.horizontalAdvance(self._text)
        if self._glyph:
            width += _M.ICON - 1 + 5
        if self._caret:
            width += 12 + 2
        return width

    def _font(self):
        if self._glyph is None and self._text:
            return _mono_font(11.5, 500)
        return _ui_font(11.5, 500)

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
        if self._tone == "on":
            return _rgba(_C.BTN_ON_BG, 0.12), QColor(_C.BTN_ON_FG)
        if self._tone == "accent":
            return _rgba(_C.ACCENT_ON_BG, 0.15), QColor(_C.ACCENT_ON_FG)
        if self._tone == "danger":
            return _rgba(_C.MUTED_BG, 0.20), QColor(_C.MUTED_FG)
        return QColor(Qt.GlobalColor.transparent), QColor(_C.BTN_IDLE_FG)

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

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        background, foreground = self._colours()
        if self._hover and self._tone == "idle":
            background = _rgba(_C.BTN_HOVER_BG, 0.09)
        elif self._hover:
            background = background.lighter(115)
        if background.alpha():
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), _M.BTN_RADIUS, _M.BTN_RADIUS)
            painter.fillPath(path, background)

        x = 9.0 if self._text else (self.width() - _M.ICON) / 2
        if self._glyph:
            pixmap = design.icon(self._glyph, foreground).pixmap(QSize(_M.ICON, _M.ICON))
            painter.save()
            if self._rotate:
                painter.translate(x + _M.ICON / 2, self.height() / 2)
                painter.rotate(self._rotate)
                painter.translate(-_M.ICON / 2, -_M.ICON / 2)
                painter.drawPixmap(0, 0, pixmap)
            else:
                painter.drawPixmap(QPointF(x, (self.height() - _M.ICON) / 2), pixmap)
            painter.restore()
            x += _M.ICON + 5

        if self._text:
            painter.setFont(self._font())
            painter.setPen(foreground)
            width = self.width() - x - (14 if self._caret else 9)
            painter.drawText(
                QRectF(x, 0, width, self.height()),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                self._text,
            )
            x += width

        if self._caret:
            caret = design.icon("chevron", QColor("#8f9689")).pixmap(QSize(12, 12))
            painter.drawPixmap(QPointF(x, (self.height() - 12) / 2), caret)
        painter.end()


class TransportBar(QWidget):
    """The 42px shell that floats over the canvas bottom.

    Same shape as the annotate bar in `review.py` so that someone who has
    used the image editor recognises this instantly -- the handoff is
    explicit that only the middle of the window should feel new.
    """

    play_toggled = pyqtSignal()
    stepped = pyqtSignal(int)
    mute_toggled = pyqtSignal()
    loop_toggled = pyqtSignal()
    speed_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedHeight(_M.BAR_H)

        row = QHBoxLayout(self)
        row.setContentsMargins(_M.BAR_PAD, _M.BAR_PAD, _M.BAR_PAD, _M.BAR_PAD)
        row.setSpacing(_M.BAR_GAP)

        # Play is the only pre-lit control: it is what the bar is for, and
        # a bar of uniformly idle buttons gives the eye nowhere to land.
        self.play_button = _BarButton("play", tone="on")
        self.play_button.clicked.connect(self.play_toggled)
        row.addWidget(self.play_button)

        self.back_button = _BarButton("chevron", rotate=90)
        self.back_button.clicked.connect(lambda: self.stepped.emit(-1))
        row.addWidget(self.back_button)

        self.forward_button = _BarButton("chevron", rotate=-90)
        self.forward_button.clicked.connect(lambda: self.stepped.emit(1))
        row.addWidget(self.forward_button)

        row.addWidget(self._separator())

        self.time_label = QLabel("00:00.00 / 00:00")
        self.time_label.setFont(_mono_font(12, 500))
        self.time_label.setStyleSheet(f"color: {_C.TIME_FG}; background: transparent;")
        row.addWidget(self.time_label)

        row.addWidget(self._separator())

        self.mute_button = _BarButton("speaker")
        self.mute_button.clicked.connect(self.mute_toggled)
        row.addWidget(self.mute_button)

        # Loop starts on: you are judging a short clip, and a clip that
        # stops dead after two seconds cannot be judged.
        self.loop_button = _BarButton("redo", text="Loop", tone="accent")
        self.loop_button.clicked.connect(self.loop_toggled)
        row.addWidget(self.loop_button)

        self.speed_button = _BarButton(None, text="1×", caret=True)
        self.speed_button.clicked.connect(self.speed_requested)
        row.addWidget(self.speed_button)

    @staticmethod
    def _separator() -> QWidget:
        line = QWidget()
        line.setFixedWidth(11)
        line.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        def paint(event, widget=line):
            painter = QPainter(widget)
            painter.fillRect(
                QRectF(5, (widget.height() - 20) / 2, 1, 20),
                _rgba(_C.BAR_SEP, 0.12),
            )
            painter.end()

        line.paintEvent = paint
        return line

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(body, _M.BAR_RADIUS, _M.BAR_RADIUS)
        painter.fillPath(path, _rgba(_C.BAR_BG, 0.94))
        painter.setPen(_rgba(_C.BAR_BORDER, 0.10))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.end()


# --------------------------------------------------------------------------
# The canvas
# --------------------------------------------------------------------------


# Between the picture and the edges of the canvas, at its largest.
_CANVAS_MARGIN = 48


class VideoCanvas(InkCanvas):
    """The workspace, the video frame on it with its ink, and the paused
    overlay.

    Paints the frame itself out of a `QVideoSink` rather than hosting a
    `QVideoWidget`: see the module docstring. The practical consequence is
    that everything the design floats over the picture -- the two badges,
    the transport, the pause badge -- is an ordinary sibling or a later
    brush stroke, with no native surface to punch through.

    The frame treatment is deliberately the one `review.ImageCanvas` gives
    a screenshot: fit-to-canvas, zoom on top of that, 1px border, soft
    shadow, 7px ring. A recording and a screenshot are the same kind of
    object sitting on the same kind of table.

    Marks are in the video's own pixels, and on every frame the frames go by
    under them, or on those of their own `span`.
    """

    clicked = pyqtSignal()
    # What floats over it is placed by hand.
    resized = pyqtSignal()
    # The crop being set has been dragged.
    crop_dragged = pyqtSignal()

    def __init__(self, store: MarkStore, parent: QWidget | None = None):
        # First, for a resize can arrive before the rest is built.
        self._frame: QImage | None = None
        # When in the file that frame is from, in seconds.
        self._shown_at = 0.0
        self._source_size = QSize(0, 0)
        self._zoom = 100
        self._paused = True
        self._floor = _CANVAS_MARGIN
        # The part of the picture that is kept, in the video's own pixels;
        # and the one being set, while one is.
        self._crop: QRect | None = None
        self._cropping: QRectF | None = None
        # A drag of that: by which handle ("" for all of it, "new" for
        # another), from where, and what it was.
        self._crop_grip: tuple[str, QPointF, QRectF] | None = None
        super().__init__(store, parent)

    # -- state ----------------------------------------------------------

    def set_frame(self, image: QImage, at: float = 0.0) -> None:
        self._frame = image
        self._shown_at = at
        if image is not None and not image.isNull():
            self._source_size = image.size()
        self.update()

    def set_source_size(self, size: QSize) -> None:
        self._source_size = size
        self.update()

    def clear(self) -> None:
        """Back to no picture, ready for another file."""
        self._drop_document()
        self._frame = None
        self._source_size = QSize(0, 0)
        self._zoom = 100
        self._crop = self._cropping = self._crop_grip = None
        self.update()

    @property
    def source_size(self) -> QSize:
        return self._source_size

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self.update()

    @property
    def zoom(self) -> int:
        return self._zoom

    def set_zoom(self, percent: int) -> None:
        low, high, _step = _M.ZOOM_STEPS
        self._zoom = max(low, min(percent, high))
        self.update()

    @property
    def shown_at(self) -> float:
        return self._shown_at

    def _showing(self, mark: Shape) -> bool:
        return mark.shows_at(self._shown_at)

    def current_frame(self) -> QImage | None:
        """The frame under the playhead, without its ink."""
        return self._frame

    def marked_frame(self) -> QImage | None:
        """The frame under the playhead as it looks -- what "Current frame
        as PNG" saves."""
        if not self._has_frame():
            return self._frame
        picture = self.rendered_image()
        return picture if self._crop is None else picture.copy(self._crop)

    def set_floor(self, height: float) -> None:
        """Keep the picture `height` clear of the bottom of the canvas, so
        that the bars over it while drawing cover none of it."""
        self._floor = max(height, _CANVAS_MARGIN)
        self.update()

    def set_annotating(self, annotating: bool) -> None:
        super().set_annotating(annotating)
        if not annotating:
            self.end_drag()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.resized.emit()

    # -- cropping -------------------------------------------------------

    @property
    def crop(self) -> QRect | None:
        return self._crop

    @property
    def pending_crop(self) -> QRect | None:
        """The crop being set, in whole pixels, or None while none is.

        Even ones: a video's colour is kept for every other pixel, and H.264
        takes no odd width or height. The far edge may be odd where it is
        the picture's own.
        """
        if self._cropping is None:
            return None
        size = self._source_size
        left, right = (
            min(round(edge / 2) * 2, size.width())
            for edge in (self._cropping.left(), self._cropping.right())
        )
        top, bottom = (
            min(round(edge / 2) * 2, size.height())
            for edge in (self._cropping.top(), self._cropping.bottom())
        )
        # As it is where the far edge is dragged up to it.
        if self._cropping.right() >= size.width() - 1:
            right = size.width()
        if self._cropping.bottom() >= size.height() - 1:
            bottom = size.height()
        return QRect(left, top, right - left, bottom - top)

    def is_cropping(self) -> bool:
        return self._cropping is not None

    def begin_crop(self) -> None:
        """Show all of the picture, with the part that is kept to drag."""
        self._cropping = QRectF(self._crop or self._whole())
        self.setMouseTracking(True)
        self.update()

    def end_crop(self, apply: bool) -> None:
        if self._cropping is None:
            return
        if apply:
            crop = self.pending_crop
            self._crop = None if crop == self._whole() else crop
        self._cropping = self._crop_grip = None
        self._set_tool_cursor()
        self.update()

    def crop_to_whole(self) -> None:
        self._cropping = QRectF(self._whole())
        self.update()
        self.crop_dragged.emit()

    def _whole(self) -> QRect:
        return QRect(QPoint(0, 0), self._source_size)

    def _view(self) -> QRect:
        """The part of the picture that is on screen."""
        if self._cropping is not None or self._crop is None:
            return self._whole()
        return self._crop

    def _crop_grip_at(self, position: QPointF) -> str | None:
        """What a press at `position` (the video's pixels) takes hold of."""
        reach = _M.CROP_REACH / (self._scale() or 1.0)
        near = {
            name: (point - position).manhattanLength()
            for name, point in markedit.box_handles(self._cropping).items()
        }
        name = min(near, key=near.get)
        if near[name] <= reach:
            return name
        # With all of it kept there is nowhere to move it: a drag is then a
        # new one, which is the first thing anyone tries.
        if self.pending_crop != self._whole() and self._cropping.contains(position):
            return ""
        return "new" if QRectF(self._whole()).contains(position) else None

    def _drag_crop(self, position: QPointF) -> None:
        grip, pressed, before = self._crop_grip
        whole = QRectF(self._whole())
        inside = QPointF(
            max(0.0, min(position.x(), whole.width())),
            max(0.0, min(position.y(), whole.height())),
        )
        if grip == "new":
            box = markedit.box_of(pressed, inside)
        elif grip:
            box = markedit.box_resized(before, grip, inside)
        else:
            by = position - pressed
            box = before.translated(
                max(-before.left(), min(by.x(), whole.right() - before.right())),
                max(-before.top(), min(by.y(), whole.bottom() - before.bottom())),
            )
        least = min(_M.MIN_CROP_PX, whole.width(), whole.height())
        if box.width() >= least and box.height() >= least:
            self._cropping = box
            self.update()
            self.crop_dragged.emit()

    def _paint_crop(self, painter: QPainter) -> None:
        whole = self.video_rect()
        kept = QRectF(
            self._to_widget(self._cropping.topLeft()),
            self._to_widget(self._cropping.bottomRight()),
        )
        outside = QPainterPath()
        outside.addRect(whole)
        hole = QPainterPath()
        hole.addRect(kept)
        painter.fillPath(outside.subtracted(hole), _rgba(_C.CROP_SCRIM, 0.62))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QColor(tokens.Color.ACCENT))
        painter.drawRect(kept)
        painter.setPen(QColor(tokens.Color.ACCENT_FG))
        painter.setBrush(QColor(tokens.Color.ACCENT))
        half = _M.CROP_HANDLE / 2
        for point in markedit.box_handles(kept).values():
            painter.drawEllipse(point, half, half)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._cropping is None:
            super().mouseMoveEvent(event)
            return
        position = self.to_image(event.position())
        if not event.buttons() & Qt.MouseButton.LeftButton:
            self._crop_grip = None
            grip = self._crop_grip_at(position)
            self.setCursor(
                Qt.CursorShape.ArrowCursor if grip is None
                else Qt.CursorShape.SizeAllCursor if grip == ""
                else markedit.cursor(grip)
            )
        elif self._crop_grip is not None:
            self._drag_crop(position)

    def _has_frame(self) -> bool:
        return self._frame is not None and not self._frame.isNull()

    def _document(self) -> QImage:
        return self._frame if self._frame is not None else QImage()

    def document_rect(self) -> QRectF:
        # All of the picture, the cropped-off part too: marks are in pixels
        # of the whole of it.
        shown, view, scale = self.video_rect(), self._view(), self._scale()
        return QRectF(
            shown.topLeft() - QPointF(view.topLeft()) * scale,
            QSizeF(self._source_size) * scale,
        )

    # -- geometry -------------------------------------------------------

    def _scale(self) -> float:
        if self._source_size.isEmpty():
            return 1.0
        available_w = max(1, self.width() - 2 * _CANVAS_MARGIN)
        available_h = max(1, self.height() - _CANVAS_MARGIN - self._floor)
        fit = min(
            available_w / self._view().width(),
            available_h / self._view().height(),
            1.0,
        )
        return fit * (self._zoom / 100)

    def video_rect(self) -> QRectF:
        """Where the picture is on the canvas: the part of it that shows."""
        if self._source_size.isEmpty():
            return QRectF()
        scale = self._scale()
        width = self._view().width() * scale
        height = self._view().height() * scale
        middle = (self.height() + _CANVAS_MARGIN - self._floor) / 2
        return QRectF((self.width() - width) / 2, middle - height / 2, width, height)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._cropping is not None:
            position = self.to_image(event.position())
            grip = self._crop_grip_at(position)
            if event.button() == Qt.MouseButton.LeftButton and grip is not None:
                self._crop_grip = (grip, position, QRectF(self._cropping))
            event.accept()
            return
        # No frame on screen yet is nothing to draw on.
        if self._has_frame() or not self._annotating:
            super().mousePressEvent(event)
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._cropping is not None:
            self._crop_grip = None
        elif self._annotating:
            super().mouseReleaseEvent(event)
        elif self.video_rect().contains(event.position()):
            self.clicked.emit()
        event.accept()

    # -- paint ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        from PyQt6.QtGui import QRadialGradient

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        _kind, (cx, cy), radius, stops = tokens.Gradient.WORKSPACE
        gradient = QRadialGradient(
            self.width() * cx, self.height() * cy, self.width() * radius
        )
        for position, colour in stops:
            gradient.setColorAt(position, QColor(colour))
        painter.fillRect(self.rect(), gradient)

        rect = self.video_rect()
        if rect.isEmpty():
            painter.end()
            return

        # Shadow, then ring, then picture -- the ring only reads as a halo
        # when it sits under the 1px stroke, the same order review.py uses.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 90))
        painter.drawRoundedRect(rect.adjusted(-2, 6, 2, 14), 10, 10)
        painter.setBrush(_rgba("#ffffff", 0.02))
        painter.drawRoundedRect(
            rect.adjusted(-_M.FRAME_RING, -_M.FRAME_RING, _M.FRAME_RING, _M.FRAME_RING),
            5,
            5,
        )

        if self._has_frame():
            painter.save()
            if self._crop is not None and self._cropping is None:
                painter.setClipRect(rect)
            self.paint_document(painter)
            painter.restore()
        else:
            painter.fillRect(rect, QColor("#101216"))

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QColor(tokens.Win.IMAGE_BORDER))
        painter.drawRect(rect)

        # Not while drawing: the dim and the badge are over what is drawn on.
        if self._cropping is not None:
            self._paint_crop(painter)
        elif self._paused and not self._annotating:
            self._paint_paused(painter, rect)
        painter.end()

    def _paint_paused(self, painter: QPainter, rect: QRectF) -> None:
        painter.fillRect(rect, _rgba(_C.PAUSE_SCRIM, 0.28))
        diameter = _M.PLAY_OVERLAY_D
        badge = QRectF(0, 0, diameter, diameter)
        badge.moveCenter(rect.center())
        painter.setBrush(_rgba(_C.PAUSE_BADGE_BG, 0.82))
        painter.setPen(_rgba(_C.PAUSE_BADGE_EDGE, 0.16))
        painter.drawEllipse(badge)
        glyph = design.icon("play", QColor(_C.PAUSE_BADGE_FG)).pixmap(QSize(30, 30))
        painter.drawPixmap(
            QPointF(badge.center().x() - 13, badge.center().y() - 15), glyph
        )


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------

# snipux does not depend on ffmpeg and never requires it. It *uses* one if
# the system already has it, because the difference is large and visible:
# with it, "Export MP4" is real H.264 that plays in a browser, and GIF and
# trimmed WebM become possible at all. Without it everything still works,
# one codec down. Detected at runtime, verified by asking the binary what
# it can encode, and cached -- never assumed from its presence on PATH,
# since a minimal build may carry none of the encoders that matter.
_FFMPEG_NEEDS = ("libx264", "libvpx-vp9", "gif")
_ffmpeg_cache: "str | None | object" = None
_UNPROBED = object()
_ffmpeg_cache = _UNPROBED


def system_ffmpeg() -> str | None:
    """Path to a system ffmpeg that can encode what the menu offers, or None.

    Probed once per process. `-encoders` is a ~100ms subprocess and the
    answer cannot change while snipux runs, so paying for it lazily on the
    first export or menu open costs nothing at startup.
    """
    global _ffmpeg_cache
    if _ffmpeg_cache is not _UNPROBED:
        return _ffmpeg_cache

    _ffmpeg_cache = None
    binary = shutil.which("ffmpeg")
    if binary is None:
        return None
    try:
        listing = subprocess.run(
            [binary, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        # A binary that will not answer is a binary we will not rely on.
        return None
    if all(f" {name} " in listing for name in _FFMPEG_NEEDS):
        _ffmpeg_cache = binary
    return _ffmpeg_cache


def reset_ffmpeg_probe() -> None:
    """Forget the cached probe. For tests, which need both worlds."""
    global _ffmpeg_cache
    _ffmpeg_cache = _UNPROBED
    _constant_rate_flag.cache_clear()


def _ffmpeg_says_it_is(binary: str) -> str:
    try:
        return subprocess.run(
            [binary, "-hide_banner", "-version"], capture_output=True, text=True, timeout=10
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


# "ffmpeg version 4.4.2-0ubuntu0.22.04.1 Copyright ..."
_FFMPEG_VERSION = re.compile(r"^ffmpeg version n?(\d+)\.(\d+)")


@functools.lru_cache(maxsize=None)
def _constant_rate_flag(binary: str) -> str:
    """What this ffmpeg calls the option that makes the output constant rate.

    `-fps_mode` arrived in 5.1; before it -- Ubuntu 22.04 ships 4.4, which
    refuses the new name outright -- it was `-vsync`, which newer ones are
    dropping. A version that is not a number is a build from git, so new.
    """
    version = _FFMPEG_VERSION.match(_ffmpeg_says_it_is(binary))
    if version is not None and (int(version[1]), int(version[2])) < (5, 1):
        return "-vsync"
    return "-fps_mode"


def _part_path(destination: Path) -> Path:
    """Where an export is written until it is whole. Beside the real name,
    so the rename is instant, and keeping its suffix last, which is where
    ffmpeg and Qt both read the container from."""
    return destination.with_name(f"{destination.stem}.part{destination.suffix}")


def _free_path(candidate: Path) -> Path:
    """`candidate`, or "name 2", "name 3"... when it is taken."""
    stem, index = candidate.stem, 2
    while candidate.exists():
        candidate = candidate.with_name(f"{stem} {index}{candidate.suffix}")
        index += 1
    return candidate


def _frame_at(seconds: float, fps: float) -> int:
    """The number of the frame on screen at `seconds`. The slack is for a
    frame's own time, which is rarely a whole number of milliseconds."""
    return max(0, int(seconds * fps + 0.1))


def _mid_frame_ms(frame: int, fps: float) -> int:
    """Where to seek to show `frame`. Its middle: a player counts whole
    milliseconds, so a seek to a frame's first instant rounds to just
    before it and shows the one ahead of it."""
    return round((frame + 0.5) / fps * 1000)


# What cannot be written without a system ffmpeg, measured rather than
# assumed: `QMediaFormat` reports encoders the bundled FFmpeg (LGPL) does not
# have, and for VP8 and VP9 it has none at all. So a WebM that has to be
# encoded stays in the menu, disabled, saying why. A missing row reads as a
# bug; a greyed row with a reason reads as a limit. GIF is `gif.py`'s.
EXPORT_UNAVAILABLE = {
    "webm": "Needs ffmpeg to re-encode",   # only when trimmed; see below
}


def export_availability(
    trimmed: bool, *, ffmpeg: bool | None = None, webm_needs_encoding: bool | None = None
) -> dict[str, str]:
    """Format id -> why it is unavailable. Absent means available.

    With a system ffmpeg every format the design offers is reachable, so
    the answer is "nothing is unavailable" and the menu is the one the
    handoff drew.

    Without one, WebM is the interesting case: untrimmed it is a straight
    copy of what was recorded, which always works and needs no encoder at
    all, and trimmed it would need one Qt does not carry. So its
    availability depends on the trim, which is exactly what the handoff's
    own note ("no re-encode when untrimmed") is describing.

    `webm_needs_encoding` is that same question asked properly. A trim is
    one reason a WebM has to be encoded; a recording that is not a WebM to
    begin with (gpu-screen-recorder writes MP4) is another, and so is
    dropping its sound. None keeps the old answer, "only when trimmed".

    `ffmpeg=None` asks the system; the tests pass it explicitly so both
    worlds are covered on any machine.
    """
    if ffmpeg is None:
        ffmpeg = system_ffmpeg() is not None
    if ffmpeg:
        return {}
    if webm_needs_encoding is None:
        webm_needs_encoding = trimmed
    if webm_needs_encoding:
        return {"webm": EXPORT_UNAVAILABLE["webm"]}
    return {}


@dataclass
class InkLayer:
    """One thing for ffmpeg to lay over a video: a picture with nothing but
    ink in it, or a mark that needs the pixels of the frame it is on and the
    part of the frame that is."""

    picture: QImage | None = None
    mark: Shape | None = None
    rect: QRect | None = None
    # When it is there, in seconds of the source. None is always.
    span: tuple[float, float] | None = None


def _spotlights_by_time(spotlights: list[Shape]) -> list[tuple[tuple | None, list[Shape]]]:
    """The times between which the same `spotlights` are on, and which."""
    if all(mark.span == spotlights[0].span for mark in spotlights):
        return [(spotlights[0].span, spotlights)]
    always = (0.0, _FOREVER_S)
    edges = sorted({edge for mark in spotlights for edge in mark.span or always})
    return [
        ((start, end), on)
        for start, end in zip(edges, edges[1:])
        if (on := [mark for mark in spotlights if mark.shows_at(start)])
    ]


def ink_layers(marks: list[Shape], size: QSize) -> list[InkLayer]:
    """`marks` as what ffmpeg can lay over a video `size` pixels big, bottom
    first."""
    layers: list[InkLayer] = []
    run: list[Shape] = []
    span: tuple[float, float] | None = None

    def flush() -> None:
        if run:
            picture = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
            picture.fill(Qt.GlobalColor.transparent)
            layers.append(InkLayer(render(picture, run), span=span))
            run.clear()

    def ink(ones: list[Shape], when: tuple[float, float] | None) -> None:
        nonlocal span
        if when != span:
            flush()
            span = when
        run.extend(ones)

    spotlights = [mark for mark in marks if isinstance(mark, Spotlight)]
    dims = _spotlights_by_time(spotlights) if spotlights else []
    for mark in marks:
        if isinstance(mark, (Blur, Pixelate)):
            rect = mark.pixel_rect(QRect(QPoint(0, 0), size))
            if rect is not None:
                flush()
                layers.append(InkLayer(mark=mark, rect=rect, span=mark.span))
        elif isinstance(mark, Spotlight):
            # All that are on at once where the first of them is, one dim
            # with several holes, as `render` has them. It only ever adds
            # ink to the ones it gets.
            for when, on in dims:
                if on[0] is mark:
                    ink(on, when)
        else:
            ink([mark], mark.span)
    flush()
    return layers


def ink_graph(layers: list[InkLayer], seek: float = 0.0) -> tuple[str, str]:
    """ffmpeg's filter graph for `ink_layers`, whose pictures are its inputs
    from 1 up, and the label of what comes out. The video's own time starts
    at `seek` seconds of the source, which is what a layer's span is in.

    In RGB throughout: in the video's own 4:2:0 an overlay or a crop can
    only start on an even pixel, and what a blur is there to cover would
    show past its edge.
    """
    steps = ["[0:v]format=gbrp[v0]"]
    pictures = 0
    for number, layer in enumerate(layers):
        below, out = f"[v{number}]", f"[v{number + 1}]"
        when = ""
        if layer.span is not None:
            start, end = (edge - seek for edge in layer.span)
            when = f":enable='gte(t,{start:.4f})*lt(t,{end:.4f})'"
        if layer.picture is not None:
            pictures += 1
            steps.append(f"{below}[{pictures}:v]overlay=format=gbrp{when}{out}")
            continue
        mark, rect = layer.mark, layer.rect
        small_w, small_h = mark.sample_size(rect)
        # The same shrink and stretch as `ObscuringShape.apply`.
        back = "neighbor" if isinstance(mark, Pixelate) else "bilinear"
        steps.append(f"{below}split[b{number}][c{number}]")
        steps.append(
            f"[c{number}]crop={rect.width()}:{rect.height()}:{rect.x()}:{rect.y()},"
            f"scale={small_w}:{small_h}:flags=area,"
            f"scale={rect.width()}:{rect.height()}:flags={back}[p{number}]"
        )
        steps.append(
            f"[b{number}][p{number}]overlay={rect.x()}:{rect.y()}:format=gbrp{when}{out}"
        )
    return ";".join(steps), f"[v{len(layers)}]"


class FfmpegExporter(QObject):
    """Writes the trimmed range with the system ffmpeg. Never touches the source.

    Preferred over `Exporter` whenever `system_ffmpeg()` finds one, because
    it is the difference between an MP4 that plays in a browser and one
    that does not (on Linux), because it is faster than the clip plays, and
    because a re-encoded WebM is not reachable any other way. `Exporter`
    remains the fallback and is not going away:
    ffmpeg is an optional convenience, never a requirement.

    Runs as a `QProcess` rather than a blocking `subprocess`, so the window
    keeps painting and the footer can report progress -- ffmpeg's own
    `-progress pipe:1` reports `out_time_us` against the range being
    written, which is exactly the fraction wanted.
    """

    progressed = pyqtSignal(float)
    finished = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(
        self,
        source: Path,
        destination: Path,
        state: TrimState,
        format_id: str,
        *,
        muted: bool,
        binary: str,
        fps: float = tokens.PLAYER_FPS,
        marks: list[Shape] = (),
        size: QSize = QSize(),
        has_sound: bool = True,
        crop: QRect | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._source = source
        self._destination = destination
        # What is drawn on it, in its own pixels, and how many of those
        # there are.
        self._layers = ink_layers(list(marks), size) if marks else []
        self._ink_files: list[Path] = []
        self._crop = crop
        self._part = _part_path(destination)
        self._format = format_id
        # Asked only where the sound is cut up too: a track that is not
        # there cannot be named to a filter.
        self._has_sound = has_sound and not muted and format_id != "gif"
        self._muted = muted
        self._binary = binary
        # A GNOME screencast declares `r_frame_rate=1000/1` -- a millisecond
        # timebase, not a thousand frames a second -- with no average rate
        # at all. Copied through, that made ffmpeg duplicate ~31 real frames
        # into 1,455 and stamp the output as 1000fps: a file every player
        # has to work around. Anything outside a plausible range is not a
        # frame rate, it is a timebase, and gets replaced.
        self._fps = fps if 1 <= fps <= 120 else float(tokens.PLAYER_FPS)
        # Cut between frames: a little before the ones the range starts and
        # ends on. Both are times rounded on their way here, and a cut a
        # hair past a frame's own time leaves that frame out. Just under
        # half a frame, because at half the constant-rate output cannot say
        # which slot the first frame goes in, and fills two with it.
        before = 0.4 / self._fps
        start, end = state.span
        self._seek = max(0.0, start - before)
        end = end if end >= state.duration - before else end - before
        # What is left out, and how much is not, in the time ffmpeg has
        # after that seek: the source's, from the in-point.
        self._gaps = [
            (first - before - self._seek, last - before - self._seek)
            for first, last in state.gaps
        ]
        self._reach = end - self._seek
        self._duration = max(
            0.05, self._reach - sum(last - first for first, last in self._gaps)
        )
        # Nothing cut, and the container the recording is already in: every
        # video frame the export would hold is one the file already has.
        # Only then -- a copy can start and end on keyframes alone, so a
        # trim copied would not land where the handles were put. In
        # practice this is "the same clip without its sound", since the
        # window writes nothing at all when the sound is kept too.
        self._copies_video = (
            format_id in ("mp4", "webm")
            and source.suffix.lower() == f".{format_id}"
            and not state.trimmed
            and not self._layers
            and crop is None
        )
        self._process = None
        self._done = False
        self._tail: list[str] = []
        self._diagnosis = ""

    def _copy_arguments(self) -> list[str]:
        """The whole source with its video stream untouched: no seek, no
        filter and no frame rate, none of which a copied stream can take.
        Seconds instead of the clip's own length, and no generation lost.
        """
        args = ["-hide_banner", "-nostdin", "-y", "-i", str(self._source),
                "-c:v", "copy"]
        args += ["-an"] if self._muted else ["-c:a", "copy"]
        if self._format == "mp4":
            args += ["-movflags", "+faststart"]
        return args + ["-progress", "pipe:1", "-nostats", str(self._part)]

    def _arguments(self) -> list[str]:
        if self._copies_video:
            return self._copy_arguments()
        # `-ss` before `-i` seeks by keyframe, which is fast; the re-encode
        # that follows is what makes the cut land on the exact frame, so
        # there is no accuracy to trade away here.
        args = ["-hide_banner", "-nostdin", "-y",
                "-ss", f"{self._seek:.3f}", "-i", str(self._source)]
        # Before any option of the output's: what follows one input and is
        # ahead of another is read as the second one's.
        for path in self._ink_files:
            args += ["-i", str(path)]
        args += ["-t", f"{self._duration:.3f}"]

        filters = ""
        if self._format == "mp4":
            # H.264 in yuv420p cannot encode an odd width or height, and
            # a snip is whatever rectangle was dragged -- the first real
            # recording tried here was 983x680 and libx264 refused it
            # outright. Rounding DOWN to even loses at most one row or
            # column of pixels; rounding up would invent one.
            filters = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
            args += [
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                # yuv420p rather than whatever the source was: it is the
                # only chroma layout every browser and phone decodes.
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            ]
            args += ["-an"] if self._muted else ["-c:a", "aac", "-b:a", "128k"]
        elif self._format == "webm":
            args += ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0",
                     # VP9 is slow by default; `good`/4 is the usual
                     # sane-quality-in-finite-time pairing for a short clip.
                     "-row-mt", "1", "-deadline", "good", "-cpu-used", "4"]
            args += ["-an"] if self._muted else ["-c:a", "libopus", "-b:a", "128k"]
        elif self._format == "gif":
            # Two passes in one command: a palette generated from this clip
            # beats the fixed 216-colour web palette by a wide margin, and a
            # screen recording is mostly flat colour where the difference is
            # most visible. 15fps and 640px wide because the menu's own note
            # says GIF is big above ten seconds and this is where that is
            # kept honest.
            # Never wider than the clip: a small snip blown up to 640 was
            # both bigger and blurrier than what was recorded.
            filters = ("fps=15,scale='min(640,iw)':-1:flags=lanczos,split[a][b];"
                       "[a]palettegen=stats_mode=diff[p];"
                       "[b][p]paletteuse=dither=bayer:bayer_scale=5")
            args += ["-loop", "0", "-an"]
        else:
            raise ValueError(f"ffmpeg does not handle {self._format!r} here")

        if self._crop is not None:
            # Exactly: rounded to what the colour is kept for, as a crop is
            # otherwise, it would not be the part that was chosen.
            at = self._crop
            cropped = f"crop={at.width()}:{at.height()}:{at.x()}:{at.y()}:exact=1"
            filters = f"{cropped},{filters}" if filters else cropped
        if self._layers or self._gaps:
            graph, picture, steps = "", "[0:v]", []
            if self._layers:
                graph, picture = ink_graph(self._layers, self._seek)
                graph += ";"
                # Back out of the ink's RGB for the encoder to choose from
                # what it can take: VP9 would keep it, in a profile browsers
                # refuse.
                if self._format != "gif":
                    filters = f"{filters},format=yuv420p" if filters else "format=yuv420p"
            if self._gaps:
                steps.append(self._picture_cuts())
            if filters:
                steps.append(filters)
            graph += f"{picture}{','.join(steps)}[out]"
            sound = "0:a?"
            if self._gaps and self._has_sound:
                graph += f";{self._sound_cuts()}[sound]"
                sound = "[sound]"
            args += ["-filter_complex", graph, "-map", "[out]"]
            if not self._gaps or self._has_sound:
                args += ["-map", sound]
        elif filters:
            args += ["-vf", filters]

        if self._format != "gif":
            # GIF sets its own rate inside the filter graph.
            args += [
                _constant_rate_flag(self._binary), "cfr", "-r", f"{self._fps:g}"
            ]
        return args + ["-progress", "pipe:1", "-nostats", str(self._part)]

    def _picture_cuts(self) -> str:
        """The frames in no gap, each moved up by the gaps before it."""
        inside = "+".join(f"gte(t,{a:.4f})*lt(t,{b:.4f})" for a, b in self._gaps)
        passed = "+".join(f"gte(T,{b:.4f})*{b - a:.4f}" for a, b in self._gaps)
        return f"select='not({inside})',setpts='PTS-({passed})/TB'"

    def _sound_cuts(self) -> str:
        """The sound between the same times, end to end. Made gapless first,
        for what is joined is counted in samples from here on."""
        starts = [0.0, *(b for _a, b in self._gaps)]
        ends = [*(a for a, _b in self._gaps), self._reach]
        count = len(starts)
        steps = [
            "[0:a]aresample=async=1:first_pts=0,asplit="
            + str(count) + "".join(f"[s{n}]" for n in range(count))
        ]
        steps += [
            f"[s{n}]atrim={a:.4f}:{b:.4f},asetpts=PTS-STARTPTS[t{n}]"
            for n, (a, b) in enumerate(zip(starts, ends))
        ]
        pieces = "".join(f"[t{n}]" for n in range(count))
        return ";".join(steps) + f";{pieces}concat=n={count}:v=0:a=1"

    def start(self) -> None:
        from PyQt6.QtCore import QProcess

        try:
            self._write_ink()
        except OSError as exc:
            self._fail(f"could not write {self._destination.name}: {exc}")
            return
        self._process = QProcess(self)
        hostenv.apply_to_qprocess(self._process)
        self._process.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        self._process.readyReadStandardOutput.connect(self._read_progress)
        self._process.readyReadStandardError.connect(self._read_errors)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        self._process.start(self._binary, self._arguments())

    def _on_error(self, error) -> None:
        # Only a start that failed: a crash is followed by `finished`, which
        # reports it, and reporting it twice failed the export after it too.
        from PyQt6.QtCore import QProcess

        if error == QProcess.ProcessError.FailedToStart:
            self._fail("ffmpeg could not be started")

    def cancel(self) -> None:
        """Stop writing and leave nothing behind. Emits nothing: whoever
        cancelled knows."""
        if self._done:
            return
        self._done = True
        process = self._process
        if process is not None:
            process.kill()
            # So that the file is closed, and can be deleted on Windows.
            process.waitForFinished(2000)
        self._remove_part()

    def _write_ink(self) -> None:
        """Each layer of ink as a PNG, for ffmpeg to lay over the video.
        Beside the file being written: that folder is the one both of us can
        be sure to reach, where a sandboxed ffmpeg has a /tmp of its own."""
        pictures = [
            layer.picture for layer in self._layers if layer.picture is not None
        ]
        for number, picture in enumerate(pictures):
            path = self._part.with_name(f"{self._part.stem}.ink{number}.png")
            self._ink_files.append(path)
            if not picture.save(str(path), "PNG"):
                raise OSError(f"{path.name} could not be written")

    def _remove_part(self) -> None:
        for path in (self._part, *self._ink_files):
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                log.note(f"Note: {path} could not be deleted: {exc}")

    def _fail(self, reason: str) -> None:
        if self._done:
            return
        self._done = True
        self._remove_part()
        self.failed.emit(reason)

    def _read_progress(self) -> None:
        text = bytes(self._process.readAllStandardOutput()).decode("utf-8", "replace")
        for line in text.splitlines():
            key, _, value = line.partition("=")
            if key.strip() != "out_time_us":
                continue
            try:
                written = int(value) / 1_000_000
            except ValueError:
                continue
            self.progressed.emit(max(0.0, min(1.0, written / self._duration)))

    def _read_errors(self) -> None:
        text = bytes(self._process.readAllStandardError()).decode("utf-8", "replace")
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            # The diagnosis and the epitaph are different lines, and ffmpeg
            # prints the diagnosis first: "width not divisible by 2" comes
            # several lines before "Conversion failed!". Keeping only the
            # tail reported the epitaph, which tells the user nothing.
            if any(word in line.lower() for word in ("not divisible", "invalid",
                                                     "no such", "unable",
                                                     "could not", "unsupported")):
                self._diagnosis = self._diagnosis or line
            self._tail = (self._tail + [line])[-6:]

    def _on_finished(self, code: int, status) -> None:
        from PyQt6.QtCore import QProcess

        if self._done:
            return
        crashed = status == QProcess.ExitStatus.CrashExit
        if not crashed and code == 0 and self._part.exists() and self._part.stat().st_size:
            try:
                written = _free_path(self._destination)
                os.replace(self._part, written)
            except OSError as exc:
                self._fail(f"could not write {self._destination.name}: {exc}")
                return
            self._done = True
            self._remove_part()         # the ink; the part has been renamed
            self.progressed.emit(1.0)
            self.finished.emit(str(written))
            return
        reason = self._diagnosis or next(
            (line for line in reversed(self._tail) if line.strip()),
            "ffmpeg stopped unexpectedly" if crashed else f"ffmpeg exited with {code}",
        )
        self._fail(reason.strip()[:160])


class _SoundFeed(QObject):
    """The sound of `start`..`end` (seconds) of `source`, without its `gaps`,
    handed to a recorder as that and nothing else.

    Every time here is counted in frames of sound from the in-point, and
    what is sent is contiguous by construction: a gap in the source becomes
    silence and an overlap is dropped, because the encoder counts frames and
    does not read the timestamps that would say otherwise.
    """

    # Whether there is any sound, which the recorder has to be told before
    # it starts. Once.
    settled = pyqtSignal(bool)
    finished = pyqtSignal()

    # What AAC is fed everywhere, so nothing downstream resamples.
    _RATE = 48000
    _CHANNELS = 2
    _FRAME_BYTES = 2 * _CHANNELS

    def __init__(
        self, source: Path, start: float, end: float, parent=None, *, gaps=()
    ):
        super().__init__(parent)
        self.done = False
        self._start = round(start * self._RATE)
        self._length = max(0, round(end * self._RATE) - self._start)
        self._gaps = [
            tuple(round(edge * self._RATE) - self._start for edge in gap)
            for gap in gaps
        ]
        # How far into the range, gaps and all, and how much of it is out.
        self._taken = 0
        self._sent = 0
        self._input = None
        self._settled = False
        self._decoded_all = False
        self._chunk = b""
        self._format = QAudioFormat()
        self._format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self._format.setSampleRate(self._RATE)
        self._format.setChannelCount(self._CHANNELS)
        self._decoder = QAudioDecoder(self)
        self._decoder.setAudioFormat(self._format)
        self._decoder.bufferReady.connect(self._advance)
        self._decoder.finished.connect(self._on_decoded_all)
        self._decoder.error.connect(self._on_decoded_all)
        self._decoder.setSource(QUrl.fromLocalFile(str(source)))

    def start(self) -> None:
        self._decoder.start()

    def feed(self, audio_input) -> None:
        """Send everything to `audio_input` from here on."""
        self._input = audio_input
        audio_input.readyToSendAudioBuffer.connect(self._advance)
        self._advance()

    def stop(self) -> None:
        self.done = True
        self._decoder.stop()

    def _on_decoded_all(self, *_error) -> None:
        self._decoded_all = True
        self._advance()

    def _settle(self, has_sound: bool) -> None:
        if not self._settled:
            self._settled = True
            self.settled.emit(has_sound)

    def _advance(self) -> None:
        # Nothing is read before there is somewhere to send it: the decoder
        # waits to be read, and a long recording's sound is not held here.
        if self.done:
            return
        if self._input is None:
            if self._decoder.bufferAvailable():
                self._settle(True)
            elif self._decoded_all:
                self.done = True
                self._settle(False)
            return
        while not self.done:
            if self._chunk and not self._send():
                return          # back-pressure; readyToSendAudioBuffer retries
            if self._taken >= self._length:
                self._finish()
            elif self._decoder.bufferAvailable():
                buffer = self._decoder.read()
                if buffer.isValid():
                    self._take(
                        buffer.constData().asstring(buffer.byteCount()),
                        buffer.startTime(),
                    )
            elif self._decoded_all:
                self._finish()
            else:
                return

    def _take(self, data: bytes, starts_us: int) -> None:
        """Cut one decoded buffer down to what comes next in the range."""
        first = round(starts_us * self._RATE / 1_000_000) - self._start
        skip = max(0, self._taken - first)
        gap = max(0, first - self._taken)
        room = self._length - self._taken
        sound = data[skip * self._FRAME_BYTES:]
        if not sound:
            return
        # A gap of a frame or two is the timestamp's own rounding. Filled,
        # it would be a click at every buffer.
        silence = b"\0" * (gap * self._FRAME_BYTES) if gap > self._RATE // 100 else b""
        chunk = (silence + sound)[: room * self._FRAME_BYTES]
        at, self._taken = self._taken, self._taken + len(chunk) // self._FRAME_BYTES
        # From the last, so that the ones before it are where they were.
        for left, right in reversed(self._gaps):
            left, right = (
                max(0, edge - at) * self._FRAME_BYTES for edge in (left, right)
            )
            chunk = chunk[:left] + chunk[right:]
        self._chunk = chunk

    def _send(self) -> bool:
        from PyQt6.QtMultimedia import QAudioBuffer

        buffer = QAudioBuffer(
            QByteArray(self._chunk), self._format, round(self._sent * 1_000_000 / self._RATE)
        )
        if not self._input.sendAudioBuffer(buffer):
            return False
        self._sent += len(self._chunk) // self._FRAME_BYTES
        self._chunk = b""
        return True

    def _finish(self) -> None:
        self.done = True
        self._decoder.stop()
        self.finished.emit()


class Exporter(QObject):
    """Writes the trimmed range out as a new file. Never touches the source.

    Video goes source -> `QMediaPlayer` -> `QVideoSink` -> `QVideoFrameInput`
    -> `QMediaRecorder`, with every frame's timestamp rebased so the output
    starts at zero rather than at the in-point.

    The range is played far faster than real time: the player hands over
    every frame it decodes however late it is, so the rate asked for is only
    a ceiling and what is slowest -- the decoder, or the encoder -- sets the
    pace. Where that is the encoder, playing stops until it has caught up.

    Sound comes through `_SoundFeed`, and only where there is some: an audio
    input attached and never fed stops the recorder finishing the file.
    """

    progressed = pyqtSignal(float)          # 0..1
    finished = pyqtSignal(str)              # written path
    failed = pyqtSignal(str)

    # QMediaRecorder refuses everything -- record(), its settings,
    # sendVideoFrame() -- when it is touched from anywhere but the thread it
    # lives on, and a frame is decoded on another. PyQt queues
    # `videoFrameChanged` across to `_on_frame`, and that must stay so: a
    # slot run on the decoder's own thread deadlocks with the first call
    # here that waits for that thread to stop.
    _frames_pending = pyqtSignal()

    # From faster than most things decode, down to what is worth the pauses.
    _PLAY_RATE = 16.0
    _SLOWEST_RATE = 2.0
    # Frames decoded and not yet written: the clip is paused at the first,
    # and goes on at the second. Whole frames, 33 MB of one at 4K.
    _HOLD_AT = 8
    _GO_ON_AT = 3

    def __init__(
        self,
        source: Path,
        destination: Path,
        state: TrimState,
        *,
        muted: bool,
        marks: list[Shape] = (),
        crop: QRect | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._source = source
        self._destination = destination
        # In the video's own pixels, drawn onto every frame; and the part of
        # it that is kept, likewise.
        self._marks = list(marks)
        self._crop = crop
        self._start, self._end = state.span
        # What is left out between those.
        self._gaps = state.gaps
        self._muted = muted
        self._part = _part_path(destination)
        self._done = False              # reported, or cancelled
        self._stopping = False          # every frame sent; the file is closing
        self._stop_requested = False
        self._last_us = -1
        self._fps = float(tokens.PLAYER_FPS)
        self._format_cache = None
        self._pending: list = []
        self._queue: list = []
        self._ended = False
        self._rate = self._PLAY_RATE
        self._waiting = False           # paused for what is written to catch up
        self._recorder = None
        self._written = self._part
        self._sound: _SoundFeed | None = None
        self._audio_input = None
        # What play is held for: the source, and whether it has sound.
        self._loaded = False
        self._sound_settled = muted
        self._frames_pending.connect(self._pump)

    def start(self) -> None:
        self._open_output()
        self._open_source()

    def _open_output(self) -> None:
        from PyQt6.QtMultimedia import (
            QMediaCaptureSession,
            QMediaFormat,
            QMediaRecorder,
            QVideoFrameInput,
        )

        self._session = QMediaCaptureSession(self)
        self._video_input = QVideoFrameInput(self)
        self._session.setVideoFrameInput(self._video_input)

        self._recorder = QMediaRecorder(self)
        self._recorder.setVideoFrameRate(self._fps)
        media_format = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
        media_format.setVideoCodec(QMediaFormat.VideoCodec.H264)
        self._recorder.setMediaFormat(media_format)
        self._recorder.setOutputLocation(QUrl.fromLocalFile(str(self._part)))
        self._session.setRecorder(self._recorder)
        # `errorOccurred` and `recorderStateChanged` cannot be connected from
        # PyQt6 at all -- this build has no converter registered for
        # QMediaRecorder's own Error and RecorderState enums, and the
        # connect() is refused rather than failing later. `errorChanged`
        # carries no arguments and `errorString()` is an ordinary QString,
        # so the same fact is reachable without the enum.
        self._recorder.errorChanged.connect(self._on_recorder_error)
        self._recorder.actualLocationChanged.connect(self._on_location)
        self._written: Path = self._part
        self._video_input.readyToSendVideoFrame.connect(self._drain)

    def _open_source(self) -> None:
        self._sink = QVideoSink(self)
        self._player = QMediaPlayer(self)
        self._player.setVideoSink(self._sink)
        # No QAudioOutput: exporting must not play the clip out loud.
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(
            lambda *args: self._fail(
                self._player.errorString() or "the source could not be read"
            )
        )
        # `record()` deliberately not called yet: a QMediaRecorder refuses
        # every setting once it is rolling ("Operation not permitted"), and
        # both the frame rate and the resolution are only known after the
        # source has loaded and delivered a frame. Recording starts in
        # _frame_format(), which is the first moment all of it is known.
        self._player.setSource(QUrl.fromLocalFile(str(self._source)))
        if not self._muted:
            self._sound = _SoundFeed(
                self._source, self._start, self._end, self, gaps=self._gaps
            )
            self._sound.settled.connect(self._on_sound_settled)
            self._sound.finished.connect(self._drain)
            self._sound.start()

    def _on_sound_settled(self, has_sound: bool) -> None:
        if self._done:
            return
        if has_sound:
            from PyQt6.QtMultimedia import QAudioBufferInput, QMediaFormat

            media_format = self._recorder.mediaFormat()
            media_format.setAudioCodec(QMediaFormat.AudioCodec.AAC)
            self._recorder.setMediaFormat(media_format)
            self._audio_input = QAudioBufferInput(self)
            self._session.setAudioBufferInput(self._audio_input)
        else:
            self._sound = None
        self._sound_settled = True
        self._play()

    def _play(self) -> None:
        if not self._loaded or not self._sound_settled:
            return
        self._player.setPlaybackRate(self._rate)
        self._player.setPosition(int(self._start * 1000))
        self._player.play()

    def _offset(self, position: float) -> float:
        """Where in what is written `position` of the source is."""
        before = sum(
            min(position, last) - first for first, last in self._gaps if first < position
        )
        return max(0.0, position - self._start - before)

    @property
    def _length(self) -> float:
        return max(0.001, self._offset(self._end))

    def _waiting_to_be_written(self) -> int:
        return len(self._queue)

    def _keep_pace(self) -> None:
        """Pause the source while more is decoded than written, and not a
        moment longer. Never by holding up the thread that decodes: every
        call that stops a player waits for that thread, with the one lock
        its Python slots need."""
        if self._done or self._ended:
            return
        behind = self._waiting_to_be_written() + len(self._pending)
        if not self._waiting and behind >= self._HOLD_AT:
            self._waiting = True
            self._player.pause()
            # It goes on delivering for a moment after that, and what it
            # delivers then is held: less of it, the less far ahead it runs.
            self._rate = max(self._SLOWEST_RATE, self._rate / 2)
            self._player.setPlaybackRate(self._rate)
        elif self._waiting and behind <= self._GO_ON_AT:
            self._waiting = False
            self._player.play()

    def _adopt_source_rate(self) -> None:
        """Encode at the rate the source was recorded at, when it says.

        A 60fps screen recording re-encoded at a declared 30 plays back at
        half speed in players that trust the container's rate over the
        frame timestamps.
        """
        from PyQt6.QtMultimedia import QMediaMetaData

        rate = self._player.metaData().value(QMediaMetaData.Key.VideoFrameRate)
        if isinstance(rate, (int, float)) and rate > 0:
            self._fps = float(rate)
            if self._recorder is not None:
                self._recorder.setVideoFrameRate(self._fps)

    def _on_recorder_error(self) -> None:
        reason = self._recorder.errorString()
        if reason:
            self._fail(reason)

    def _on_location(self, url) -> None:
        """Where the recorder actually wrote.

        Taken from the recorder rather than assumed: it is free to correct
        the extension to match the container it chose, and reporting the
        path we asked for would name a file that may not exist.
        """
        local = url.toLocalFile()
        if local:
            self._written = Path(local)

    # -- video ----------------------------------------------------------

    def _on_status(self, status) -> None:
        if self._done:
            return
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            # Once: a seek reports it again.
            if not self._loaded:
                self._loaded = True
                self._adopt_source_rate()
                self._play()
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._ended = True
            self._pump()

    def _frame_format(self, size):
        """One `QVideoFrameFormat` for the whole export, made once.

        Every frame must carry a stream frame rate. `QVideoFrame(QImage)`
        is the obvious way to build a frame and leaves that rate at zero,
        which the encoder rejects -- it logs "Invalid frameRate 0" and then
        fails the recording after a single frame.

        This is also where `record()` finally happens: a QMediaRecorder
        refuses every setting once it is rolling, and the resolution is not
        known until a frame has arrived, so starting any earlier means
        recording at the wrong size or not at all.
        """
        from PyQt6.QtMultimedia import QVideoFrameFormat

        if self._format_cache is None:
            fmt = QVideoFrameFormat(
                size, QVideoFrameFormat.PixelFormat.Format_BGRX8888
            )
            fmt.setStreamFrameRate(float(self._fps))
            self._format_cache = fmt
            self._recorder.setVideoResolution(size)
            self._recorder.record()
            if self._audio_input is not None:
                self._sound.feed(self._audio_input)
        return self._format_cache

    def _on_frame(self, frame) -> None:
        """Copies pixels out and hands them over; nothing else. Everything
        that talks to the recorder happens in `_pump`."""
        if self._done or self._ended or not frame.isValid():
            return
        # The frame's own timestamp, not the player's position: the player
        # is a few frames ahead of whatever is being handed over here, and
        # a trim cut against the wrong one lands early.
        position = frame.startTime() / 1_000_000
        # Half a frame's grace, for the same reason ffmpeg is given one --
        # and no more: the frames before the in-point arrive first, all of
        # them were laid on top of each other at zero, and the encoder
        # refuses a timestamp that does not increase.
        if position < self._start - 0.5 / self._fps:
            return
        # And short of the out-point by less, for a frame that starts on it
        # is the first one cut.
        if position > self._end - 0.4 / self._fps:
            self._ended = True
            self._frames_pending.emit()
            return
        early = position + 0.4 / self._fps
        if any(first <= early < last for first, last in self._gaps):
            return
        if not self._wants(position):
            return
        image = frame.toImage().convertToFormat(QImage.Format.Format_RGB32)
        if image.isNull():
            return
        # Copied out because the sink owns the buffer behind a delivered
        # frame and reuses it the moment this handler returns -- holding one
        # for later reads memory the decoder has moved on from, which
        # crashed the process outright rather than merely corrupting a frame.
        self._pending.append((position, image.copy()))
        # Here as well as where one is written: the frames already on their
        # way are all taken before the first of them is.
        self._keep_pace()
        self._frames_pending.emit()

    def _wants(self, position: float) -> bool:
        """Whether the frame at `position` (seconds into the
        source) is one to write."""
        return True

    def _inked(self, image: QImage, position: float) -> QImage:
        """The frame from `position` with the marks on it that are on then,
        and the crop taken out of it."""
        marks = [mark for mark in self._marks if mark.shows_at(position)]
        if marks:
            image = render(image, marks)
        return image if self._crop is None else image.copy(self._crop)

    def _pump(self) -> None:
        """Builds real video frames and feeds the recorder."""
        from PyQt6.QtMultimedia import QVideoFrame

        while self._pending and not self._done:
            position, image = self._pending.pop(0)
            offset_us = int(self._offset(position) * 1_000_000)
            if offset_us <= self._last_us:
                # A seek delivers the frame it lands on twice over.
                continue
            self._last_us = offset_us
            image = self._inked(image, position)
            frame = QVideoFrame(self._frame_format(image.size()))
            if not frame.map(QVideoFrame.MapMode.WriteOnly):
                continue
            stride = frame.bytesPerLine(0)
            row_bytes = image.width() * 4
            bits = frame.bits(0)
            bits.setsize(frame.mappedBytes(0))
            if stride == row_bytes == image.bytesPerLine():
                size = row_bytes * image.height()
                bits[0:size] = image.constBits().asstring(size)
            else:
                for y in range(image.height()):
                    start = y * stride
                    bits[start:start + row_bytes] = image.constScanLine(y).asstring(row_bytes)
            frame.unmap()

            frame.setStartTime(offset_us)
            frame.setEndTime(offset_us + int(1_000_000 / self._fps))
            self._queue.append(frame)

            self.progressed.emit(min(1.0, self._offset(position) / self._length))

        if self._ended and not self._pending:
            self._stop()
        self._drain()

    def _drain(self) -> None:
        while self._queue and not self._done:
            if not self._video_input.sendVideoFrame(self._queue[0]):
                return          # back-pressure; readyToSendVideoFrame retries
            self._queue.pop(0)
        self._keep_pace()
        # Only once every frame is in, and all of the sound. Stopping with
        # frames still queued left them out, and the end of the clip with
        # them.
        if (
            self._stop_requested
            and not self._stopping
            and not self._done
            and not self._queue
            and (self._sound is None or self._sound.done)
        ):
            self._finish_writing()

    # -- finishing ------------------------------------------------------

    def _stop(self) -> None:
        """Every frame there will be has been decoded."""
        if self._done or self._stop_requested:
            return
        self._stop_requested = True
        self._player.stop()
        # A recorder that has stopped taking sound is not waited on for ever.
        self._sound_timer = QTimer(self)
        self._sound_timer.setSingleShot(True)
        self._sound_timer.setInterval(round(_FINISH_TIMEOUT_S * 1000))
        self._sound_timer.timeout.connect(self._give_up_on_sound)
        self._sound_timer.start()

    def _give_up_on_sound(self) -> None:
        if self._sound is not None and not self._sound.done:
            log.note("Note: an export's sound was cut short: the recorder took no more")
            self._sound.stop()
            self._drain()

    def _finish_writing(self) -> None:
        if self._format_cache is None:
            # No frame ever arrived, so `record()` was never called.
            self._fail("there was nothing in that range to export")
            return
        self._stopping = True
        self._recorder.stop()
        # The recorder finalises the container asynchronously, and for as
        # long as a slow disk takes. Polled because PyQt6 cannot connect
        # `recorderStateChanged` (see `start`).
        self._give_up_at = time.monotonic() + _FINISH_TIMEOUT_S
        self._finish_timer = QTimer(self)
        self._finish_timer.setInterval(50)
        self._finish_timer.timeout.connect(self._check_finished)
        self._finish_timer.start()

    def _check_finished(self) -> None:
        from PyQt6.QtMultimedia import QMediaRecorder

        if self._done:
            self._finish_timer.stop()
            return
        stopped = self._recorder.recorderState() == QMediaRecorder.RecorderState.StoppedState
        # A file with no index is one nothing plays, whatever the recorder
        # says of itself.
        if stopped and _mp4_is_finalised(str(self._written)):
            self._finish_timer.stop()
            self._announce()
        elif time.monotonic() > self._give_up_at:
            self._finish_timer.stop()
            self._fail("the exported file was never finished")

    def _announce(self) -> None:
        try:
            written = _free_path(self._destination.with_suffix(self._written.suffix))
            os.replace(self._written, written)
        except OSError as exc:
            self._fail(f"could not write {self._destination.name}: {exc}")
            return
        self._done = True
        self.progressed.emit(1.0)
        self.finished.emit(str(written))

    def cancel(self) -> None:
        """Stop writing and leave nothing behind. Emits nothing: whoever
        cancelled knows."""
        if self._done:
            return
        self._done = True
        self._shut_down()

    def _shut_down(self) -> None:
        self._pending.clear()
        self._queue.clear()
        self._player.stop()
        if self._sound is not None:
            self._sound.stop()
        if self._recorder is not None:
            self._recorder.stop()
        self._remove_unfinished()

    def _remove_unfinished(self) -> None:
        for path in {self._part, self._written}:
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                log.note(f"Note: {path} could not be deleted: {exc}")

    def _fail(self, reason: str) -> None:
        # Not only while frames are arriving: a disk that fills as the file
        # is being closed is an export that failed, and said it had worked.
        if self._done:
            return
        self._done = True
        self._shut_down()
        self.failed.emit(reason)


class GifExporter(Exporter):
    """The same pipeline into `gif.py` instead of a recorder, for where there
    is no system ffmpeg.

    Written on a thread of its own: a busy 640-wide frame takes up to a tenth
    of a second, and a GIF's frames come fifteen to the second.
    """

    # ffmpeg's own two numbers here -- see `FfmpegExporter._arguments`.
    _RATE = 15
    _MAX_WIDTH = 640
    # Scaled down before they wait: a megabyte each.
    _HOLD_AT = 60
    _GO_ON_AT = 20

    _written_one = pyqtSignal()
    _closed = pyqtSignal(str)           # why it failed, or nothing

    def __init__(
        self, source, destination, state, *, marks=(), crop=None, parent=None
    ):
        super().__init__(
            source, destination, state, muted=True, marks=marks, crop=crop, parent=parent
        )
        self._next_at = 0.0
        self._last_at = self._start
        self._frames: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None
        self._written_one.connect(self._keep_pace)
        self._closed.connect(self._on_closed)

    def _open_output(self) -> None:
        pass

    def _wants(self, position: float) -> bool:
        if self._offset(position) < self._next_at:
            return False
        # On a grid from the in-point, so that a source whose own rate is no
        # multiple of this one does not drift under it. The slack is a WebM's
        # whole milliseconds, and the same on both lines: taken as early and
        # counted as late, a frame would let the one after it through too.
        slack = 0.002
        taken = int((self._offset(position) + slack) * self._RATE)
        self._next_at = (taken + 1) / self._RATE - slack
        return True

    def _pump(self) -> None:
        while self._pending and not self._done:
            position, image = self._pending.pop(0)
            if self._last_us >= 0 and position <= self._last_at:
                continue
            self._last_us = 0
            self._last_at = position
            image = self._inked(image, position)
            if image.width() > self._MAX_WIDTH:
                image = image.scaledToWidth(
                    self._MAX_WIDTH, Qt.TransformationMode.SmoothTransformation
                )
            if self._thread is None:
                self._thread = threading.Thread(target=self._write, name="snipux-gif")
                self._thread.start()
            self._frames.put((image, self._offset(position)))
            self.progressed.emit(min(1.0, self._offset(position) / self._length))
        if self._ended and not self._pending:
            self._stop()

    def _waiting_to_be_written(self) -> int:
        return self._frames.qsize()

    def _stop(self) -> None:
        if self._done or self._stop_requested:
            return
        self._stop_requested = True
        self._player.stop()
        if self._thread is None:
            self._fail("there was nothing in that range to export")
            return
        # Shown until the out-point, or for one frame where that is only a
        # cap on a clip of unknown length.
        last = self._last_at + 1 / self._RATE
        self._frames.put(self._offset(min(self._end, last)))

    def _write(self) -> None:
        """The thread. Ends at a time instead of a frame: where the GIF
        does, or nowhere once the export is cancelled."""
        why = ""
        writer = None
        try:
            with open(self._part, "wb") as out:
                while True:
                    item = self._frames.get()
                    if self._done:
                        break
                    if not isinstance(item, tuple):
                        writer.finish(item)
                        break
                    image, at = item
                    if writer is None:
                        writer = gif.GifWriter(out, image.width(), image.height())
                    writer.add(image, at)
                    self._written_one.emit()
        except OSError as exc:
            why = f"could not write {self._destination.name}: {exc}"
        except Exception as exc:  # noqa: BLE001 -- the thread's outer boundary
            log.note(f"Note: writing a GIF stopped unexpectedly: {exc!r}")
            why = "the GIF could not be written"
        try:
            self._closed.emit(why)
        except RuntimeError:
            pass                # closed with the export still running

    def _on_closed(self, why: str) -> None:
        if self._done:
            # Cancelled, and only now is the file closed.
            self._remove_unfinished()
        elif why:
            self._fail(why)
        else:
            self._announce()

    def _shut_down(self) -> None:
        self._pending.clear()
        self._player.stop()
        thread = self._thread
        if thread is not None:
            # Wakes it, and it sees that this is over.
            self._frames.put(0.0)
            thread.join(2.0)
        self._remove_unfinished()


# How long the recorder is given to close an exported file.
_FINISH_TIMEOUT_S = 30.0


def export_copy(source: Path, destination: Path) -> str:
    """The untrimmed WebM path: what was recorded, byte for byte.

    `copy2` rather than a re-encode because there is nothing to change --
    re-encoding an untrimmed recording would cost time and a generation of
    quality to produce the same clip.
    """
    shutil.copy2(source, destination)
    return str(destination)


def export_frame(image: QImage, destination: Path) -> str:
    """"Current frame as PNG" -- how a still gets out without leaving the window."""
    if image is None or image.isNull():
        raise ValueError("no frame under the playhead")
    if not image.save(str(destination), "PNG"):
        raise OSError(f"could not write {destination}")
    return str(destination)


# --------------------------------------------------------------------------
# The window
# --------------------------------------------------------------------------


_KEYS_WHILE_DRAWING = (
    Qt.Key.Key_Space, Qt.Key.Key_Left, Qt.Key.Key_Right,
    Qt.Key.Key_Comma, Qt.Key.Key_Period,
)


class _SplitExportButton(QWidget):
    """`Export MP4` with a caret for the other formats.

    Split rather than a plain button because the footer's primary action
    has to be one click for the common case and still reachable for the
    other three. Export is the primary here, unlike the image editor where
    Copy is: trimming re-encodes, so a file must be written, and a
    clipboard-only result would be a lie about what happened.
    """

    triggered = pyqtSignal()
    menu_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._face = "Export MP4"
        self._hover = ""
        self.setFixedHeight(_M.ACTION_BTN_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self._resize()

    def set_face(self, face: str) -> None:
        self._face = face
        self._resize()
        self.update()

    def _resize(self) -> None:
        metrics = QFontMetrics(_ui_font(12.5, 600))
        self.setFixedWidth(
            30 + 15 + 7 + metrics.horizontalAdvance(self._face) + _M.SPLIT_CARET_W
        )

    def _caret_rect(self) -> QRectF:
        return QRectF(self.width() - _M.SPLIT_CARET_W, 0, _M.SPLIT_CARET_W, self.height())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        where = "caret" if self._caret_rect().contains(event.position()) else "face"
        if where != self._hover:
            self._hover = where
            self.update()

    def leaveEvent(self, event) -> None:
        self._hover = ""
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._caret_rect().contains(event.position()):
            self.menu_requested.emit()
        else:
            self.triggered.emit()
        event.accept()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = _M.ACTION_RADIUS
        enabled = self.isEnabled()
        accent = QColor(tokens.Color.ACCENT if enabled else tokens.Win.CONTROL_BG)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), radius, radius)
        painter.fillPath(path, accent.lighter(106) if self._hover and enabled else accent)

        # The seam: the two halves are one colour, so without it the caret
        # is not visibly a separate target.
        seam = self.width() - _M.SPLIT_CARET_W
        painter.fillRect(QRectF(seam, 4, 1, self.height() - 8), _rgba("#15170e", 0.22))

        ink = QColor(tokens.Color.ACCENT_FG if enabled else tokens.Win.TEXT_DISABLED)
        glyph = design.icon("save", ink).pixmap(QSize(15, 15))
        painter.drawPixmap(QPointF(15, (self.height() - 15) / 2), glyph)
        painter.setFont(_ui_font(12.5, 600))
        painter.setPen(ink)
        painter.drawText(
            QRectF(15 + 15 + 7, 0, seam - 37, self.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._face,
        )
        caret = design.icon("chevron", ink).pixmap(QSize(13, 13))
        centre = self._caret_rect().center()
        painter.drawPixmap(QPointF(centre.x() - 6.5, centre.y() - 6.5), caret)
        painter.end()


class PlayerWindow(AnnotationTools, WinWindow):
    """The window a recording opens into.

    Owns the one `QMediaPlayer` the user actually watches (the probes and
    the exporter each have their own, deliberately -- sharing one would
    make a filmstrip decode fight a playback), and holds `TrimState`, which
    every readout in the window is a different phrasing of.

    With no `path` it is the video editor opened on its own (`snipux
    --video-editor`): an empty state where the picture and timeline go,
    until Open… or a dropped file gives it a recording.
    """

    exported = pyqtSignal(str)
    # Anything but a recording dropped on this window -- an image, most
    # likely: the controller decides where it goes. Unconnected, the drop
    # is refused here.
    otherEditorRequested = pyqtSignal(object)
    # The first frame of a recording is on screen.
    pictureReady = pyqtSignal()

    def __init__(
        self,
        path: str | Path | None = None,
        parent: QWidget | None = None,
        *,
        autoplay: bool = False,
    ):
        self.path = Path(path) if path is not None else None
        super().__init__(
            self.path.name if self.path is not None else "Video Editor",
            size=_M.WINDOW_MIN,
            parent=parent,
        )
        self.setMinimumSize(*_M.WINDOW_MIN)

        self.state = TrimState()
        self._muted = False
        self._loop = True
        self._speed = "1"
        self._format = tokens.EXPORT_DEFAULT
        self._saved = True
        # The file the last export wrote, while it still is the clip on
        # screen: Copy and the footer mean that file, not the recording it
        # was cut from. Forgotten the moment the trim or sound changes.
        self._last_export: Path | None = None
        # Copy pressed over an unexported edit: the export runs first and
        # its result is what gets copied.
        self._copy_when_exported = False
        self._store = MarkStore(self)
        self._menu: FlowMenu | None = None
        # One guard for both menus: it blocks only the button the
        # pointer is actually over, so clicking Export while Speed is
        # open still swaps them in a single press. See MenuReopenGuard.
        self._menu_guard = MenuReopenGuard()
        self._exporter = None
        self._export_busy = False
        # A cut that has been started: the frame it is from. And the last
        # one that was played past, and when.
        self._cut_from: int | None = None
        self._skipped, self._skipped_at = 0.0, 0.0
        # The edit the export running is of.
        self._exported_edit: tuple = ()
        self._source_fps: float = float(tokens.PLAYER_FPS)
        self._filmstrip: FilmstripProbe | None = None
        self._waveform: WaveformProbe | None = None

        self._build_title_extras()
        self._build_body()
        self._build_footer_row()
        self._build_media()
        self._build_tools()
        self._store.changed.connect(self._on_marks_changed)
        # A recording dropped anywhere on the window opens in it.
        self.setAcceptDrops(True)
        if self.path is not None:
            self._load(self.path, autoplay=autoplay)
        else:
            self._show_video_page(False)
            self._sync_all()

    # -- construction ---------------------------------------------------

    def _build_title_extras(self) -> None:
        """The dot-and-label pending indicator, after the mono detail line.

        Its whole job is to answer "is what I am looking at what is on
        disk" without the user having to look at the footer, so it lives in
        the title bar where a document's dirty mark belongs.
        """
        row = self.title_bar.layout()
        self.pending_label = QLabel()
        self.pending_label.setFont(_ui_font(11, 400))
        row.insertWidget(row.count() - 4, self.pending_label)

    def _build_body(self) -> None:
        outer = QVBoxLayout(self.body)
        outer.setContentsMargins(0, 0, 0, 0)
        self._pages = QStackedWidget()
        outer.addWidget(self._pages)
        self._empty = EmptyState(
            "camcorder",
            "Open a recording to trim",
            "Play it back, cut the start and the end, drop the sound, and export it.",
        )
        self._empty.openRequested.connect(self.choose_file)
        self._pages.addWidget(self._empty)

        self._editor = QWidget()
        self._pages.addWidget(self._editor)
        column = QVBoxLayout(self._editor)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        self.canvas = self._canvas = VideoCanvas(self._store)
        self.canvas.clicked.connect(self.toggle_play)
        column.addWidget(self.canvas, 1)

        # Floating children of the canvas rather than rows in the column:
        # the design has all three *over* the picture, and a layout row
        # would push the picture up instead.
        self.size_badge = Badge(self.canvas)
        self.zoom_badge = ZoomBadge(self.canvas)
        self.zoom_badge.zoomChanged.connect(self._on_zoom)

        self.transport = TransportBar(self.canvas)
        self.transport.play_toggled.connect(self.toggle_play)
        self.transport.stepped.connect(self.step_frame)
        self.transport.mute_toggled.connect(self.toggle_mute)
        self.transport.loop_toggled.connect(self.toggle_loop)
        self.transport.speed_requested.connect(self._open_speed_menu)
        self.canvas.resized.connect(self._place_floating)
        self.canvas.crop_dragged.connect(self._sync_readout)

        column.addWidget(self._build_timeline_panel())

    def _build_timeline_panel(self) -> QWidget:
        panel = QWidget()
        panel.setStyleSheet(
            f"background: {tokens.Win.CHROME_BG};"
            f" border-top: 1px solid {tokens.Win.SEPARATOR};"
        )
        pad_top, pad_h, pad_bottom = _M.PANEL_PAD
        column = QVBoxLayout(panel)
        column.setContentsMargins(pad_h, pad_top, pad_h, pad_bottom)
        column.setSpacing(_M.PANEL_GAP)

        row = QHBoxLayout()
        row.setSpacing(10)
        heading = QLabel("TRIM")
        heading.setFont(_ui_font(10.5, 600))
        heading.setStyleSheet(
            f"color: {tokens.Win.TEXT_SECTION}; letter-spacing: 1px; border: none;"
        )
        row.addWidget(heading)
        self._row_heading = heading

        self.mark_in_button = _RowButton("Start here", "I", edge="left")
        self.mark_in_button.clicked.connect(self.mark_in)
        row.addWidget(self.mark_in_button)

        self.mark_out_button = _RowButton("End here", "O", edge="right")
        self.mark_out_button.clicked.connect(self.mark_out)
        row.addWidget(self.mark_out_button)

        self.cut_button = _RowButton("Cut from here", "X", fits="Cut to here")
        self.cut_button.setToolTip(
            "Leave a piece out of the middle: from here, and then to here"
        )
        self.cut_button.clicked.connect(self.mark_cut)
        row.addWidget(self.cut_button)

        self.reset_button = _RowButton("Reset", "", flat=True)
        self.reset_button.clicked.connect(self.reset_trim)
        row.addWidget(self.reset_button)

        # In their place while a mark is selected: when it is there.
        self.show_from_button = _RowButton("Show from here", edge="left")
        self.show_from_button.clicked.connect(self.show_mark_from)
        self.show_to_button = _RowButton("Show to here", edge="right")
        self.show_to_button.clicked.connect(self.show_mark_to)
        self.show_always_button = _RowButton("Whole clip", flat=True)
        self.show_always_button.clicked.connect(self.show_mark_always)
        self._mark_row = (
            self.show_from_button, self.show_to_button, self.show_always_button
        )
        # And while cropping.
        self.crop_done_button = _RowButton("Crop", "Enter", edge="left")
        self.crop_done_button.clicked.connect(self._apply_crop)
        self.crop_whole_button = _RowButton("Whole picture", flat=True)
        self.crop_whole_button.clicked.connect(self.canvas.crop_to_whole)
        self.crop_cancel_button = _RowButton("Cancel", "Esc", flat=True)
        self.crop_cancel_button.clicked.connect(self._cancel_crop)
        self._crop_row = (
            self.crop_done_button, self.crop_whole_button, self.crop_cancel_button
        )
        for button in (*self._mark_row, *self._crop_row):
            button.hide()
            row.addWidget(button)

        self.readout = _TrimReadout()
        row.addWidget(self.readout, 1)
        column.addLayout(row)

        self.rail = TimelineRail(self.state)
        self.rail.trim_changed.connect(self._on_trim_changed)
        self.rail.scrubbed.connect(self._on_scrubbed)
        self.rail.span_changed.connect(self._on_span_dragged)
        column.addWidget(self.rail)
        return panel

    def _build_footer_row(self) -> None:
        from .winchrome import SecondaryButton

        status = QWidget()
        status.setStyleSheet("background: transparent;")
        stack = QVBoxLayout(status)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(5)
        stack.addStretch()

        state_row = QHBoxLayout()
        state_row.setContentsMargins(0, 0, 0, 0)
        state_row.setSpacing(7)
        self.status_icon = QLabel()
        self.status_icon.setFixedSize(14, 14)
        state_row.addWidget(self.status_icon)
        self.status_label = QLabel()
        self.status_label.setFont(_ui_font(12, 500))
        state_row.addWidget(self.status_label)
        state_row.addStretch()
        stack.addLayout(state_row)

        self.path_label = QLabel()
        self.path_label.setFont(_mono_font(11.5))
        self.path_label.setStyleSheet(f"color: {tokens.Win.TEXT_MUTED};")
        # Cut to fit, so it is never what stops the window getting smaller.
        self.path_label.setMinimumWidth(1)
        stack.addWidget(self.path_label)
        stack.addStretch()
        self.footer_left.addWidget(status)

        self.open_button = SecondaryButton("Open…")
        self.open_button.setToolTip("Open another recording in this window (Ctrl+O)")
        self.open_button.clicked.connect(self.choose_file)
        self.footer_right.addWidget(self.open_button)

        self._annotate_button = SecondaryButton("Edit")
        self._annotate_button.setToolTip("Draw on the recording, or cover part of it")
        self._annotate_button.clicked.connect(self._toggle_annotating)
        self.footer_right.addWidget(self._annotate_button)

        self.crop_button = SecondaryButton("Crop")
        self.crop_button.setToolTip("Keep only part of the picture")
        self.crop_button.clicked.connect(self._toggle_cropping)
        self.footer_right.addWidget(self.crop_button)

        self.copy_button = SecondaryButton("Copy file")
        self.copy_button.setToolTip(
            "Copies a file reference -- pastes into a chat or folder, "
            "not an image editor. An unexported edit is exported first."
        )
        self.copy_button.clicked.connect(self.copy_file)
        self.footer_right.addWidget(self.copy_button)

        self.folder_button = SecondaryButton("Show in Folder")
        self.folder_button.clicked.connect(self.show_in_folder)
        self.footer_right.addWidget(self.folder_button)

        self.export_button = _SplitExportButton()
        self.export_button.setToolTip("Write the edited clip to a new file (Ctrl+S)")
        self.export_button.triggered.connect(self.run_export)
        self.export_button.menu_requested.connect(self._open_export_menu)
        self.footer_right.addWidget(self.export_button)

    def _build_media(self) -> None:
        self._sink = QVideoSink(self)
        self._audio_out = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setVideoSink(self._sink)
        self.player.setAudioOutput(self._audio_out)
        self._sink.videoFrameChanged.connect(self._on_video_frame)
        self.player.durationChanged.connect(self._on_duration)
        self.player.positionChanged.connect(self._on_position)
        self.player.playbackStateChanged.connect(lambda *_: self._sync_transport())
        self.player.metaDataChanged.connect(self._on_metadata)
        self.player.errorOccurred.connect(self._on_media_error)
        self._autoplay = False
        self._probes_started = False

    def _load(self, path: Path, *, autoplay: bool = False) -> None:
        """Point the whole window at `path`, from a clean slate: no trim,
        sound on, no thumbnails or waveform left from the last file. Loop
        and speed are how the user likes to watch, so they stay.
        """
        self.player.stop()
        self._drop_probes()
        self.path = path
        self.state.duration = self.state.start = self.state.end = 0.0
        self.state.position = 0.0
        self.state.cuts = []
        self._cancel_cut()
        self._muted = False
        self._audio_out.setMuted(False)
        self.rail.clear()
        self._set_annotating(False)
        self._end_crop(apply=False)
        self.canvas.clear()
        self._store.reset()
        self.canvas.set_tool(None)
        self._bar.set_active_tool(None)
        self.zoom_badge.set_zoom(100)
        self._source_fps = self.state.fps = float(tokens.PLAYER_FPS)
        self._saved = True
        self._last_export = None
        self._copy_when_exported = False
        self._autoplay = autoplay
        self.set_title(path.name)
        self._show_video_page(True)
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self._elide_path()
        self._sync_all()

    def _drop_probes(self) -> None:
        """Stop the last file's filmstrip and waveform decodes, so nothing
        they deliver late lands on the next file's rail."""
        for probe in (self._filmstrip, self._waveform):
            if probe is not None:
                probe.blockSignals(True)
                probe.deleteLater()
        self._filmstrip = None
        self._waveform = None
        self._probes_started = False

    @property
    def is_empty(self) -> bool:
        """Opened on its own, with no recording loaded into it yet."""
        return self.path is None

    @property
    def has_unsaved_work(self) -> bool:
        """An edit that was never exported, or one still being exported."""
        return self.path is not None and (not self._saved or self._export_busy)

    @property
    def is_exporting(self) -> bool:
        return self._export_busy

    def discard_unsaved_work(self) -> None:
        self._saved = True
        self.cancel_export()

    def cancel_export(self) -> None:
        exporter, self._exporter = self._exporter, None
        self._export_busy = False
        self._copy_when_exported = False
        if exporter is not None:
            exporter.cancel()

    @property
    def document_path(self) -> Path | None:
        return self.path

    def document_thumbnail(self) -> QImage | None:
        """The frame on screen, once one has been decoded."""
        return self.canvas.current_frame()

    def embed(self, parent: QWidget) -> None:
        super().embed(parent)
        # The host has the one Open….
        self.open_button.hide()

    def pause(self) -> None:
        self.player.pause()

    def _show_video_page(self, has_video: bool) -> None:
        self._pages.setCurrentWidget(self._editor if has_video else self._empty)
        for control in (
            self._annotate_button, self.crop_button, self.copy_button,
            self.folder_button, self.export_button,
        ):
            control.setEnabled(has_video)
        self.pending_label.setVisible(has_video)

    def _on_media_error(self, _error, message: str) -> None:
        # Without this a file Qt cannot play is a black frame and silence,
        # which reads as a broken window rather than a broken file.
        self._set_status(self._unplayable_reason(message), ok=False)
        # Nothing decodes, so an export or a copy would only hand on the
        # same broken file. Show in Folder stays, to go and delete it.
        self._set_annotating(False)
        self._end_crop(apply=False)
        for control in (
            self._annotate_button, self.crop_button, self.copy_button, self.export_button
        ):
            control.setEnabled(False)

    def _unplayable_reason(self, message: str) -> str:
        # Qt reports a zero-byte file as "Could not open file", which sounds
        # like a permissions problem. An empty file is a recording that
        # never got any frames written, and saying so ends the hunt.
        try:
            empty = self.path is not None and self.path.stat().st_size == 0
        except OSError:
            empty = False
        if empty:
            return "This recording is empty: nothing was saved to it, so there is nothing to play or trim"
        return f"Could not play this file: {message}"

    def _on_metadata(self) -> None:
        """Adopt the resolution as soon as the container reports it.

        Waiting for the first decoded frame would leave the title bar and
        the canvas badge reading "-" until something was played, and the
        window opens paused.
        """
        from PyQt6.QtMultimedia import QMediaMetaData

        size = self.player.metaData().value(QMediaMetaData.Key.Resolution)
        if isinstance(size, QSize) and not size.isEmpty():
            self.canvas.set_source_size(size)
            self._sync_chrome()
            self._sync_readout()

        rate = self.player.metaData().value(QMediaMetaData.Key.VideoFrameRate)
        if isinstance(rate, (int, float)) and 1 <= rate <= 120:
            self._source_fps = self.state.fps = float(rate)

    # -- media callbacks -------------------------------------------------

    def _on_duration(self, milliseconds: int) -> None:
        if milliseconds <= 0:
            return
        duration = milliseconds / 1000
        first = self.state.duration <= 0
        self.state.duration = duration
        if first:
            # A freshly opened recording is untrimmed. Only set the range
            # here, not on every duration signal -- the backend re-reports
            # the duration during playback and that would silently undo a
            # trim the user had already made.
            self.state.start = 0.0
            self.state.end = duration
            self._start_probes()
            if self._autoplay:
                self.player.play()
            else:
                # A poster frame: the window opens paused, and paused over
                # nothing is a black rectangle with a play badge on it.
                # Pausing before seeking is what makes the backend deliver
                # a frame at all -- a stopped player answers a seek with
                # silence.
                self.player.pause()
                self.player.setPosition(0)
        self._sync_all()

    def _start_probes(self) -> None:
        if self._probes_started:
            return
        self._probes_started = True
        self._filmstrip = FilmstripProbe(
            self.path, self.state.duration, _M.FILMSTRIP_CELLS, self
        )
        self._filmstrip.cell_ready.connect(self.rail.set_thumbnail)
        if self.player.audioTracks():
            self._waveform = WaveformProbe(
                self.path, self.state.duration, _M.WAVE_BARS, self
            )
            self._waveform.ready.connect(self._on_peaks)

    def _on_peaks(self, peaks: list) -> None:
        self.rail.set_peaks(peaks)
        self.rail.sync()

    def _on_video_frame(self, frame) -> None:
        if not frame.isValid():
            return
        image = frame.toImage()
        if not image.isNull():
            first = self.canvas.current_frame() is None
            # The frame's own time where it has one: the player's is a little
            # ahead of it while playing.
            at = frame.startTime()
            at = (at / 1000 if at >= 0 else self.player.position()) / 1000
            if not first and self.state.in_gap(at) and self._is_playing():
                # On its way past what is cut out, which is not watched.
                return
            self.canvas.set_frame(image, at)
            if first:
                self.pictureReady.emit()

    def _on_position(self, milliseconds: int) -> None:
        seconds = milliseconds / 1000
        # Clamped here rather than trusted to a seek: the handoff's note,
        # and true in practice -- a seek lands on the nearest frame, not on
        # the exact second asked for, so the playhead has to be corrected
        # after the fact or it drifts outside the range being kept.
        if seconds >= self.state.span[1] - 0.01:
            if self._is_playing():
                if self._loop and self.state.segments:
                    self._seek_to_start()
                    return
                self.player.pause()
            seconds = min(seconds, self.state.end)
        elif seconds < self.state.start:
            seconds = self.state.start
        elif self._is_playing() and self.state.in_gap(seconds):
            self._skip_gap(seconds)
            return
        self.state.position = seconds
        self.rail.sync()
        self._sync_transport()

    # -- commands --------------------------------------------------------

    def _is_playing(self) -> bool:
        return self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def _skip_gap(self, seconds: float) -> None:
        fps = self._source_fps
        (start,) = [
            last for first, last in self.state.gaps if first <= seconds + 0.4 / fps < last
        ]
        # Once: what was on its way before the seek is still reported after.
        now = time.monotonic()
        if self._skipped != start or now - self._skipped_at > 0.5:
            self._skipped, self._skipped_at = start, now
            self.player.setPosition(_mid_frame_ms(_frame_at(start, fps), fps))

    def toggle_play(self) -> None:
        self._close_menu()
        if self._is_playing():
            self.player.pause()
        else:
            if self.state.position >= self.state.span[1] - 0.05:
                self._seek_to_start()
            self.player.play()
        self._sync_transport()

    def _seek_to_start(self) -> None:
        fps = self._source_fps
        self.player.setPosition(_mid_frame_ms(_frame_at(self.state.span[0], fps), fps))

    def step_frame(self, direction: int) -> None:
        """One frame back or forward -- of *this* recording's frames.

        `_source_fps` rather than `tokens.PLAYER_FPS`: that constant is the
        rate recordings are made at by default, not the rate of the file
        open in the window. Stepping a 60 fps recording by 1/30 s moved two
        frames at a time, which makes frame-accurate trimming impossible on
        exactly the recordings someone would bother trimming precisely.
        """
        self.player.pause()
        fps = self._source_fps
        frame = _frame_at(self.state.position, fps) + direction
        target = max(self.state.start, min(frame / fps, self.state.end))
        for first, last in self.state.gaps:
            # Over what is cut out, to the frame after it or before.
            if first <= target + 0.4 / fps < last:
                target = last if direction > 0 else first - 1 / fps
        self.player.setPosition(_mid_frame_ms(_frame_at(target, fps), fps))
        self.state.position = target
        self.rail.sync()
        self._sync_transport()

    def toggle_mute(self) -> None:
        self._muted = not self._muted
        # The monitor follows the export decision so what you hear matches
        # what you would get -- but the *decision* is about the track, and
        # that is what the exporter reads.
        self._audio_out.setMuted(self._muted)
        self.rail.set_muted(self._muted)
        self._mark_dirty()
        self._sync_transport()

    def toggle_loop(self) -> None:
        self._loop = not self._loop
        self._sync_transport()

    def set_speed(self, speed: str) -> None:
        self._speed = speed
        self.player.setPlaybackRate(float(speed))
        self._sync_transport()

    def mark_in(self) -> None:
        # The frame on screen is the first one kept, so from where it starts.
        fps = self._source_fps
        self.state.start = min(
            _frame_at(self.state.position, fps) / fps, self.state.end - _M.MIN_RANGE_S
        )
        self.state.start = max(0.0, self.state.start)
        self._on_trim_changed()

    def mark_out(self) -> None:
        # And here the last one kept, so to where it ends.
        fps = self._source_fps
        self.state.end = max(
            (_frame_at(self.state.position, fps) + 1) / fps,
            self.state.start + _M.MIN_RANGE_S,
        )
        self.state.end = min(self.state.duration, self.state.end)
        self._on_trim_changed()

    def reset_trim(self) -> None:
        self.state.start = 0.0
        self.state.end = self.state.duration
        self.state.cuts = []
        self._cancel_cut()
        self._on_trim_changed()

    def mark_cut(self) -> None:
        """The frame on screen is the first left out; and the next time, the
        last."""
        fps = self._source_fps
        at = _frame_at(self.canvas.shown_at, fps)
        if self._cut_from is None:
            self._cut_from = at
            self.rail.set_pending_cut(at / fps)
            self.cut_button.set_text("Cut to here")
            return
        first, last = sorted((self._cut_from, at))
        if not self.state.cut_out(first / fps, (last + 1) / fps):
            self._report("That would leave nothing of the recording", ok=False)
            return
        self._cancel_cut()
        self._on_trim_changed()

    def _cancel_cut(self) -> None:
        """Forget a cut that was started and not finished."""
        self._cut_from = None
        self.rail.set_pending_cut(None)
        self.cut_button.set_text("Cut from here")

    def _on_trim_changed(self) -> None:
        self._mark_dirty()
        self.rail.sync()
        self._sync_all()

    def _on_scrubbed(self, seconds: float) -> None:
        self.player.pause()
        self.player.setPosition(int(seconds * 1000))
        self._sync_transport()

    # -- drawing on it -----------------------------------------------------

    def _on_marks_changed(self) -> None:
        self._mark_dirty()
        self._sync_readout()
        self._sync_mark_times()

    def _follow_selection(self) -> None:
        super()._follow_selection()
        self._sync_mark_times()

    def _sync_mark_times(self) -> None:
        """The row over the rail and the lane under it, for the mark that is
        selected, or the trim where none is."""
        mark = self.canvas.selected
        duration = self.state.duration

        def on(one: Shape) -> tuple[float, float]:
            start, end = one.span or (0.0, duration)
            return start, min(end, duration)

        cropping = self.canvas.is_cropping()
        self._row_heading.setText(
            "CROP" if cropping else "TRIM" if mark is None else "MARK"
        )
        for button in (
            self.mark_in_button, self.mark_out_button, self.cut_button, self.reset_button
        ):
            button.setVisible(mark is None and not cropping)
        for button in self._mark_row:
            button.setVisible(mark is not None)
        for button in self._crop_row:
            button.setVisible(cropping)
        if mark is not None:
            self.show_always_button.set_muted_look(mark.span is None)
        self._sync_readout()
        self.rail.set_spans(
            [on(other) for other in self._store.marks if other is not mark],
            None if mark is None else on(mark),
        )

    def show_mark_from(self) -> None:
        """The selected mark is first on the frame on screen. Between frames,
        as every time a mark is given here is: a frame's own is rounded on
        its way to more than one thing that compares it with this."""
        if self.canvas.selected is not None:
            span = self.canvas.selected.span or (0.0, self.state.duration)
            start = self.canvas.shown_at - 0.4 / self._source_fps
            end = span[1] if span[1] > start else self.state.duration
            self._set_span(start, end)

    def show_mark_to(self) -> None:
        """And here it is the last it is on."""
        if self.canvas.selected is not None:
            span = self.canvas.selected.span or (0.0, self.state.duration)
            end = self.canvas.shown_at + 0.6 / self._source_fps
            self._set_span(span[0] if span[0] < end else 0.0, end)

    def show_mark_always(self) -> None:
        if self.canvas.selected is not None:
            self._set_span(0.0, self.state.duration)

    def _on_span_dragged(self, start: float, end: float) -> None:
        self._set_span(start, end, merging="span")

    def _set_span(self, start: float, end: float, merging: str = "") -> None:
        duration, slack = self.state.duration, 0.5 / self._source_fps
        span = (max(0.0, start), min(duration, end))
        # The length a container gives is not always that of its last frame.
        if span[1] >= duration - slack:
            span = (span[0], _FOREVER_S)
        if span[0] <= slack and span[1] == _FOREVER_S:
            span = None
        mark = self.canvas.selected
        if span != mark.span:
            self.canvas.replace_selected(replace(mark, span=span), merging=merging)

    def _copy_document(self) -> None:
        self.copy_file()

    def _tools_floor(self) -> float:
        # Over the transport, which stays: what is drawn is on every frame,
        # and the others have to be reachable to see whether it fits them.
        return self.transport.y()

    def _set_annotating(self, annotating: bool) -> None:
        if annotating:
            self._close_menu()
            self._end_crop(apply=True)
            self.player.pause()
        # Before the bars are placed, for it takes its height from the
        # canvas they are over; and for as long as there is drawing, not for
        # as long as there is a mark selected, or the press that selects one
        # would move the picture under itself.
        self.rail.set_lane(annotating)
        super()._set_annotating(annotating)
        self._fit_footer()

    def _fit_footer(self) -> None:
        """To what a button that now says something longer has left."""
        self._elide_path()
        self._fit_status()

    def _place_overlays(self) -> None:
        self._place_floating()

    def _on_zoom(self, percent: int) -> None:
        self.canvas.set_zoom(percent)

    # -- cropping it --------------------------------------------------------

    def _toggle_cropping(self) -> None:
        if self.canvas.is_cropping():
            self._apply_crop()
            return
        if self.canvas.source_size.isEmpty():
            return
        self._close_menu()
        self._set_annotating(False)
        self._cancel_cut()
        self.player.pause()
        self.canvas.begin_crop()
        self.crop_button.setText("Done cropping")
        self._fit_footer()
        self._sync_mark_times()
        self._place_floating()

    def _apply_crop(self) -> None:
        self._end_crop(apply=True)

    def _cancel_crop(self) -> None:
        self._end_crop(apply=False)

    def _end_crop(self, *, apply: bool) -> None:
        if not self.canvas.is_cropping():
            return
        before = self.canvas.crop
        self.canvas.end_crop(apply)
        self.crop_button.setText("Crop")
        self._fit_footer()
        if self.canvas.crop != before:
            self._mark_dirty()
        self._sync_mark_times()
        self._place_floating()

    def _mark_dirty(self) -> None:
        self._saved = False
        self._last_export = None
        self._elide_path()
        self._sync_chrome()

    # -- keeping every readout saying the same thing ---------------------

    def _sync_all(self) -> None:
        self._sync_chrome()
        self._sync_transport()
        self._sync_readout()
        self.rail.sync()
        self._place_floating()

    def _sync_chrome(self) -> None:
        if self.path is None:
            self.set_detail("")
            self.status_icon.clear()
            self.status_label.setText("No recording open")
            self.status_label.setStyleSheet(f"color: {tokens.Win.TEXT_MUTED};")
            return
        size = self.canvas.source_size
        detail = []
        if not size.isEmpty():
            detail.append(f"{size.width()} × {size.height()}")
        # The file's own rate, read from its metadata (`_on_metadata`), not
        # the rate Snipux records at: a 60 fps recording labelled "30 fps"
        # contradicts the exporter, which already honours the real one.
        detail.append(f"{self._source_fps:g} fps")
        detail.append(format_clock(self.state.duration))
        self.set_detail(" · ".join(detail))

        pending = (
            "No pending edits" if self._saved
            else "Unsaved edits" if self._store or self.canvas.crop else "Unsaved trim"
        )
        colour = tokens.Win.TEXT_FAINT if self._saved else _C.DIRTY_FG
        self.pending_label.setText(f"●  {pending}")
        self.pending_label.setStyleSheet(f"color: {colour};")

        if not self._saved:
            status = "Edited — not exported"
        elif self._last_export is not None:
            # Stays up, rather than giving way to a bare "Saved" after a
            # few seconds: the name is the only thing that says the edit
            # went to a new file and where.
            status = f"Saved to {self._last_export.name}"
        else:
            status = "Saved"
        self._set_status(status, ok=self._saved)

        for fid, _glyph, label, _note, _rate in tokens.EXPORT_FORMATS:
            if fid == self._format:
                self.export_button.set_face(f"Export {label.split(' ')[0]}")
                break

    def _sync_transport(self) -> None:
        playing = (
            self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        )
        self.transport.play_button.set_glyph("pause" if playing else "play")
        self.canvas.set_paused(not playing)

        # Position *within the trim range* over the trimmed duration: what
        # you see is what you will get, so the numbers describe the clip
        # being made rather than the file it came from.
        within = self.state.within(self.state.position)
        self.transport.time_label.setText(
            f"{format_timecode(within)} / {format_clock(self.state.kept)}"
        )
        self.transport.mute_button.set_glyph("mute" if self._muted else "speaker")
        self.transport.mute_button.set_tone("danger" if self._muted else "idle")
        self.transport.mute_button.setToolTip(
            "Unmute — the export keeps audio (M)"
            if self._muted
            else "Mute — the export drops the audio track (M)"
        )
        self.transport.loop_button.set_tone("accent" if self._loop else "idle")
        self.transport.speed_button.set_text(f"{self._speed}×")
        self.transport.speed_button.set_tone(
            "idle" if self._speed == "1" else "accent"
        )
        self.transport.adjustSize()
        self._place_floating()

    def _sync_readout(self) -> None:
        self.readout.set_state(self.state, self.canvas.selected)
        self.reset_button.set_muted_look(not self.state.trimmed)
        trim = (
            f"trimmed to {format_clock(self.state.kept)}"
            if self.state.trimmed
            else "full length"
        )
        if self._store:
            count = len(self._store)
            trim += "  ·  1 mark" if count == 1 else f"  ·  {count} marks"
        kept = self.canvas.pending_crop or self.canvas.crop
        if self.canvas.is_cropping():
            self.readout.set_size(kept.size(), self.canvas.source_size)
        size = kept.size() if kept is not None else self.canvas.source_size
        dimensions = (
            f"{size.width()} × {size.height()}" if not size.isEmpty() else "—"
        )
        self.size_badge.setText(f"{dimensions}  ·  {trim}")
        self.size_badge.setStyleSheet(
            self.size_badge.styleSheet().split("color:")[0]
            + f"color: {_C.KEPT_FG if self.state.trimmed else _C.BADGE_FG};"
        )
        self.size_badge.adjustSize()

    def _place_floating(self) -> None:
        """The three things that sit over the canvas, positioned by hand.

        Absolute placement rather than a layout because all three are
        *over* the picture -- a layout would reserve space and shrink it.
        """
        inset_x, inset_y = _M.BADGE_INSET
        self.size_badge.move(inset_x, inset_y)
        self.zoom_badge.adjustSize()
        self.zoom_badge.move(
            self.canvas.width() - self.zoom_badge.width() - inset_x, inset_y
        )
        self.transport.move(
            round((self.canvas.width() - self.transport.width()) / 2),
            self.canvas.height() - self.transport.height() - _M.BAR_BOTTOM,
        )
        for widget in (self.size_badge, self.zoom_badge, self.transport):
            widget.raise_()
        if not hasattr(self, "_bar"):
            return
        # Hidden, not visible: a window not yet on screen has no visible
        # children.
        if self._bar.isHidden():
            self.canvas.set_floor(
                self.canvas.height() - self.transport.y() + _M.CROP_FLOOR_GAP
                if self.canvas.is_cropping() else 0
            )
            return
        self._place_bar()
        self.canvas.set_floor(
            self.canvas.height() - self.transport.y()
            + 2 * tokens.WinMetric.REVIEW_BAR_BOTTOM + self._bar.sizeHint().height()
        )
        for widget in (self._bar, self._tool_hint, self._style_popover, self._toast,
                       *self._family_menus.values()):
            widget.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._hide_menus()
        self._place_floating()
        if hasattr(self, "_tool_hint"):
            self._sync_tool_hint()
        self._elide_path()
        self._fit_status()

    def _elide_path(self) -> None:
        """Fit the path into whatever the footer left it.

        Elided at the *front*: the end of a path is the filename, which is
        what identifies the recording, and a middle elision would cut the
        one part worth reading.
        """
        shown = self._last_export or self.path
        full = output.display_path(shown) if shown is not None else ""
        metrics = QFontMetrics(self.path_label.font())
        self.path_label.setText(
            metrics.elidedText(full, Qt.TextElideMode.ElideLeft, self.footer_text_width())
        )
        self.path_label.setToolTip(full)

    # -- menus ------------------------------------------------------------

    def _close_menu(self) -> None:
        if self._menu is not None:
            self._menu.close()
            self._menu = None

    def _open_speed_menu(self) -> None:
        anchor = self.transport.speed_button
        self._close_menu()
        if self._menu_guard.blocks_reopen(anchor):
            # The press that closed this menu, arriving at the button
            # underneath -- not a new click. See MenuReopenGuard.
            return
        rows = [(value, f"{value}×", "", "", "") for value in tokens.SPEEDS]
        self._menu = FlowMenu(rows, self._speed, 110, guard=self._menu_guard)
        self._menu.chosen.connect(self.set_speed)
        self._menu.open_above(
            QRect(anchor.mapToGlobal(anchor.rect().topLeft()), anchor.size())
        )

    def _open_export_menu(self) -> None:
        self._close_menu()
        if self._menu_guard.blocks_reopen(self.export_button):
            # The press that closed this menu, arriving at the button
            # underneath -- not a new click. See MenuReopenGuard.
            return
        unavailable = self._export_unavailable()
        real_h264 = system_ffmpeg() is not None or platform.current.qt_encodes_h264
        rows = []
        for fid, _glyph, label, note, _rate in tokens.EXPORT_FORMATS:
            reason = unavailable.get(fid, "")
            size = "" if reason else f"{estimate_size_mb(fid, self.state.kept)} MB"
            if fid == "mp4":
                # The row promises what will actually be written. With a
                # system ffmpeg, or Windows' own encoder, that is H.264,
                # which is the handoff's own wording; otherwise it is MPEG-4
                # Part 2, which does not play in a browser and must not
                # claim to.
                label, note = (
                    ("MP4 (H.264)", note)
                    if real_h264
                    else ("MP4 (MPEG-4)", "Desktop players only.")
                )
            rows.append((fid, label, note, size, reason))
        self._menu = FlowMenu(
            rows, self._format, 298, footnote=tokens.EXPORT_FOOTNOTE,
            guard=self._menu_guard,
        )
        self._menu.chosen.connect(self._choose_format)
        anchor = self.export_button
        self._menu.open_above(
            QRect(anchor.mapToGlobal(anchor.rect().topLeft()), anchor.size())
        )

    def _choose_format(self, format_id: str) -> None:
        self._format = format_id
        self._sync_chrome()

    # -- keyboard ----------------------------------------------------------

    def keyPressEvent(self, event) -> None:
        if event.matches(QKeySequence.StandardKey.Open):
            self.choose_file()
            return
        # Ctrl+S is what a hand does after an edit. It did nothing, and an
        # edit that Ctrl+S does not save reads as an edit that cannot be.
        if self.path is not None and (
            event.matches(QKeySequence.StandardKey.Save)
            or (
                event.key() == Qt.Key.Key_E
                and event.modifiers() == Qt.KeyboardModifier.ControlModifier
            )
        ):
            self.run_export()
            event.accept()
            return
        key = event.key()
        if key == Qt.Key.Key_Escape and self._menu is not None:
            self._close_menu()
            return
        if self.canvas.is_cropping() and key in (
            Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter
        ):
            self._end_crop(apply=key != Qt.Key.Key_Escape)
            event.accept()
            return
        if (
            key == Qt.Key.Key_Escape
            and self._cut_from is not None
            and not self.canvas.is_annotating()
        ):
            self._cancel_cut()
            return
        if self.path is None:
            super().keyPressEvent(event)
            return
        if self._handle_tool_key(event):
            event.accept()
            return
        if self.canvas.has_active_label():
            # What the field has no use for is not the window's either.
            return
        actions = {
            Qt.Key.Key_Space: self.toggle_play,
            Qt.Key.Key_I: self.mark_in,
            Qt.Key.Key_O: self.mark_out,
            Qt.Key.Key_X: self.mark_cut,
            Qt.Key.Key_M: self.toggle_mute,
            Qt.Key.Key_L: self.toggle_loop,
            Qt.Key.Key_Left: lambda: self.step_frame(-1),
            Qt.Key.Key_Right: lambda: self.step_frame(1),
            # For while a mark is selected, which the arrows then move.
            Qt.Key.Key_Comma: lambda: self.step_frame(-1),
            Qt.Key.Key_Period: lambda: self.step_frame(1),
        }
        if self.canvas.is_annotating():
            # The letters are the tools' here, and M and L and the rest that
            # happen to be free would do something else entirely.
            actions = {k: a for k, a in actions.items() if k in _KEYS_WHILE_DRAWING}
        action = actions.get(key)
        if action is None:
            super().keyPressEvent(event)
            return
        action()
        event.accept()

    def closeEvent(self, event) -> None:
        # The trim lives nowhere but this window, so closing over one that
        # was never exported asks first -- as opening another file does.
        if self.has_unsaved_work and not self._confirm_discard():
            event.ignore()
            return
        self.cancel_export()
        # Stopped explicitly: a QMediaPlayer left playing keeps its decoder
        # and its audio device alive after the window is gone.
        self.player.stop()
        self._close_menu()
        super().closeEvent(event)

    # -- opening another file ---------------------------------------------

    def dragEnterEvent(self, event) -> None:
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()
            self._empty.set_drag_active(True)

    def dragLeaveEvent(self, event) -> None:
        self._empty.set_drag_active(False)

    def dropEvent(self, event) -> None:
        self._empty.set_drag_active(False)
        urls = [url for url in event.mimeData().urls() if url.isLocalFile()]
        if not urls:
            return
        event.acceptProposedAction()
        path = Path(urls[0].toLocalFile())
        if (
            path.suffix.lower() not in tokens.EDITOR_RECORDING_SUFFIXES
            and self.receivers(self.otherEditorRequested) > 0
        ):
            self.otherEditorRequested.emit(path)
            return
        self.open_path(path)

    def choose_file(self) -> None:
        """Open… and Ctrl+O: pick a recording and load it into this window."""
        if self.embedded:
            self.openFileRequested.emit()
            return
        folder = (
            self.path.parent if self.path is not None else setup_desktop.load_recording_folder()
        )
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Open a recording", str(folder), RECORDING_FILTER
        )
        if chosen:
            self.open_path(Path(chosen))

    def open_path(self, path: Path) -> None:
        """Load `path` in place of the recording this window shows.

        Not while an export is running: it is writing the current file's
        clip, and its finish would mark the wrong recording saved. And not
        over an unsaved trim without asking -- the trim lives nowhere but
        this window.
        """
        if self._export_busy:
            self._set_status("Wait for the export to finish first", ok=False)
            return
        if not path.is_file() or path.suffix.lower() not in tokens.EDITOR_RECORDING_SUFFIXES:
            QMessageBox.warning(
                self,
                "Could not open recording",
                f"{path.name}: Snipux opens .mp4, .webm, .mkv and .mov recordings.",
            )
            return
        if not self._saved and not self._confirm_discard():
            return
        self._close_menu()
        self._load(path)

    def _confirm_discard(self) -> bool:
        """The "Discard changes?" prompt Settings and the image editor show
        before throwing away unsaved work, here for an unexported trim.
        """
        if self._export_busy:
            answer = QMessageBox.question(
                self,
                "Stop exporting?",
                "This recording is still being exported. Stop, and discard the export?",
                QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            )
            return answer == QMessageBox.StandardButton.Discard
        answer = QMessageBox.question(
            self,
            "Discard changes?",
            "This recording has edits that have not been exported. Discard them?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard

    # -- the footer's three actions ---------------------------------------

    def _display_path(self) -> str:
        return output.display_path(self.path)

    def _destination_for(self, format_id: str) -> Path:
        suffix = {
            "frame": ".png", "mp4": ".mp4", "webm": ".webm", "gif": ".gif",
        }.get(format_id, ".mp4")
        stem = self.path.stem
        if self.state.trimmed and format_id != "frame":
            # A trimmed export is a different clip from the recording, so it
            # gets a different name -- PRESERVE_ORIGINAL means never writing
            # over what was recorded. A still is exempt: one frame is not
            # "trimmed", and a PNG called "(trimmed)" describes something
            # the file is not.
            stem = f"{stem} (trimmed)"
        if (self._store or self.canvas.crop) and format_id != "frame":
            stem = f"{self.path.stem} (edited)"
        candidate = self.path.with_name(stem + suffix)
        index = 2
        # Never the recording itself. An untrimmed MP4 export of an MP4
        # recording used to be handed its own path back, and ffmpeg refuses
        # to write the file it is reading ("Error opening output files").
        while candidate.exists() or candidate == self.path:
            candidate = self.path.with_name(f"{stem} {index}{suffix}")
            index += 1
        return candidate

    def _is_the_recording_already(self, format_id: str) -> bool:
        """Whether exporting `format_id` now would only reproduce the file
        that is open: same container, nothing cut, sound left alone."""
        return (
            format_id in ("mp4", "webm")
            and self.path.suffix.lower() == f".{format_id}"
            and not self.state.trimmed
            and not self._muted
            and not self._store
            and self.canvas.crop is None
        )

    def _export_unavailable(self) -> dict[str, str]:
        """`export_availability` for the recording that is open."""
        return export_availability(
            self.state.trimmed,
            webm_needs_encoding=not self._is_the_recording_already("webm"),
        )

    def run_export(self) -> None:
        self._close_menu()
        if self._export_busy:
            return
        self.canvas.commit_text()
        self._end_crop(apply=True)
        reason = self._export_unavailable().get(self._format)
        if reason:
            self._copy_when_exported = False
            self._report(reason, ok=False)
            return

        if self._format == "frame":
            destination = self._destination_for(self._format)
            try:
                written = export_frame(self.canvas.marked_frame(), destination)
            except (ValueError, OSError) as error:
                self._report(str(error), ok=False)
                return
            self._finish_export(written, mark_saved=False)
            return

        if self._is_the_recording_already(self._format):
            # Nothing to change, so nothing to write: re-encoding would
            # cost time and a generation of quality to produce the clip
            # that is already on disk. True with or without ffmpeg.
            self._saved = True
            self._sync_chrome()
            self._report(
                f"No edits to export — it is already {self.path.name}", ok=True
            )
            return

        if self.state.cuts and not self.state.segments:
            self._copy_when_exported = False
            self._report("Everything is cut out, so there is nothing to export", ok=False)
            return
        destination = self._destination_for(self._format)
        self._report("Exporting… 0%", ok=True, busy=True)
        marks = list(self._store.marks)
        binary = system_ffmpeg()
        if binary is not None:
            self._exporter = FfmpegExporter(
                self.path,
                destination,
                self.state,
                self._format,
                muted=self._muted,
                binary=binary,
                fps=self._source_fps,
                marks=marks,
                size=self.canvas.source_size,
                has_sound=bool(self.player.audioTracks()),
                crop=self.canvas.crop,
                parent=self,
            )
        elif self._format == "gif":
            self._exporter = GifExporter(
                self.path, destination, self.state,
                marks=marks, crop=self.canvas.crop, parent=self,
            )
        else:
            self._exporter = Exporter(
                self.path, destination, self.state,
                muted=self._muted, marks=marks, crop=self.canvas.crop, parent=self,
            )
        self._exporter.progressed.connect(self._on_export_progress)
        self._exporter.finished.connect(self._finish_export)
        self._exporter.failed.connect(self._fail_export)
        self._export_busy = True
        self._exported_edit = self._edit()
        self._exporter.start()

    def _edit(self) -> tuple:
        """What an export of this recording would be, now."""
        return (
            self.state.start, self.state.end, tuple(self.state.cuts),
            self._muted, self._store.marks, self.canvas.crop,
        )

    def _on_export_progress(self, fraction: float) -> None:
        if self._export_busy:
            self._report(f"Exporting… {int(fraction * 100)}%", ok=True, busy=True)

    def _fail_export(self, why: str) -> None:
        self._export_busy = False
        self._exporter = None
        self._copy_when_exported = False
        self._report(why, ok=False)

    def _finish_export(self, written: str, mark_saved: bool = True) -> None:
        # A still is not the clip: exporting one frame does not mean the
        # trim has been written anywhere, so it must not clear the dirty
        # mark.
        # And neither does a clip that has been edited since: what is on
        # screen then is a trim that exists nowhere but in this window.
        self._export_busy = False
        self._exporter = None
        copy, self._copy_when_exported = self._copy_when_exported and mark_saved, False
        outdated = mark_saved and self._edit() != self._exported_edit
        mark_saved = mark_saved and not outdated
        if mark_saved:
            self._saved = True
            self._last_export = Path(written)
            self._elide_path()
        self._sync_chrome()
        said = f"Saved to {Path(written).name}"
        if outdated:
            said += (
                ". Not copied: the edit has changed since"
                if copy else ". The edit has changed since"
            )
        self._report(said, ok=True)
        self.exported.emit(written)
        if mark_saved and copy:
            output.copy_file_to_clipboard(self._last_export)
            self._report(f"Saved and copied {self._last_export.name}", ok=True)

    def _set_status(self, message: str, *, ok: bool) -> None:
        colour = _C.SAVED_FG if ok else _C.DIRTY_FG
        self.status_label.setText(message)
        self.status_label.setStyleSheet(f"color: {colour};")
        self.status_label.setToolTip(message)
        self._fit_status()
        self.status_icon.setPixmap(
            design.icon("check" if ok else "pen", QColor(colour)).pixmap(QSize(14, 14))
        )

    def _fit_status(self) -> None:
        # Same reason as the trim readout: without a claimed width the
        # footer's stretch squeezed "Edited — not exported" down to
        # "Edited", which says something quite different.
        #
        # Up to the room there is: a reason a file will not play can be a
        # sentence long, and pushed the buttons off the window. The icon
        # and the gap after it come out of that room.
        room = self.footer_text_width() - 14 - 7
        self.status_label.setMinimumWidth(min(self.status_label.sizeHint().width(), room))

    def _report(self, message: str, *, ok: bool, busy: bool = False) -> None:
        self._set_status(message, ok=ok)
        if not busy and ok:
            QTimer.singleShot(4000, self._sync_chrome)

    def copy_file(self) -> None:
        """A file *reference*, not the bytes.

        Pastes into a chat, an upload field or a file manager, and does
        nothing in an image editor -- the same rule the capture flow's Copy
        follows for a recording.
        """
        # `output.copy_file_to_clipboard`, not a QMimeData built here: that
        # helper also sets the `x-special/gnome-copied-files` flavour, which
        # is the only one Nautilus reads for a paste, and percent-encodes
        # the URI. Every default filename contains spaces, so a hand-built
        # copy failed to paste into a GNOME file manager every single time.
        if self._export_busy:
            self._set_status("Wait for the export to finish first", ok=False)
            return
        self.canvas.commit_text()
        self._end_crop(apply=True)
        if not self._saved and self._format != "frame":
            # An edit that has not been written anywhere. Copying the
            # recording it was made on handed over the untrimmed original
            # with nothing to say so; the clip on screen is what Copy
            # means, so it is written first and that file is copied.
            self._copy_when_exported = True
            self.run_export()
            return
        target = self._last_export if self._last_export is not None else self.path
        output.copy_file_to_clipboard(target)
        self._report(f"Copied {target.name}", ok=True)

    def show_in_folder(self) -> None:
        from PyQt6.QtGui import QDesktopServices

        shown = self._last_export or self.path
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(shown.parent)))


class _RowButton(QWidget):
    """One of the trim row's three 26px controls.

    `edge` puts a 2px accent bar on the side the button affects -- left for
    `Start here`, right for `End here` -- so the pair reads as a range
    without either label having to say "of the clip".
    """

    clicked = pyqtSignal()

    def __init__(
        self,
        text: str,
        shortcut: str = "",
        *,
        edge: str = "",
        flat: bool = False,
        fits: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._text = text
        self._shortcut = shortcut
        self._edge = edge
        self._flat = flat
        self._hover = False
        self._muted = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(_M.ROW_BTN_H)
        metrics = QFontMetrics(_ui_font(11.5, 500))
        # Room for what else it is going to say, so that saying it moves
        # nothing.
        width = 20 + max(metrics.horizontalAdvance(each) for each in (text, fits))
        if edge:
            width += 8
        if shortcut:
            width += 6 + QFontMetrics(_mono_font(10)).horizontalAdvance(shortcut)
        self.setFixedWidth(width)

    def set_text(self, text: str) -> None:
        self._text = text
        self.update()

    def set_muted_look(self, muted: bool) -> None:
        """Reset greys out when there is nothing to reset."""
        self._muted = muted
        self.update()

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

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        if self._flat:
            background = QColor(tokens.Win.ROW_HOVER) if self._hover else QColor(
                Qt.GlobalColor.transparent
            )
            border = QColor(tokens.Win.FIELD_BORDER)
        else:
            background = QColor(
                tokens.Win.CONTROL_BG_HOVER if self._hover else tokens.Win.CONTROL_BG
            )
            border = QColor(tokens.Win.CONTROL_BORDER)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(body, 7, 7)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(border)
        painter.drawRoundedRect(body, 7, 7)

        x = 10.0
        if self._edge == "left":
            painter.fillRect(
                QRectF(x, (self.height() - 11) / 2, 2, 11), QColor(_C.TRIM)
            )
            x += 8

        if self._muted:
            colour = QColor(tokens.Win.TEXT_DISABLED)
        elif self._flat:
            colour = QColor(tokens.Win.TEXT_SECONDARY)
        else:
            colour = QColor(tokens.Win.TEXT_BODY)
        painter.setFont(_ui_font(11.5, 500))
        painter.setPen(colour)
        metrics = QFontMetrics(painter.font())
        width = metrics.horizontalAdvance(self._text)
        painter.drawText(
            QRectF(x, 0, width, self.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._text,
        )
        x += width

        if self._edge == "right":
            painter.fillRect(
                QRectF(x + 6, (self.height() - 11) / 2, 2, 11), QColor(_C.TRIM)
            )
            x += 8

        if self._shortcut:
            painter.setFont(_mono_font(10))
            painter.setPen(QColor(tokens.Win.TEXT_FAINT))
            painter.drawText(
                QRectF(x + 6, 0, self.width() - x - 6, self.height()),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                self._shortcut,
            )
        painter.end()


class _TrimReadout(QLabel):
    """The plain-language answer to "what am I about to export".

    Rich text rather than four labels: the sentence is one thing to read,
    and the two coloured figures -- what is kept, what is cut -- are the
    only parts that need their own colour.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFont(_mono_font(11.5))
        self.setStyleSheet(f"color: {tokens.Win.TEXT_MUTED}; border: none;")
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        # As wide as the row has left over, and never what stops the window
        # getting narrower.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        # Each clause as it is shown, and as it is measured.
        self._clauses: list[tuple[str, str]] = []

    def set_state(self, state: TrimState, mark: Shape | None = None) -> None:
        """Of the trim, or of when `mark` is there."""
        strong = tokens.Win.TEXT_PRIMARY
        if mark is not None:
            self._set_span(state, mark.span)
            return
        start, end = format_timecode(state.start), format_timecode(state.end)
        kept, whole = format_clock(state.kept), format_clock(state.duration)
        clauses = [
            (f"in <span style='color:{strong}'>{start}</span>", f"in {start}"),
            (f"out <span style='color:{strong}'>{end}</span>", f"out {end}"),
            (f"keeping <span style='color:{_C.KEPT_FG}'>{kept}</span> of {whole}",
             f"keeping {kept} of {whole}"),
        ]
        if state.cut_is_reportable:
            # Only when there is a figure to report -- see
            # `TrimState.cut_is_reportable`.
            cut = f"−{format_clock(state.cut)} cut"
            clauses.append((f"<span style='color:{_C.CUT_FG}'>{cut}</span>", cut))
        self._say(clauses)

    def set_size(self, kept: QSize, whole: QSize) -> None:
        """Of a crop."""
        strong = tokens.Win.TEXT_PRIMARY
        sizes = [f"{size.width()} × {size.height()}" for size in (kept, whole)]
        self._say([(
            f"keeping <span style='color:{strong}'>{sizes[0]}</span> of {sizes[1]}",
            f"keeping {sizes[0]} of {sizes[1]}",
        )])

    def _set_span(self, state: TrimState, span: tuple[float, float] | None) -> None:
        if span is None:
            self._say([("on the whole clip",) * 2])
            return
        strong = tokens.Win.TEXT_PRIMARY
        shown = [format_timecode(span[0]), format_timecode(min(span[1], state.duration))]
        rich = (f"<span style='color:{strong}'>{each}</span>" for each in shown)
        self._say([("on from {} to {}".format(*rich), "on from {} to {}".format(*shown))])

    def _say(self, clauses: list[tuple[str, str]]) -> None:
        self._clauses = clauses
        self._fit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        """As many clauses as there is room for, the last ones first: they
        are the figures the line exists to report, and the rail shows the
        others. Measured off the plain text, for `sizeHint()` on rich text
        under-reports."""
        metrics = QFontMetrics(self.font())
        clauses = self._clauses
        while len(clauses) > 1 and metrics.horizontalAdvance(
            " · ".join(plain for _rich, plain in clauses)
        ) + 6 > self.width():
            clauses = clauses[1:]
        self.setText(" · ".join(rich for rich, _plain in clauses))
