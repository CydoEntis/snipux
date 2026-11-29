"""The tab the row collapses to."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QGraphicsOpacityEffect

from snipux import design
from snipux.design import tokens

from .docked import paint_docked
from .painting import TEXT_LEFT, chooser_font, draw_icon, text_advance
from .surface import _Surface


class _Tab(_Surface):
    """What the row collapses to once a selection exists.

    22px on the same edge, carrying the mode, `then <destination>` and --
    when Hide sensitive is on -- the eye with a strike: flags carry through
    the change of stage, and keeping them visible is the point of the tab.

    Its 70% is the one real opacity on this surface, and correct here where
    it would be wrong on the row: the whole tab is meant to recede until the
    pointer is on it.
    """

    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._glyph = "crop"
        self._mode = ""
        self._tail = ""
        self._hide = False
        self.setFixedHeight(tokens.BarMetric.TAB_H)
        self.setToolTip(tokens.TAB_TOOLTIP)
        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(tokens.BarMetric.TAB_OPACITY)
        self.setGraphicsEffect(self._effect)

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def tail(self) -> str:
        return self._tail

    @property
    def carries_hide_sensitive(self) -> bool:
        return self._hide

    def opacity(self) -> float:
        return self._effect.opacity()

    def set_content(self, glyph: str, mode: str, tail: str, hide: bool) -> None:
        metric, font = tokens.BarMetric, tokens.BarFont
        self._glyph, self._mode, self._tail, self._hide = glyph, mode, tail, bool(hide)
        width = (
            2 * metric.BORDER + 2 * metric.TAB_PAD_H
            + metric.TAB_ICON + metric.TAB_ICON_GAP + text_advance(mode, font.TAB_MODE)
            + 2 * metric.TAB_GAP + 1 + text_advance(tail, font.TAB_TAIL)
        )
        if self._hide:
            width += 2 * metric.TAB_GAP + 1 + metric.TAB_ICON
        self.setFixedWidth(width)
        self.update()

    def enterEvent(self, event) -> None:
        self._effect.setOpacity(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._effect.setOpacity(tokens.BarMetric.TAB_OPACITY)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._released_inside(event):
            self.clicked.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_docked(
            painter, self, tokens.BarMetric.TAB_RADIUS,
            design.bar_color("TAB_BG"), design.bar_color("BAR_BORDER"),
        )
        self._paint_content(painter)
        painter.end()

    def _paint_content(self, painter: QPainter) -> None:
        metric, font = tokens.BarMetric, tokens.BarFont
        icon_top = (self.height() - metric.TAB_ICON) / 2
        accent = design.bar_color("ACCENT_SOFT")
        x = metric.BORDER + metric.TAB_PAD_H
        draw_icon(painter, self._glyph, accent, x, icon_top, metric.TAB_ICON)
        x += metric.TAB_ICON + metric.TAB_ICON_GAP
        x = self._paint_text(painter, x, self._mode, font.TAB_MODE, accent)
        x = self._paint_separator(painter, x)
        note = design.bar_color("ROW_NOTE_FG")
        x = self._paint_text(painter, x, self._tail, font.TAB_TAIL, note)
        if self._hide:
            x = self._paint_separator(painter, x)
            draw_icon(
                painter, tokens.HIDE_SENSITIVE_GLYPH, accent, x, icon_top, metric.TAB_ICON
            )

    def _paint_text(self, painter: QPainter, x: float, text: str, font, colour: QColor) -> float:
        """Paint `text` from `x`, and say where it ends."""
        painter.setFont(chooser_font(font))
        painter.setPen(colour)
        painter.drawText(QRectF(x, 0, self.width() - x, self.height()), TEXT_LEFT, text)
        return x + text_advance(text, font)

    def _paint_separator(self, painter: QPainter, x: float) -> float:
        metric = tokens.BarMetric
        x += metric.TAB_GAP
        painter.fillRect(
            QRectF(x, (self.height() - metric.TAB_SEP_H) / 2, 1, metric.TAB_SEP_H),
            design.bar_color("TAB_SEP"),
        )
        return x + 1 + metric.TAB_GAP
