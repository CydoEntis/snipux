"""The bars that stay up while something runs: a recording's, a scrolling
screenshot's, and Instant replay's."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from snipux.i18n import tr
from snipux.rail import style

from .. import props
from ..desk import SCENE, SELECTION, WINDOW, paint_desktop, paint_long_page
from ..pointer import Move, span
from .base import START, SceneView, centred, label, put, scrim, selection, target

_UNDER_BOX = 8
_SCROLLED = 120
_WHEEL = (0.1, 0.62)
_TALL = QRectF(232, 14, 176, 272)


class RecordingScene(SceneView):
    """A recording running inside its red frame, and Stop pressed."""

    def build(self) -> None:
        self.bar = props.recording_bar()
        self.at = centred(self.bar, SELECTION.bottom() + _UNDER_BOX, centre_x=SELECTION.center().x())
        self.moves = [Move(0.0, START), self.press(0.55, target(self.bar, self.at, "stop"))]

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        running = 1 - span(t, 0.6, 0.68)
        painter.save()
        painter.setOpacity(running)
        painter.setPen(QPen(style.colour("stop"), 3))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(SELECTION.adjusted(-2, -2, 2, 2))
        put(painter, self.bar, self.at)
        painter.restore()
        label(painter, tr("Saving…"), SELECTION.center(), span(t, 0.62, 0.68) * (1 - span(t, 0.9, 0.97)))


class ScrollingScene(SceneView):
    """The page scrolled under its box, Done pressed, and the tall picture
    that comes of it."""

    def build(self) -> None:
        self.bar = props.scrolling_bar()
        self.at = centred(self.bar, SELECTION.bottom() + _UNDER_BOX, centre_x=SELECTION.center().x())
        centre = SELECTION.center()
        jiggle = [Move(_WHEEL[0] + index * 0.1, centre + QPointF(0, 6 if index % 2 else -6))
                  for index in range(6)]
        self.done_at = 0.74
        self.moves = [Move(0.0, START), *jiggle,
                      self.press(self.done_at, target(self.bar, self.at, "done"))]

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter, page_offset=_SCROLLED * span(t, *_WHEEL))
        closing = span(t, self.done_at + 0.03, self.done_at + 0.1)
        painter.save()
        painter.setOpacity(1 - closing)
        scrim(painter, SELECTION)
        selection(painter, SELECTION)
        put(painter, self.bar, self.at)
        painter.restore()
        _tall_picture(painter, closing)


def _tall_picture(painter: QPainter, k: float) -> None:
    """The joined picture: the box's width, as long as the scrolling went."""
    if k <= 0:
        return
    source = QRectF(SELECTION.left(), SELECTION.top(), SELECTION.width(),
                    WINDOW.bottom() - SELECTION.top() + _SCROLLED + 60)
    scale = min(_TALL.width() / source.width(), _TALL.height() / source.height())
    card = QRectF(0, 0, source.width() * scale, source.height() * scale)
    card.moveCenter(_TALL.center() + QPointF(0, (1 - k) * 30))
    painter.save()
    painter.setOpacity(k)
    scrim(painter, None, 0.8)
    painter.fillRect(card.translated(0, 4), QColor(0, 0, 0, 60))
    painter.setClipRect(card)
    painter.translate(card.topLeft())
    painter.scale(scale, scale)
    painter.translate(-source.topLeft())
    paint_long_page(painter)
    painter.restore()


class ReplayScene(SceneView):
    """Instant replay's bar, and Save pressed."""

    def build(self) -> None:
        self.bar = props.replay_bar()
        self.at = centred(self.bar, SCENE.height() - self.bar.size.height() - 22)
        self.moves = [Move(0.0, START), self.press(0.5, target(self.bar, self.at, "save"))]

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        put(painter, self.bar, self.at, span(t, 0.04, 0.12) * (1 - span(t, 0.55, 0.6)))
        label(painter, tr("Saving…"), QPointF(SCENE.width() / 2, SCENE.height() - 40),
              span(t, 0.58, 0.64) * (1 - span(t, 0.9, 0.97)))
