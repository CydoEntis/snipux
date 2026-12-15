"""What every lesson picture has: the screen, a control lit up, and the
pointer working it.

A subclass sets `moves` in `build`, with `light` for each control a press
lands on, and paints what is on the screen at loop time `t` in
`paint_screen`. Everything is in scene units.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen

from snipux.winchrome import ui_font

from .. import pointer
from ..desk import SCENE
from ..shot import Prop
from ...model import Scene

# How long before its press the control the pointer is after lights up.
_RING_LEAD = 0.22
_SCRIM = QColor(0, 0, 0, 115)
_EDGE = QColor(255, 255, 255, 215)
_HANDLE = 3.2


class SceneView:
    def __init__(self, spec: Scene):
        self.spec = spec
        self.moves: list[pointer.Move] = []
        # (when it is pressed, how long before it lights, the control).
        self.lit: list[tuple[float, float, QRectF]] = []
        self.build()

    def build(self) -> None:
        raise NotImplementedError

    def paint(self, painter: QPainter, t: float) -> None:
        self.paint_screen(painter, t)
        for press, lead, rect in self.lit:
            pointer.ring(painter, rect, _ring_strength(press, lead, t))
        pointer.paint(painter, self.moves, t)

    def paint_screen(self, painter: QPainter, t: float) -> None:
        raise NotImplementedError

    def press(self, at: float, rect: QRectF, *, lead: float = _RING_LEAD) -> pointer.Move:
        """The pointer goes to `rect` and presses it at `at`, lit up `lead`
        before -- less for a control in a menu that opens late."""
        self.lit.append((at, lead, rect))
        return pointer.Move(at, rect.center(), press=True)

    @property
    def press_at(self) -> float:
        """When the first click lands, or the end of the loop with none."""
        return next((move.at for move in self.moves if move.press), 1.0)


def _ring_strength(press: float, lead: float, t: float) -> float:
    rising = pointer.span(t, press - lead, press - lead + 0.08)
    return rising * (1 - pointer.span(t, press + 0.02, press + 0.08))


def centred(prop: Prop, top: float, *, centre_x: float | None = None) -> QPointF:
    """Where `prop` goes to sit centred on `centre_x` at `top`, kept on the
    stage."""
    middle = SCENE.width() / 2 if centre_x is None else centre_x
    left = min(max(middle - prop.size.width() / 2, 6), SCENE.width() - prop.size.width() - 6)
    return QPointF(left, top)


def put(painter: QPainter, prop: Prop, at: QPointF, opacity: float = 1.0) -> None:
    if opacity <= 0:
        return
    painter.save()
    painter.setOpacity(painter.opacity() * opacity)
    painter.drawPixmap(at, prop.picture)
    painter.restore()


def target(prop: Prop, at: QPointF, name: str) -> QRectF:
    """`prop`'s control `name`, on the stage, with `prop` put at `at`."""
    return prop.targets[name].translated(at)


def scrim(painter: QPainter, hole: QRectF | None, strength: float = 1.0) -> None:
    """The dimming a snip lays over the screen, clear inside `hole`."""
    if strength <= 0:
        return
    area = QPainterPath()
    area.addRect(QRectF(QPointF(0, 0), SCENE))
    if hole is not None and not hole.isEmpty():
        cut = QPainterPath()
        cut.addRect(hole)
        area = area.subtracted(cut)
    colour = QColor(_SCRIM)
    colour.setAlphaF(_SCRIM.alphaF() * strength)
    painter.fillPath(area, colour)


def selection(painter: QPainter, rect: QRectF) -> None:
    """The edge and handles a dragged box has."""
    painter.setPen(QPen(_EDGE, 1.4))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(rect)
    painter.setPen(QPen(QColor(0, 0, 0, 90), 1))
    painter.setBrush(QColor("#ffffff"))
    for corner in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()):
        painter.drawEllipse(corner, _HANDLE, _HANDLE)


def label(painter: QPainter, text: str, centre: QPointF, strength: float = 1.0) -> None:
    """A dark pill of words, as a snip's toasts and size chips are."""
    if strength <= 0:
        return
    font = ui_font(9.5, 600)
    width = QFontMetricsF(font).horizontalAdvance(text) + 20
    pill = QRectF(centre.x() - width / 2, centre.y() - 11, width, 22)
    painter.save()
    painter.setOpacity(painter.opacity() * strength)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(20, 22, 26, 225))
    painter.drawRoundedRect(pill, 11, 11)
    painter.setFont(font)
    painter.setPen(QColor("#ffffff"))
    painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
    painter.restore()


START = QPointF(SCENE.width() * 0.86, SCENE.height() * 0.9)
