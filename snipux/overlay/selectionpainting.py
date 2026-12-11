"""The scrim, and the selection's own frame: its dashed edge and handles.

The scrim is painted, never a translucent child stacked over the window: a
full-window child would sit above the ink and eat its mouse events.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRegion

from snipux import design
from snipux.overlay import selectionframe
from snipux.overlay.part import OverlayPart
from snipux.overlay.selectionframe import (
    CORNER_HANDLES, EDGE_HANDLES, LEFT_HANDLES, TOP_HANDLES, Handle,
)
from snipux.rail import style

# Antialiased edges and a pen's half-width reach a pixel or two past the
# geometry they are drawn from; a partial repaint is padded by this.
REPAINT_MARGIN = 4
# Not paintEvent's own cadence, or the ants would run faster whenever
# something else repaints.
ANTS_TIMER_INTERVAL_MS = 33

# The scrim over everything but the selection, lighter before there is one,
# and lighter still around a recording about to be made.
DIM = QColor(0, 0, 0, round(0.32 * 255))
DIM_UNSELECTED = QColor(8, 9, 11, round(0.3 * 255))
DIM_RECORDING = QColor(8, 9, 11, round(0.25 * 255))

EDGE_W = 2.0
EDGE = QColor(255, 255, 255, round(0.7 * 255))
# On and off, in pen widths.
DASH = (4.0, 3.0)
RECORDING_EDGE_W = 2.0
HANDLE_FILL = QColor("#ffffff")
HANDLE_RING = QColor(0, 0, 0, round(0.35 * 255))
PILL_RADIUS = 2
CORNER_RADIUS = 2


class SelectionPainter(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        self.dash_offset = 0.0
        self.ants_timer = QTimer(self)
        self.ants_timer.setInterval(ANTS_TIMER_INTERVAL_MS)
        self.ants_timer.timeout.connect(self.advance_ants)

    def advance_ants(self) -> None:
        """One animation frame: the share of a full dash cycle one timer
        interval covers, so a lap takes `ANTS_PERIOD_MS` at any tick rate."""
        cycle = sum(DASH)
        step = cycle * ANTS_TIMER_INTERVAL_MS / design.tokens.Metric.ANTS_PERIOD_MS
        self.dash_offset = (self.dash_offset + step) % cycle
        if self.window.selection.rect is None:
            # No stroke, so nothing on screen changed. This tick used to
            # repaint every monitor 30 times a second for as long as the
            # overlay was open.
            return
        self.window.update(self._stroke_region())

    def _stroke_region(self) -> QRegion:
        """The band the stroke is drawn in: all a tick of the ants changes."""
        reach = math.ceil(EDGE_W) + 1
        selection = QRectF(self.window.selection.rect).toAlignedRect()
        return QRegion(selection.adjusted(-reach, -reach, reach, reach)) - QRegion(
            selection.adjusted(reach, reach, -reach, -reach)
        )

    def chrome_region(self) -> QRegion:
        """Everything painted because of the current selection, window-local:
        the undimmed hole, the stroke, the handles that overhang it, and the
        chips around it. Empty with no selection.

        What a change of selection has to repaint is this region before the
        change joined with this region after it. The rest of the window --
        most of several monitors -- is the same dimmed frame either way.
        """
        window = self.window
        if window.selection.rect is None:
            return QRegion()
        margin = REPAINT_MARGIN
        reach = margin + selectionframe.CORNER_HIT_OFFSET
        selection = QRectF(window.selection.rect).toAlignedRect()
        region = QRegion(selection.adjusted(-reach, -reach, reach, reach))
        badge = window.mode_badge.rect()
        for chip in (*window.chips.rects(), *([badge] if badge else [])):
            region += chip.toAlignedRect().adjusted(-margin, -margin, margin, margin)
        return region

    def scrim_colour(self) -> QColor:
        if self.window.recording.armed:
            return DIM_RECORDING
        return DIM_UNSELECTED if self.window.selection.rect is None else DIM

    def paint_scrim(self, painter: QPainter) -> None:
        """One even-odd fill dims the window and leaves the selection out, so
        there is no second step that could disagree at its edge."""
        window = self.window
        widget_rect = QRectF(window.rect())
        path = QPainterPath()
        path.addRect(widget_rect)
        if window.selection.rect is not None:
            hole = QRectF(window.selection.rect).intersected(widget_rect)
            if not hole.isEmpty():
                path.addRect(hole)
        path.setFillRule(Qt.FillRule.OddEvenFill)
        painter.fillPath(path, self.scrim_colour())

    def paint_frame(self, painter: QPainter) -> None:
        self._paint_stroke(painter)
        self._paint_handles(painter)

    def stroke_pen(self) -> QPen:
        """Dashed white, marching; solid red around a recording about to be
        made."""
        if self.window.recording.armed:
            return QPen(style.colour("stop"), RECORDING_EDGE_W)
        pen = QPen(EDGE, EDGE_W)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        pen.setDashPattern(list(DASH))
        pen.setDashOffset(self.dash_offset)
        return pen

    def _paint_stroke(self, painter: QPainter) -> None:
        pen = self.stroke_pen()
        half = pen.widthF() / 2
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(pen)
        if self.window.selection.outline is not None:
            painter.drawPath(self.window.selection.outline)
            return
        painter.drawRect(
            QRectF(self.window.selection.rect).adjusted(half, half, -half, -half)
        )

    def _paint_handles(self, painter: QPainter) -> None:
        selection = self.window.selection
        painter.setPen(QPen(HANDLE_RING, 1))
        painter.setBrush(HANDLE_FILL)
        for handle in EDGE_HANDLES:
            painter.drawRoundedRect(
                selection.edge_handle_rect(handle), PILL_RADIUS, PILL_RADIUS
            )
        for handle in CORNER_HANDLES:
            for arm in _corner_arms(selection.corner_handle_rect(handle).center(), handle):
                painter.drawRoundedRect(arm, ARM_RADIUS, ARM_RADIUS)


# A corner is an L of two white arms, the way the reference draws them: long
# enough to see at a glance, thick enough to grab, and a bare dot is neither.
ARM_LENGTH = 18
ARM_THICKNESS = 6
ARM_RADIUS = 1.5


def _corner_arms(corner: QPointF, handle: Handle) -> tuple[QRectF, QRectF]:
    """The two arms of a corner's L, window-local: one along each edge, the
    corner point on their outer ends and the arms running inward from it."""
    inward_x = 1 if handle in LEFT_HANDLES else -1
    inward_y = 1 if handle in TOP_HANDLES else -1
    x, y = corner.x(), corner.y()
    a, t = ARM_LENGTH, ARM_THICKNESS
    horizontal = QRectF(
        x if inward_x > 0 else x - a, y if inward_y > 0 else y - t, a, t
    )
    vertical = QRectF(
        x if inward_x > 0 else x - t, y if inward_y > 0 else y - a, t, a
    )
    return horizontal, vertical
