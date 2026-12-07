"""What every menu off the bar shares: where it opens, and what it is drawn on."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QPainter

from snipux import design, glass
from snipux.toolbar import BarChrome


def menu_geometry(size: QSize, anchor: QRect, bar: QRect, bounds: QRectF) -> QRect:
    """Where a menu of `size` opens for the control at `anchor` on `bar`:
    centred over it and `MENU_OFFSET` above the bar, or below the bar when
    there is no room above inside `bounds`. All in the parent's coordinates.

    Shared by the family menus and the style popover, so every menu off the
    bar opens the same way.
    """
    metric = design.tokens.BarMetric
    width, height = size.width(), size.height()
    left = anchor.center().x() - width / 2
    left = max(bounds.left(), min(left, bounds.right() - width))
    bar_rect = QRectF(bar)
    top = bar_rect.top() - metric.MENU_OFFSET - height
    if top < bounds.top():
        top = min(bar_rect.bottom() + metric.MENU_OFFSET, bounds.bottom() - height)
    return QRect(round(left), round(top), width, height)


def paint_menu(surface: BarChrome) -> None:
    """`surface`'s glass, fill and border."""
    painter = QPainter(surface)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    metric = design.tokens.BarMetric
    path = glass.rounded(QRectF(surface.rect()).adjusted(0.5, 0.5, -0.5, -0.5), metric.MENU_RADIUS)
    surface.glass.paint(painter, path, design.bar_color("MENU_BG"))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(design.bar_color("MENU_BORDER"))
    painter.drawPath(path)
    painter.end()
