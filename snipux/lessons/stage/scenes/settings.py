"""A row of Settings put to use: a switch turned on, or a word typed in and
added."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainter

from .. import settingsprops
from ..desk import SCENE, paint_desktop
from ..pointer import Move, span
from .base import START, SceneView, put, target
from .windows import frame

# A word for the lesson to type: a code name, as the row's own note suggests.
_WORD = "Falcon"
_TYPING = (0.3, 0.56)
_ADD_AT = 0.7
_TOGGLE_AT = 0.45
_MARGIN = 22


class SettingsScene(SceneView):
    def build(self) -> None:
        if self.spec.target == "replay":
            self.frames = [settingsprops.replay_toggle(False), settingsprops.replay_toggle(True)]
        else:
            typed = [settingsprops.words_field(_WORD[:count]) for count in range(len(_WORD) + 1)]
            self.frames = [*typed, settingsprops.words_field("", _WORD)]
        first = self.frames[0]
        self.window = QRectF(0, 0, first.size.width() + 2 * _MARGIN, 0)
        self.window.setHeight(max(frame.size.height() for frame in self.frames) + 26 + 2 * _MARGIN)
        self.window.moveCenter(QPointF(SCENE.width() / 2, SCENE.height() / 2))
        self.at = self.window.topLeft() + QPointF(_MARGIN, 26 + _MARGIN)
        self.moves = [Move(0.0, START), *self._presses(first)]

    def _presses(self, first) -> list[Move]:
        if self.spec.target == "replay":
            return [self.press(_TOGGLE_AT, target(first, self.at, "replay"))]
        return [
            self.press(_TYPING[0] - 0.05, target(first, self.at, "words")),
            self.press(_ADD_AT, target(self.frames[-2], self.at, "add")),
        ]

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        frame(painter, self.window, footer=False)
        put(painter, self._frame_at(t), self.at)

    def _frame_at(self, t: float):
        if self.spec.target == "replay":
            return self.frames[1 if t >= _TOGGLE_AT else 0]
        if t >= _ADD_AT:
            return self.frames[-1]
        letters = round(span(t, *_TYPING) * len(_WORD)) if t >= _TYPING[0] else 0
        return self.frames[letters]
