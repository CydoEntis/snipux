"""A box already dragged out, and the rail under it put to use: a tool
picked and drawn with, or the snip finished."""

from __future__ import annotations

from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainter

from .. import props
from ..desk import SCENE, SELECTION, paint_desktop
from ..pointer import Move, span
from ..shot import Prop
from . import marks
from .base import START, SceneView, centred, put, scrim, selection, target
from .windows import pin_card

_UNDER_BOX = 8
_PICK = 0.3
_DRAW = (0.42, 0.72)
_CLICKS = (0.46, 0.59, 0.72)


def under_the_box(bar: Prop) -> QPointF:
    return centred(bar, SELECTION.bottom() + _UNDER_BOX, centre_x=SELECTION.center().x())


class RailScene(SceneView):
    """A tool picked on the rail, then used on the picture."""

    def build(self) -> None:
        tool = self.spec.target
        self.before = props.rail(tool, armed=False)
        self.after = props.rail(tool)
        self.at = under_the_box(self.before)
        self.moves = [Move(0.0, START), self.press(_PICK, target(self.before, self.at, "tool"))]
        self.moves += _drawing(self.spec.effect)

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        effect = self.spec.effect
        if effect == "numbers":
            for spot, click in zip(marks.NUMBER_SPOTS, _CLICKS):
                marks.numbers_at(painter, spot, str(_CLICKS.index(click) + 1), span(t, click, click + 0.05))
        else:
            {"arrow": marks.arrow, "blur": marks.blur}[effect](painter, span(t, *_DRAW))
        scrim(painter, SELECTION)
        selection(painter, SELECTION)
        put(painter, self.after if t >= _PICK else self.before, self.at)


def _drawing(effect: str) -> list[Move]:
    if effect == "numbers":
        return [Move(at, spot, press=True) for at, spot in zip(_CLICKS, marks.NUMBER_SPOTS)]
    start, end = {
        "arrow": (marks.ARROW_FROM, marks.ARROW_TO),
        "blur": (marks.BLUR_FROM, marks.BLUR_TO),
    }[effect]
    return [Move(_DRAW[0], start), Move(_DRAW[1], end, drag=True)]


class FinishScene(SceneView):
    """The snip finished: copied, or pinned from the menu beside Copy."""

    def build(self) -> None:
        self.rail = props.rail()
        self.rail_at = under_the_box(self.rail)
        self.moves = [Move(0.0, START)]
        if self.spec.target == "copy":
            self.done_at = 0.45
            self.moves.append(self.press(self.done_at, target(self.rail, self.rail_at, "copy")))
            self.menu = None
            return
        self.menu = props.finish_menu()
        arrow = target(self.rail, self.rail_at, "finish")
        self.menu_at = QPointF(
            min(arrow.right(), SCENE.width() - 6) - self.menu.size.width(),
            self.rail_at.y() - self.menu.size.height() - 6,
        )
        self.done_at = 0.66
        self.moves += [
            self.press(0.3, arrow),
            self.press(self.done_at, target(self.menu, self.menu_at, self.spec.target)),
        ]

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        closing = span(t, self.done_at + 0.04, self.done_at + 0.14)
        if self.spec.effect == "pinned":
            _pinned(painter, closing)
        overlay = 1 - closing
        painter.save()
        painter.setOpacity(overlay)
        scrim(painter, SELECTION)
        selection(painter, SELECTION)
        put(painter, self.rail, self.rail_at)
        if self.menu is not None:
            put(painter, self.menu, self.menu_at, span(t, 0.31, 0.35))
        painter.restore()
        if self.spec.effect == "copied":
            marks.copied(painter, span(t, self.done_at + 0.05, 0.98), QPointF(SCENE.width() / 2, SCENE.height() - 24))


def _pinned(painter: QPainter, k: float) -> None:
    """The box's picture, lifted off the screen as a pin."""
    if k <= 0:
        return
    painter.save()
    painter.setOpacity(k)
    pin_card(painter, SELECTION, SELECTION.topLeft())
    painter.restore()
