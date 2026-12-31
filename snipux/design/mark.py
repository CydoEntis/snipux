"""Snipux's mark -- four corner brackets and the select tool's cursor -- drawn
at any size, in any accent."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtSvg import QSvgRenderer

from . import PACKAGE_DIR

_CURSOR_SVG_PATH = PACKAGE_DIR / "design" / "icons" / "select.svg"
_CURSOR_FILL = QColor(23, 22, 37)
_CURSOR_OUTLINE = QColor(247, 248, 252)


def _recoloured_cursor_svg(colour: QColor) -> QSvgRenderer:
    """The app's own "select" tool glyph (design/icons/select.svg), rendered
    in `colour` -- reused rather than redrawn, so the logo's cursor and the
    overlay's selection-tool icon are the exact same shape. Both `fill` and
    `stroke` in that SVG are `currentColor` (the path sets fill explicitly,
    the stroke inherits it from the `<svg>` element), so one text
    substitution recolours the whole glyph, the same trick
    `design.icon()` uses at runtime.
    """
    text = _CURSOR_SVG_PATH.read_text(encoding="utf-8").replace("currentColor", colour.name())
    return QSvgRenderer(QByteArray(text.encode("utf-8")))


def _draw_marquee(painter: QPainter, size: int, accent: QColor) -> None:
    """The green marquee, distilled to its four corner brackets.

    A full dashed rounded rect (the master's actual marquee) was tried
    first and rendered as a green ring, not a square -- at this pen width
    the straight runs between corners are shorter than a single dash, so
    every side dissolves into the same rounded corners and the shape reads
    as a circle instead of a selection. Corner brackets are what a dashed
    marquee's own corners already look like once the straight dashes
    between them are too small to survive -- four short strokes, unjoined,
    is the marquee distilled to the minimum that still reads as
    "selection" at this size, not a different motif.
    """
    inset = size * 0.12
    arm = size * 0.26
    near, far = inset, size - inset

    pen = QPen(accent)
    pen.setWidthF(max(1.6, size * 0.15))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    for corner_x, corner_y, dx, dy in (
        (near, near, 1, 1),  # top-left
        (far, near, -1, 1),  # top-right
        (near, far, 1, -1),  # bottom-left
        (far, far, -1, -1),  # bottom-right
    ):
        path = QPainterPath(QPointF(corner_x + dx * arm, corner_y))
        path.lineTo(corner_x, corner_y)
        path.lineTo(corner_x, corner_y + dy * arm)
        painter.drawPath(path)


def _draw_cursor(painter: QPainter, size: int) -> None:
    """The cursor, anchored over the marquee's bottom-right corner --
    matching the master's own composition -- and sized to be the dominant
    shape in the icon: the whole point of dropping the container and
    chrome at this size is to spend the pixels they used to take on this
    instead.

    Drawn as two passes of the same glyph at two sizes sharing one centre
    point -- a larger, light silhouette first and a smaller, dark one on
    top -- rather than an actual stroke outline, which is what gives the
    master's cursor its light-outline-on-dark look without needing a
    second, hand-built outline path to keep in sync with the glyph.
    """
    centre = QPointF(size * 0.62, size * 0.62)

    fill_size = size * 0.6
    outline_size = fill_size * 1.3

    outline_rect = QRectF(0, 0, outline_size, outline_size)
    outline_rect.moveCenter(centre)
    _recoloured_cursor_svg(_CURSOR_OUTLINE).render(painter, outline_rect)

    fill_rect = QRectF(0, 0, fill_size, fill_size)
    fill_rect.moveCenter(centre)
    _recoloured_cursor_svg(_CURSOR_FILL).render(painter, fill_rect)


def render_mark(size: int, accent: QColor) -> QImage:
    """The snipux mark, rendered directly at `size` -- not
    scaled down from a larger render, so every edge is antialiased against
    the actual output resolution rather than being blurred a second time.
    """
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    _draw_marquee(painter, size, accent)
    _draw_cursor(painter, size)
    painter.end()

    return image
