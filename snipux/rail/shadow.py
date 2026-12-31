"""The soft shadow under a bar or a menu.

A widget of its own stacked just under what it follows: a bar is exactly the
size of its ground, so it has nowhere to paint one, and the graphics effect
that could is already taken by the way it comes and goes.
"""

from __future__ import annotations

import shiboken6
from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

# `0 12px 32px rgba(0,0,0,0.45)`, as layers of faint fill.
_DROP, _SPREAD, _STEPS = 12, 20, 10
_ALPHA = 0.45


class Shadow(QWidget):
    def __init__(self, target: QWidget, radius: int):
        super().__init__(target.parentWidget())
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setObjectName("snipux-shadow")
        self._target = target
        self._radius = radius

    def follow(self) -> None:
        target = self._target
        self.setGeometry(
            target.geometry().adjusted(-_SPREAD, -_SPREAD + _DROP, _SPREAD, _SPREAD + _DROP)
        )
        self.setVisible(not target.isHidden())
        self.stackUnder(target)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Nothing under the bar itself, which is not quite opaque.
        outside = QPainterPath()
        outside.addRect(QRectF(self.rect()))
        hole = QPainterPath()
        hole.addRoundedRect(
            QRectF(self._target.geometry().translated(-self.pos())),
            self._radius, self._radius,
        )
        painter.setClipPath(outside.subtracted(hole))
        painter.setPen(Qt.PenStyle.NoPen)
        core = QRectF(self.rect()).adjusted(_SPREAD, _SPREAD, -_SPREAD, -_SPREAD)
        for step in range(_STEPS):
            grow = _SPREAD * (1 - 2 * step / _STEPS)
            rect = core.adjusted(-grow, -grow, grow, grow)
            radius = max(2.0, self._radius + grow)
            # Fainter the further out, so no edge of it can be made out.
            share = (step + 1) / (_STEPS * (_STEPS + 1) / 2)
            painter.setBrush(QColor(0, 0, 0, round(255 * _ALPHA * share)))
            painter.drawRoundedRect(rect, radius, radius)
        painter.end()


class _Follower(QObject):
    """The target's event filter, a child of it, so the two go together."""

    _FOLLOWED = (
        QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide,
        QEvent.Type.ZOrderChange,
    )

    def __init__(self, target: QWidget, radius: int):
        super().__init__(target)
        self._radius = radius
        self._shadow: Shadow | None = None
        target.installEventFilter(self)

    def eventFilter(self, target, event) -> bool:
        if event.type() == QEvent.Type.ParentChange:
            self.drop()
        elif event.type() in self._FOLLOWED and not target.isWindow():
            if self._shadow is None and event.type() == QEvent.Type.Show:
                self._shadow = Shadow(target, self._radius)
            if self._shadow is not None and shiboken6.isValid(self._shadow):
                self._shadow.follow()
        return False

    def drop(self) -> None:
        # The window going takes the shadow with it, in either order.
        if self._shadow is not None and shiboken6.isValid(self._shadow):
            self._shadow.deleteLater()
        self._shadow = None


def cast(target: QWidget, radius: int) -> None:
    """Give `target`, a child of the window it floats over, a shadow."""
    follower = _Follower(target, radius)
    # Through a lambda: connected straight to the method, PySide looks the slot
    # up on the follower while both are being torn down, and can fail to.
    target.destroyed.connect(lambda *_: follower.drop())


def take_away(target: QWidget) -> None:
    """Undo `cast`, for a target that is drawn flat."""
    for follower in target.children():
        if isinstance(follower, _Follower):
            target.removeEventFilter(follower)
            follower.drop()
