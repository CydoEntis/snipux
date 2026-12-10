"""The line under a card's picture: its kind, its window, how old it is, and
whether it is pinned."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter

from .. import design
from ..design import tokens
from ..winchrome import mono_font, ui_font
from .describing import RECORDING, TEXT, age_of, kind_of
from .catalog import Catalog
from .entries import Entry, taken_at
from .metrics import TEXT_MUTED, TEXT_SOFT

_ICONS = {RECORDING: "camcorder", TEXT: "text"}
_ICON, _PIN, _GAP = 14, 12, 7


def paint_footer(painter: QPainter, rect: QRectF, entry: Entry, catalog: Catalog) -> None:
    left = rect.left() + 2
    icon = _ICONS.get(kind_of(entry), "camera")
    _paint_icon(painter, icon, TEXT_MUTED, left, rect, _ICON)
    left += _ICON + _GAP
    right = rect.right() - 2
    if catalog.is_pinned(entry):
        right -= _PIN
        _paint_icon(painter, "pin", tokens.Color.ACCENT, right, rect, _PIN)
        right -= _GAP
    middle = Qt.AlignmentFlag.AlignVCenter
    age = age_of(taken_at(entry))
    painter.setFont(mono_font(12.0))
    painter.setPen(QColor(TEXT_MUTED))
    wide = painter.fontMetrics().horizontalAdvance(age)
    painter.drawText(QRectF(right - wide, rect.top(), wide + 1, rect.height()), middle, age)
    right -= wide + _GAP
    painter.setFont(ui_font(12.0, 500))
    painter.setPen(QColor(TEXT_SOFT))
    title = painter.fontMetrics().elidedText(
        catalog.title_of(entry), Qt.TextElideMode.ElideRight, max(0, int(right - left))
    )
    painter.drawText(QRectF(left, rect.top(), right - left, rect.height()), middle, title)


def _paint_icon(
    painter: QPainter, name: str, colour: str, left: float, rect: QRectF, size: int
) -> None:
    at = QRectF(left, rect.center().y() - size / 2, size, size)
    design.icon(name, colour).paint(painter, at.toRect())
