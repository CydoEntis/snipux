"""The tray menu opened from Snipux's icon, a row chosen, and what that row
starts acted out on the screen."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter

from snipux.winchrome.titlebar import title_bar_mark_pixmap

from .. import props
from ..desk import BUTTON, LINES, SCENE, paint_desktop
from ..pointer import Move, span
from . import marks, windows
from .base import SceneView, put, target

_BAR_H = 24
_ICON = 14
TASKBAR = QRectF(0, SCENE.height() - _BAR_H, SCENE.width(), _BAR_H)
ICON = QRectF(SCENE.width() - 52, TASKBAR.center().y() - _ICON / 2, _ICON, _ICON)
_OPEN, _CHOSEN = 0.2, 0.56
_EFFECT = (0.64, 0.95)


class TrayScene(SceneView):
    def build(self) -> None:
        self.menu = props.tray_menu()
        self.menu_at = QPointF(
            ICON.right() + 12 - self.menu.size.width(),
            TASKBAR.top() - self.menu.size.height() - 4,
        )
        self.sub = None
        self.moves = [Move(0.0, QPointF(330, 150)), self.press(_OPEN, ICON)]
        name = self.spec.target
        if name in self.menu.targets:
            self.moves.append(self.press(_CHOSEN, target(self.menu, self.menu_at, name)))
        else:
            self._through_tools(name)
        self.moves += _acting(self.spec.effect)

    def _through_tools(self, name: str) -> None:
        tools = target(self.menu, self.menu_at, "tools")
        self.sub = props.tools_menu()
        self.sub_at = QPointF(self.menu_at.x() - self.sub.size.width() + 4, tools.top() - 6)
        self.moves += [
            Move(_CHOSEN - 0.16, tools.center()),
            Move(_CHOSEN - 0.08, QPointF(tools.left() - 6, tools.center().y())),
            self.press(_CHOSEN, target(self.sub, self.sub_at, name), lead=0.08),
        ]

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        _effect(painter, self.spec.effect, span(t, *_EFFECT))
        _taskbar(painter)
        open_ = span(t, _OPEN + 0.01, _OPEN + 0.05) * (1 - span(t, _CHOSEN + 0.03, _CHOSEN + 0.08))
        put(painter, self.menu, self.menu_at, open_)
        if self.sub is not None:
            put(painter, self.sub, self.sub_at, open_ * span(t, _CHOSEN - 0.13, _CHOSEN - 0.1))


def _taskbar(painter: QPainter) -> None:
    painter.fillRect(TASKBAR, QColor(14, 16, 20, 230))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 90))
    for index in range(3):
        painter.drawEllipse(QPointF(ICON.left() - 18 - index * 18, ICON.center().y()), 4, 4)
    mark = title_bar_mark_pixmap(_ICON)
    if not mark.isNull():
        painter.drawPixmap(ICON.toRect(), mark)


def _acting(effect: str) -> list[Move]:
    """What the pointer does once the row has been chosen."""
    if effect == "text":
        first, last = LINES[0], LINES[-1]
        return [Move(0.66, first.topLeft() - QPointF(6, 6)),
                Move(0.84, last.bottomRight() + QPointF(6, 6), drag=True)]
    if effect == "guide":
        return [Move(0.8, BUTTON.center(), press=True)]
    if effect == "draw":
        return [Move(0.66 + 0.29 * index / 8, _loop_point(index / 8), drag=index > 0)
                for index in range(9)]
    return []


def _loop_point(k: float) -> QPointF:
    turn = 2 * math.pi * 1.1 * k - math.pi / 2
    return marks.SCRIBBLE_CENTRE + QPointF(math.cos(turn) * 66, math.sin(turn) * 24)


def _effect(painter: QPainter, effect: str, k: float) -> None:
    if effect == "text":
        marks.read_words(painter, span(k, 0.06, 0.7))
        marks.copied(painter, span(k, 0.72, 1.0), QPointF(SCENE.width() / 2, TASKBAR.top() - 22))
    elif effect == "guide":
        marks.guide_step(painter, span(k, 0.5, 1.0))
    elif effect == "draw":
        marks.scribble(painter, k)
    elif effect == "ruler":
        marks.ruler(painter, k)
    elif effect == "" and k > 0:
        windows.editor(painter, k)
