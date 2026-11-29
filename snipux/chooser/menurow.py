"""The mode menu's rows, and the rule between them."""

from __future__ import annotations

import math

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PyQt6.QtWidgets import QWidget

from snipux import design
from snipux.design import tokens

from .modes import RowSpec
from .painting import TEXT_LEFT, chooser_font, draw_icon, text_advance
from .surface import _Surface


class _MenuRow(_Surface):
    """Glyph, label, shortcut, tick -- and a subtitle under the label when
    the row has one. A disabled row is inert, not only greyed: it swallows
    its press (so the overlay does not start a drag) and never clicks.
    """

    clicked = pyqtSignal(str)

    def __init__(self, spec: RowSpec, selected: bool = False, parent=None):
        super().__init__(parent, clickable=not spec.disabled)
        metric, font = tokens.BarMetric, tokens.BarFont
        self.spec = spec
        self._selected = bool(selected)
        self.setToolTip(spec.tooltip)
        pad_v, _pad_h = metric.MENU_ROW_PAD
        inner = metric.MENU_ROW_ICON
        if spec.subtitle:
            inner = max(
                inner,
                math.ceil(font.MENU_LABEL[0] + metric.MENU_NOTE_GAP + font.MENU_NOTE[0]),
            )
        self.setFixedHeight(2 * pad_v + inner)

    @property
    def value(self) -> str:
        return self.spec.value

    @property
    def selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        self._selected = bool(selected)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if not self.spec.disabled and self._released_inside(event):
            self.clicked.emit(self.spec.value)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_ground(painter)
        left = self._paint_glyph(painter)
        right = self._paint_shortcut(painter, self._paint_tick(painter))
        self._paint_text(painter, left, max(0.0, right - left))
        painter.end()

    def _foreground(self) -> QColor:
        if self.spec.disabled:
            return design.bar_color("TOOL_DISABLED_FG")
        return design.bar_color("ROW_SELECTED_FG" if self._selected else "ROW_IDLE_FG")

    def _paint_ground(self, painter: QPainter) -> None:
        if self.spec.disabled or not (self._hovered or self._selected):
            return
        radius = tokens.BarMetric.MENU_ROW_RADIUS
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(design.bar_color("ROW_HOVER_BG" if self._hovered else "ROW_SELECTED_BG"))
        painter.drawRoundedRect(QRectF(self.rect()), radius, radius)

    def _paint_glyph(self, painter: QPainter) -> float:
        """Paint the glyph, and say where the text after it starts."""
        metric = tokens.BarMetric
        _pad_v, pad_h = metric.MENU_ROW_PAD
        draw_icon(
            painter, self.spec.glyph, self._foreground(),
            pad_h, (self.height() - metric.MENU_ROW_ICON) / 2, metric.MENU_ROW_ICON,
        )
        return pad_h + metric.MENU_ROW_ICON + metric.MENU_ROW_GAP

    def _paint_tick(self, painter: QPainter) -> float:
        """Paint the tick, and say where what is left of it ends.

        Its slot is kept whether or not this row is the selected one, so the
        shortcuts line up down the menu.
        """
        metric = tokens.BarMetric
        _pad_v, pad_h = metric.MENU_ROW_PAD
        right = self.width() - pad_h - metric.MENU_TICK
        if self._selected and not self.spec.disabled:
            draw_icon(
                painter, "check", design.bar_color("ACCENT"),
                right, (self.height() - metric.MENU_TICK) / 2, metric.MENU_TICK,
            )
        return right - metric.MENU_ROW_GAP

    def _paint_shortcut(self, painter: QPainter, right: float) -> float:
        """Paint the key up to `right`, and say where what is left of it ends."""
        spec, font = self.spec, tokens.BarFont.MENU_SHORTCUT
        if not spec.shortcut:
            return right
        width = text_advance(spec.shortcut, font, mono=True)
        painter.setFont(chooser_font(font, mono=True))
        # Dimmed with the rest of a disabled row: at full strength it
        # reads as if the key still did something.
        painter.setPen(design.bar_color("TOOL_DISABLED_FG" if spec.disabled else "SHORTCUT_FG"))
        painter.drawText(
            QRectF(right - width, 0, width, self.height()),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            | int(Qt.TextFlag.TextDontClip),
            spec.shortcut,
        )
        return right - (width + tokens.BarMetric.MENU_ROW_GAP)

    def _paint_text(self, painter: QPainter, left: float, column: float) -> None:
        spec, font = self.spec, tokens.BarFont
        painter.setPen(self._foreground())
        if not spec.subtitle:
            rect = QRectF(left, 0, column, self.height())
            self._paint_elided(painter, rect, spec.label, chooser_font(font.MENU_LABEL))
            return

        gap = tokens.BarMetric.MENU_NOTE_GAP
        label_h, subtitle_h = font.MENU_LABEL[0], font.MENU_NOTE[0]
        top = (self.height() - (label_h + gap + subtitle_h)) / 2
        self._paint_elided(
            painter, QRectF(left, top, column, label_h), spec.label, chooser_font(font.MENU_LABEL)
        )
        painter.setPen(design.bar_color("ROW_NOTE_FG"))
        self._paint_elided(
            painter,
            QRectF(left, top + label_h + gap, column, subtitle_h),
            spec.subtitle,
            chooser_font(font.MENU_NOTE, mono=spec.subtitle_mono),
        )

    @staticmethod
    def _paint_elided(painter: QPainter, rect: QRectF, text: str, font: QFont) -> None:
        # Elided rather than trusted: the menu is a fixed width, and a
        # fallback face can be wider than the one the width was tuned to.
        painter.setFont(font)
        painter.drawText(
            rect,
            TEXT_LEFT,
            QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, rect.width()),
        )


class _MenuRule(QWidget):
    """The rule between the capture modes and Last region."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(1 + 2 * tokens.BarMetric.MENU_RULE_MARGIN)

    def paintEvent(self, event) -> None:
        margin = tokens.BarMetric.MENU_RULE_MARGIN
        painter = QPainter(self)
        painter.fillRect(
            QRectF(margin, margin, self.width() - 2 * margin, 1), design.bar_color("MENU_RULE")
        )
        painter.end()
