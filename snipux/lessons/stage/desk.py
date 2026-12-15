"""The make-believe screen a lesson acts on: a wallpaper and one window of
some other program, a page with a heading, lines of text, a picture and a
form with a password in it.

No words on it, only the shapes of words, so it reads the same in every
language. Everything is in scene units: the stage is `SCENE` big, and
scaled to fit whatever room it has.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath

from snipux.design import tokens

SCENE = QSizeF(640, 300)

WINDOW = QRectF(60, 20, 520, 250)
_TITLE_H = 24
HEADING = QRectF(84, 60, 150, 12)
LINES = (QRectF(84, 84, 200, 7), QRectF(84, 97, 176, 7), QRectF(84, 110, 190, 7))
FIELDS = (QRectF(84, 140, 200, 22), QRectF(84, 190, 200, 22))
SECRETS = (QRectF(93, 147, 112, 8), QRectF(93, 197, 140, 8))
IMAGE = QRectF(318, 56, 238, 124)
CAPTION = (QRectF(318, 192, 180, 7), QRectF(318, 205, 150, 7))
BUTTON = QRectF(318, 226, 96, 26)
# The box the snipping lessons drag out: most of the window.
SELECTION = QRectF(74, 46, 494, 178)

_INK = QColor("#2b2f36")
_SOFT = QColor("#c9ced6")
_PAPER = QColor("#fbfbfc")


def paint_desktop(painter: QPainter, *, page_offset: float = 0.0) -> None:
    """The wallpaper and the window. `page_offset` scrolls the page up by
    that many scene units, for the scrolling lesson."""
    _paint_wallpaper(painter)
    _paint_window(painter, page_offset)


def _paint_wallpaper(painter: QPainter) -> None:
    sky = QLinearGradient(QPointF(0, 0), QPointF(SCENE.width(), SCENE.height()))
    sky.setColorAt(0.0, QColor("#2a3a55"))
    sky.setColorAt(0.55, QColor("#3b3357"))
    sky.setColorAt(1.0, QColor("#1f2a3a"))
    painter.fillRect(QRectF(QPointF(0, 0), SCENE), sky)


def _paint_window(painter: QPainter, page_offset: float) -> None:
    painter.save()
    outline = QPainterPath()
    outline.addRoundedRect(WINDOW, 8, 8)
    painter.fillPath(outline, _PAPER)
    painter.setClipPath(outline)
    painter.fillRect(QRectF(WINDOW.topLeft(), QSizeF(WINDOW.width(), _TITLE_H)), QColor("#e8eaee"))
    for index in range(3):
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_SOFT)
        painter.drawEllipse(QPointF(WINDOW.right() - 16 - index * 16, WINDOW.top() + 12), 4, 4)
    body = WINDOW.adjusted(0, _TITLE_H, 0, 0)
    painter.setClipRect(body, Qt.ClipOperation.IntersectClip)
    painter.translate(0, -page_offset)
    paint_page(painter)
    if page_offset:
        _paint_more_page(painter)
    painter.restore()


def paint_page(painter: QPainter) -> None:
    """The window's page, in scene units."""
    painter.setPen(Qt.PenStyle.NoPen)
    _bar(painter, HEADING, _INK)
    for line in (*LINES, *CAPTION):
        _bar(painter, line, _SOFT)
    for field, secret in zip(FIELDS, SECRETS):
        _bar(painter, QRectF(field.left(), field.top() - 13, 64, 7), QColor("#9aa1ad"))
        painter.setPen(QColor("#d5d9e0"))
        painter.setBrush(QColor("#ffffff"))
        painter.drawRoundedRect(field, 4, 4)
        painter.setPen(Qt.PenStyle.NoPen)
        _bar(painter, secret, _INK)
    _paint_image(painter)
    _bar(painter, BUTTON, QColor(tokens.Color.ACCENT), radius=6)


def paint_long_page(painter: QPainter) -> None:
    """The whole page, top to bottom, as a scrolling screenshot joins it."""
    painter.fillRect(QRectF(WINDOW.left(), WINDOW.top(), WINDOW.width(), 560), _PAPER)
    painter.setPen(Qt.PenStyle.NoPen)
    paint_page(painter)
    _paint_more_page(painter)


def _paint_more_page(painter: QPainter) -> None:
    """What is further down the page, scrolled into view."""
    for index in range(14):
        top = WINDOW.bottom() + 10 + index * 18
        width = 380 - (index * 37) % 120
        _bar(painter, QRectF(84, top, width, 7), _SOFT)
        if index % 5 == 2:
            _bar(painter, QRectF(84, top + 9, 140, 7), _INK)


def _paint_image(painter: QPainter) -> None:
    sky = QLinearGradient(IMAGE.topLeft(), IMAGE.bottomLeft())
    sky.setColorAt(0.0, QColor("#8ec5ff"))
    sky.setColorAt(1.0, QColor("#d9ecff"))
    painter.setBrush(sky)
    painter.drawRoundedRect(IMAGE, 6, 6)
    painter.setBrush(QColor("#ffd56b"))
    painter.drawEllipse(QPointF(IMAGE.right() - 46, IMAGE.top() + 34), 14, 14)
    hills = QPainterPath(QPointF(IMAGE.left(), IMAGE.bottom()))
    hills.lineTo(IMAGE.left() + 70, IMAGE.top() + 58)
    hills.lineTo(IMAGE.left() + 120, IMAGE.top() + 92)
    hills.lineTo(IMAGE.left() + 170, IMAGE.top() + 50)
    hills.lineTo(IMAGE.right(), IMAGE.bottom())
    hills.closeSubpath()
    painter.setBrush(QColor("#4f8a6b"))
    painter.drawPath(hills)


def _bar(painter: QPainter, rect: QRectF, colour: QColor, *, radius: float = 3) -> None:
    painter.setBrush(colour)
    painter.drawRoundedRect(rect, radius, radius)
