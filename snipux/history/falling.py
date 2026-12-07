"""What was thrown away, falling off the line."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QElapsedTimer, QPointF, Qt, QTimer
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QWidget

_FRAME_MS = 16
# Logical pixels and degrees, per second.
_GRAVITY = 2600.0
_JUMP = -260.0
_SPIN = 75.0
_SIDEWAYS = 60.0


@dataclass
class _Dropped:
    pixmap: QPixmap
    at: QPointF
    way: int        # -1 to the left, 1 to the right
    clock: QElapsedTimer


class Falling(QWidget):
    """Over the line, and through which everything on it is clicked."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._dropped: list[_Dropped] = []
        self._timer = QTimer(self)
        self._timer.setInterval(_FRAME_MS)
        self._timer.timeout.connect(self._on_frame)
        self.hide()

    def let_go(self, card: QWidget) -> None:
        clock = QElapsedTimer()
        clock.start()
        way = -1 if len(self._dropped) % 2 else 1
        self._dropped.append(_Dropped(card.grab(), QPointF(card.pos()), way, clock))
        self.show()
        self._timer.start()

    def stop(self) -> None:
        self._dropped.clear()
        self._timer.stop()
        self.hide()

    @property
    def count(self) -> int:
        return len(self._dropped)

    def _on_frame(self) -> None:
        self._dropped = [it for it in self._dropped if _where(it).y() < self.height()]
        if not self._dropped:
            self.stop()
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for it in self._dropped:
            size = it.pixmap.deviceIndependentSize()
            middle = QPointF(size.width(), size.height()) / 2
            painter.save()
            painter.translate(_where(it) + middle)
            painter.rotate(it.way * _SPIN * _seconds(it))
            painter.drawPixmap(-middle, it.pixmap)
            painter.restore()
        painter.end()


def _seconds(it: _Dropped) -> float:
    return it.clock.elapsed() / 1000


def _where(it: _Dropped) -> QPointF:
    t = _seconds(it)
    return it.at + QPointF(it.way * _SIDEWAYS * t, _JUMP * t + _GRAVITY * t * t / 2)
