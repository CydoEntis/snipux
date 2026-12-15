"""Starting a snip: the bar at the top, its menu, and dragging out a box."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainter

from .. import props
from ..desk import SELECTION, paint_desktop
from ..pointer import Move, span
from . import marks
from .base import START, SceneView, centred, label, put, scrim, selection, target

_BAR_TOP = 12
_DRAG = (0.22, 0.52)
_UNDER_BOX = 8


class SelectScene(SceneView):
    """A box dragged out, and the bar that comes up under it: the annotate
    rail, the record rail, or for a scrolling screenshot its own bar."""

    def build(self) -> None:
        effect = self.spec.effect
        self.bar = {"record": props.record_rail, "page": props.scrolling_bar}.get(
            effect, props.rail
        )()
        self.bar_at = centred(self.bar, SELECTION.bottom() + _UNDER_BOX, centre_x=SELECTION.center().x())
        self.moves = [
            Move(0.0, START), Move(_DRAG[0], SELECTION.topLeft()),
            Move(_DRAG[1], SELECTION.bottomRight(), drag=True),
        ]
        if effect == "record":
            self.moves.append(self.press(0.8, target(self.bar, self.bar_at, "record")))

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        box = dragged(t)
        scrim(painter, box)
        if box.isEmpty():
            return
        selection(painter, box)
        sizing = span(t, _DRAG[0], _DRAG[0] + 0.04) * (1 - span(t, _DRAG[1] + 0.06, _DRAG[1] + 0.1))
        size = f"{round(box.width() * 2)} × {round(box.height() * 2)}"
        label(painter, size, QPointF(box.center().x(), box.top() - 14), sizing)
        put(painter, self.bar, self.bar_at, span(t, _DRAG[1] + 0.04, _DRAG[1] + 0.12))


def dragged(t: float) -> QRectF:
    """The box at `t`, as far as the drag has got."""
    k = span(t, _DRAG[0], _DRAG[1])
    if k <= 0:
        return QRectF()
    return QRectF(SELECTION.topLeft(), SELECTION.topLeft() + (SELECTION.bottomRight() - SELECTION.topLeft()) * k)


class ChooserScene(SceneView):
    """The bar at the top of a snip, before anything is dragged: one of its
    buttons pressed."""

    def build(self) -> None:
        name = self.spec.target
        self.before = props.chooser()
        self.after = props.chooser("record") if name == "record" else props.chooser(hiding=True)
        self.at = centred(self.before, _BAR_TOP)
        self.moves = [Move(0.0, START), self.press(0.45, target(self.before, self.at, name))]

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        if self.spec.effect == "secrets":
            marks.secrets(painter, span(t, 0.55, 0.7))
            box = dragged(t - 0.4) if t > 0.62 else QRectF()
            scrim(painter, box)
            if not box.isEmpty():
                selection(painter, box)
        else:
            scrim(painter, None)
        put(painter, self.after if t >= self.press_at else self.before, self.at)


class ModesScene(SceneView):
    """The bar's menu of what to capture, opened and a mode picked."""

    def build(self) -> None:
        self.bar = props.chooser()
        self.bar_at = centred(self.bar, _BAR_TOP)
        self.menu = props.capture_menu()
        area = target(self.bar, self.bar_at, "area")
        self.menu_at = centred(self.menu, area.bottom() + 6, centre_x=area.center().x())
        self.moves = [
            Move(0.0, START), self.press(0.3, area),
            self.press(0.66, target(self.menu, self.menu_at, self.spec.target)),
        ]

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        scrim(painter, None)
        put(painter, self.bar, self.bar_at)
        shown = span(t, 0.31, 0.36) * (1 - span(t, 0.74, 0.8))
        put(painter, self.menu, self.menu_at, shown)

