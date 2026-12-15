"""Scenes in Snipux's own windows: the image editor's backdrop, the video
editor's trim and export, and a pin left floating over another program."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from snipux.design import tokens
from snipux.i18n import tr

from ..desk import IMAGE, SCENE, paint_desktop
from ..pointer import Move, span
from .base import START, SceneView, label
from .windows import FRAME, button, editor, fitted, frame, measured, pin_card, snip

_TRACK = QRectF(FRAME.left() + 20, FRAME.bottom() - 42 - 40, FRAME.width() - 40, 28)
_FRAMES = 12
_LEFT_TO = _TRACK.left() + _TRACK.width() * 0.18
_RIGHT_TO = _TRACK.right() - _TRACK.width() * 0.22
_EXPORT_AT = 0.82


class EditorScene(SceneView):
    """Backdrop pressed in the image editor."""

    def build(self) -> None:
        backdrop = measured(lambda painter: editor(painter, 1.0))
        self.moves = [Move(0.0, START), self.press(0.4, backdrop)]

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        editor(painter, 1.0, span(t, 0.46, 0.7))


class PlayerScene(SceneView):
    """Both ends of the timeline dragged in, then Export."""

    def build(self) -> None:
        self.export = measured(_export_button)
        middle = _TRACK.center().y()
        self.moves = [
            Move(0.0, START), Move(0.18, QPointF(_TRACK.left() + 3, middle)),
            Move(0.4, QPointF(_LEFT_TO, middle), drag=True),
            Move(0.48, QPointF(_TRACK.right() - 3, middle)),
            Move(0.68, QPointF(_RIGHT_TO, middle), drag=True),
            self.press(_EXPORT_AT, self.export),
        ]

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        frame(painter)
        video = fitted(QRectF(FRAME.left() + 20, FRAME.top() + 34, FRAME.width() - 40, 120))
        snip(painter, video, 4)
        left = _TRACK.left() + (_LEFT_TO - _TRACK.left()) * span(t, 0.22, 0.4)
        right = _TRACK.right() - (_TRACK.right() - _RIGHT_TO) * span(t, 0.52, 0.68)
        _timeline(painter, left, right)
        _export_button(painter)
        exported = span(t, _EXPORT_AT + 0.02, 0.97)
        if exported > 0:
            words = tr("Exporting… {percent}%", percent=round(100 * exported))
            label(painter, words, QPointF(FRAME.center().x(), _TRACK.top() - 18), min(1.0, exported * 4))


def _export_button(painter: QPainter) -> QRectF:
    return button(painter, tr("Export {format}", format="MP4"), FRAME.right() - 10, accent=True)


def _timeline(painter: QPainter, left: float, right: float) -> None:
    width = _TRACK.width() / _FRAMES
    painter.setPen(Qt.PenStyle.NoPen)
    for index in range(_FRAMES):
        shade = QColor("#5b6b86" if index % 2 else "#4d5b74")
        cell = QRectF(_TRACK.left() + index * width, _TRACK.top(), width - 1, _TRACK.height())
        painter.setBrush(shade)
        painter.drawRect(cell)
    painter.setBrush(QColor(0, 0, 0, 150))
    painter.drawRect(QRectF(_TRACK.left(), _TRACK.top(), left - _TRACK.left(), _TRACK.height()))
    painter.drawRect(QRectF(right, _TRACK.top(), _TRACK.right() - right, _TRACK.height()))
    accent = QColor(tokens.Color.ACCENT)
    painter.setPen(QPen(accent, 2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(QRectF(left, _TRACK.top() - 1, right - left, _TRACK.height() + 2), 4, 4)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(accent)
    for x in (left, right - 7):
        painter.drawRoundedRect(QRectF(x, _TRACK.top() - 2, 7, _TRACK.height() + 4), 3, 3)


_PIN_FROM = IMAGE.adjusted(-8, -8, 8, 34)
_PIN_TO = QPointF(22, 104)
_OTHER = QRectF(140, 34, 486, 236)


class PinScene(SceneView):
    """Another program comes to the front; the pin stays above it, and is
    dragged out of the way."""

    def build(self) -> None:
        grab = QPointF(_PIN_FROM.center().x(), _PIN_FROM.top() + 20)
        self.moves = [
            Move(0.0, START), Move(0.45, grab),
            Move(0.75, grab + (_PIN_TO - _PIN_FROM.topLeft()), drag=True),
        ]

    def paint_screen(self, painter: QPainter, t: float) -> None:
        paint_desktop(painter)
        _other_program(painter, span(t, 0.08, 0.32))
        moved = span(t, 0.5, 0.75)
        place = _PIN_FROM.translated((_PIN_TO - _PIN_FROM.topLeft()) * moved)
        pin_card(painter, place, _PIN_FROM.topLeft())


def _other_program(painter: QPainter, k: float) -> None:
    if k <= 0:
        return
    rect = _OTHER.translated((1 - k) * (SCENE.width() - _OTHER.left()), 0)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#1d2230"))
    painter.drawRoundedRect(rect, 8, 8)
    colours = ("#7aa2f7", "#9ece6a", "#bb9af7", "#e0af68", "#7dcfff")
    for index in range(9):
        painter.setBrush(QColor(colours[index % len(colours)]))
        width = 90 + (index * 53) % 200
        painter.drawRoundedRect(QRectF(rect.left() + 24 + (index % 3) * 14, rect.top() + 30 + index * 20, width, 7), 3, 3)
