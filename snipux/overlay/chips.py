"""The two chips above the selection: its size and mark count, and the
"Frozen" chip saying that what is behind is a still frame.

Measured and painted from the same fresh fonts each time, so the size a chip
was placed at and the text painted into it can never drift apart, and the
size follows a drag.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter

from snipux.i18n import ntr, tr
from snipux.overlay import selectionframe
from snipux.overlay.part import OverlayPart
from snipux.rail import icons, style

CHIP_RADIUS = 6
CHIP_PAD_V = 4
CHIP_PAD_H = 8
# Between an icon and its label.
FROZEN_INNER_GAP = 6
FROZEN_ICON_SIZE = 12
FROZEN_LABEL = tr("Frozen")

LIGHT_BG, LIGHT_FG = QColor("#f2f4f6"), QColor("#111316")
DARK_BG, DARK_FG = QColor(17, 19, 22, 217), QColor("#e8eaed")


def _size_font() -> QFont:
    return style.font(11, mono=True)


def frozen_font() -> QFont:
    return style.font(12)


def icon_chip_size(text: str) -> QSizeF:
    """An icon-and-label chip in `frozen_font`, fitted to `text`."""
    fm = QFontMetricsF(frozen_font())
    content_width = FROZEN_ICON_SIZE + FROZEN_INNER_GAP + fm.horizontalAdvance(text)
    content_height = max(FROZEN_ICON_SIZE, fm.height())
    return QSizeF(content_width + 2 * CHIP_PAD_H, content_height + 2 * CHIP_PAD_V)


class Chips(OverlayPart):
    def paint(self, painter: QPainter) -> None:
        self._paint_dimension_chip(painter)
        if self.window.chooser.kind != "record":
            self._paint_frozen_chip(painter)

    def rects(self) -> tuple[QRectF, QRectF]:
        """The size chip's rect and the Frozen chip's, window-local, held
        inside the usable area of the selection's monitor."""
        return selectionframe.chip_rects(
            QRectF(self.window.selection.rect),
            self.window.placement.bounds(),
            self._dimension_chip_size(),
            icon_chip_size(FROZEN_LABEL),
            inside=self._rail_is_above(),
        )

    def _rail_is_above(self) -> bool:
        """A rail with no room below sits where the chips would."""
        rail = self.window.recording.rail or self.window.bar
        return not rail.isHidden() and rail.side == "above"

    def dimension_rect(self) -> QRectF:
        return self.rects()[0]

    def frozen_rect(self) -> QRectF:
        return self.rects()[1]

    def dimension_texts(self) -> tuple[str, str]:
        """`("1040 × 560", "2 marks")`, the size in logical pixels -- never
        the frame image's larger ones.

        No count with no marks, and a recording never has any.
        """
        window = self.window
        selection = window.selection.rect
        size = f"{round(selection.width())} × {round(selection.height())}"
        if window.chooser.kind == "record":
            return size, ""
        count = len(window.ink.in_selection())
        return size, ntr("{n} mark", "{n} marks", count) if count else ""

    def _dimension_label(self) -> str:
        return " · ".join(filter(None, self.dimension_texts()))

    def _dimension_chip_size(self) -> QSizeF:
        fm = QFontMetricsF(_size_font())
        return QSizeF(
            fm.horizontalAdvance(self._dimension_label()) + 2 * CHIP_PAD_H,
            fm.height() + 2 * CHIP_PAD_V,
        )

    def _paint_dimension_chip(self, painter: QPainter) -> None:
        rect = self.dimension_rect()
        _paint_ground(painter, rect, LIGHT_BG)
        painter.setFont(_size_font())
        painter.setPen(LIGHT_FG)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._dimension_label())

    def _paint_frozen_chip(self, painter: QPainter) -> None:
        paint_icon_chip(painter, self.frozen_rect(), "pin", FROZEN_LABEL)


def paint_icon_chip(painter: QPainter, rect: QRectF, glyph: str, label: str) -> None:
    """A dark chip: `glyph`, then `label`, in a rect of `icon_chip_size`."""
    _paint_ground(painter, rect, DARK_BG)
    icon = QRectF(
        rect.left() + CHIP_PAD_H, rect.center().y() - FROZEN_ICON_SIZE / 2,
        FROZEN_ICON_SIZE, FROZEN_ICON_SIZE,
    )
    icons.paint(painter, glyph, DARK_FG, icon, weight=2.0)
    text = rect.adjusted(CHIP_PAD_H + FROZEN_ICON_SIZE + FROZEN_INNER_GAP, 0, 0, 0)
    painter.setFont(frozen_font())
    painter.setPen(DARK_FG)
    painter.drawText(text, Qt.AlignmentFlag.AlignVCenter, label)


def _paint_ground(painter: QPainter, rect: QRectF, colour: QColor) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(colour)
    painter.drawRoundedRect(rect, CHIP_RADIUS, CHIP_RADIUS)
