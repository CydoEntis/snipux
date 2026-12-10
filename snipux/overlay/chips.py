"""The two chips above the selection: its size and mark count, and the
"Frozen" pill saying that what is behind is a still frame.

Measured and painted from the same fresh fonts each time, so the size a chip
was placed at and the text painted into it can never drift apart, and the
size follows a drag.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainter

from snipux import design
from snipux.i18n import ntr, tr
from snipux.overlay import selectionframe
from snipux.overlay.part import OverlayPart

CHIP_RADIUS = 8
CHIP_PAD_V = 6
CHIP_PAD_H = 11
# Between the size, the dot and the mark count.
CHIP_INNER_GAP = 9
CHIP_DOT = "·"
# Between an icon and its label.
FROZEN_INNER_GAP = 7
FROZEN_ICON_SIZE = 13
FROZEN_LABEL = tr("Frozen")


def chip_font(spec: tuple[float, int], family: str) -> QFont:
    """`spec` is a `tokens.Font` entry: pixel size, weight."""
    size, weight = spec
    font = QFont(family)
    font.setPixelSize(round(size))
    font.setWeight(QFont.Weight(weight))
    return font


def _dimension_fonts() -> tuple[QFont, QFont]:
    mono = design.font_families().mono
    return (
        chip_font(design.tokens.Font.DIM_CHIP, mono),
        chip_font(design.tokens.Font.DIM_CHIP_MUTE, mono),
    )


def frozen_font() -> QFont:
    return chip_font(design.tokens.Font.FROZEN, design.font_families().ui)


def icon_chip_size(text: str) -> QSizeF:
    """An icon-and-label chip in `frozen_font`, fitted to `text`."""
    fm = QFontMetricsF(frozen_font())
    content_width = FROZEN_ICON_SIZE + FROZEN_INNER_GAP + fm.horizontalAdvance(text)
    content_height = max(FROZEN_ICON_SIZE, fm.height())
    return QSizeF(content_width + 2 * CHIP_PAD_H, content_height + 2 * CHIP_PAD_V)


class Chips(OverlayPart):
    def paint(self, painter: QPainter) -> None:
        self._paint_dimension_chip(painter)
        self._paint_frozen_pill(painter)

    def rects(self) -> tuple[QRectF, QRectF]:
        """The dimension chip's rect and the pill's, window-local, held
        inside the usable area of the selection's monitor."""
        return selectionframe.chip_rects(
            QRectF(self.window.selection.rect),
            self.window.placement.bounds(),
            self._dimension_chip_size(),
            icon_chip_size(FROZEN_LABEL),
        )

    def dimension_rect(self) -> QRectF:
        return self.rects()[0]

    def frozen_rect(self) -> QRectF:
        return self.rects()[1]

    def dimension_texts(self) -> tuple[str, str]:
        """`("1040 × 560", "2 marks")`, the size in logical pixels -- never
        the frame image's larger ones.

        A recording has no marks and never will, so there the size is alone.
        """
        window = self.window
        selection = window.selection.rect
        size = f"{round(selection.width())} × {round(selection.height())}"
        if window.chooser.kind == "record":
            return size, ""
        count = len(window.ink.in_selection())
        return size, ntr("{n} mark", "{n} marks", count)

    def _dimension_chip_size(self) -> QSizeF:
        size_text, mark_text = self.dimension_texts()
        size_fm, mute_fm = (QFontMetricsF(font) for font in _dimension_fonts())
        content_width = size_fm.horizontalAdvance(size_text)
        # The middot and the count are one unit: with no count there is
        # nothing to separate, and reserving their width would leave the
        # chip padded out around empty space.
        if mark_text:
            content_width += (
                CHIP_INNER_GAP
                + mute_fm.horizontalAdvance(CHIP_DOT)
                + CHIP_INNER_GAP
                + mute_fm.horizontalAdvance(mark_text)
            )
        content_height = max(size_fm.height(), mute_fm.height())
        return QSizeF(content_width + 2 * CHIP_PAD_H, content_height + 2 * CHIP_PAD_V)

    def _paint_dimension_chip(self, painter: QPainter) -> None:
        size_text, mark_text = self.dimension_texts()
        size_font, mute_font = _dimension_fonts()
        size_fm = QFontMetricsF(size_font)
        rect = self.dimension_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(design.color("CHIP_LIGHT_BG"))
        painter.drawRoundedRect(rect, CHIP_RADIUS, CHIP_RADIUS)

        # The fonts differ in weight alone, so one baseline keeps every
        # segment on the same line.
        baseline = rect.top() + CHIP_PAD_V + size_fm.ascent()
        x = rect.left() + CHIP_PAD_H
        painter.setFont(size_font)
        painter.setPen(design.color("CHIP_LIGHT_FG"))
        painter.drawText(QPointF(x, baseline), size_text)
        if mark_text:
            x += size_fm.horizontalAdvance(size_text) + CHIP_INNER_GAP
            _paint_mark_count(painter, QPointF(x, baseline), mark_text, mute_font)

    def _paint_frozen_pill(self, painter: QPainter) -> None:
        font = frozen_font()
        fm = QFontMetricsF(font)
        rect = self.frozen_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(design.color("CHIP_DARK_BG"))
        painter.drawRoundedRect(rect, CHIP_RADIUS, CHIP_RADIUS)

        icon_x = rect.left() + CHIP_PAD_H
        icon_y = rect.top() + (rect.height() - FROZEN_ICON_SIZE) / 2
        icon = design.icon("pin", design.color("CHIP_DARK_FG"))
        painter.drawPixmap(
            QPointF(icon_x, icon_y), icon.pixmap(FROZEN_ICON_SIZE, FROZEN_ICON_SIZE)
        )

        text_x = icon_x + FROZEN_ICON_SIZE + FROZEN_INNER_GAP
        baseline = rect.top() + (rect.height() - fm.height()) / 2 + fm.ascent()
        painter.setFont(font)
        painter.setPen(design.color("CHIP_DARK_FG"))
        painter.drawText(QPointF(text_x, baseline), FROZEN_LABEL)


def _paint_mark_count(painter: QPainter, at: QPointF, text: str, font: QFont) -> None:
    painter.setFont(font)
    painter.setPen(design.color("CHIP_DOT"))
    painter.drawText(at, CHIP_DOT)
    advance = QFontMetricsF(font).horizontalAdvance(CHIP_DOT) + CHIP_INNER_GAP
    painter.setPen(design.color("CHIP_LIGHT_MUTE"))
    painter.drawText(at + QPointF(advance, 0), text)
