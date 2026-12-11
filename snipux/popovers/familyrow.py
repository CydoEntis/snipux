"""One sibling in a family menu."""

from __future__ import annotations

import math

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QPushButton

from snipux import design

_LEFT_CENTRED = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


class _FamilyRow(QPushButton):
    """One sibling in a family menu: glyph, label, then its key or its note,
    and a tick for the sibling the slot is showing.

    Painted rather than laid out from child labels, and sized from the fonts
    it actually draws in -- so it cannot collapse to `QPushButton`'s
    placeholder height the way `_CaptureModeRow.sizeHint` documents.
    """

    def __init__(
        self,
        tool: str,
        glyph: str,
        label: str,
        shortcut: str,
        note: str,
        width: int,
        parent=None,
    ):
        super().__init__(parent)
        # Keys belong to the overlay -- see CloseButton.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tool = tool
        self._glyph = glyph
        self._label = label
        self._shortcut = shortcut
        self._note = note
        self._selected = False
        self._hovered = False
        self.setFlat(True)
        self.setStyleSheet("QPushButton { border: none; background: transparent; }")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(width, self._height())

    def sizeHint(self) -> QSize:
        # The size it is fixed at. `QPushButton`'s own hint measures a text
        # and an icon this row never sets.
        return QSize(self.minimumWidth(), self.minimumHeight())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    @staticmethod
    def _font(spec: tuple[float, int], mono: bool = False) -> QFont:
        families = design.font_families()
        font = QFont(families.mono if mono else families.ui)
        size, weight = spec
        font.setPixelSize(round(size))
        font.setWeight(QFont.Weight(weight))
        return font

    def _height(self) -> int:
        metric = design.tokens.BarMetric
        pad_v, _pad_h = metric.MENU_ROW_PAD
        content = QFontMetricsF(self._font(design.tokens.BarFont.MENU_LABEL)).height()
        if self._note:
            content += metric.MENU_NOTE_GAP + QFontMetricsF(
                self._font(design.tokens.BarFont.MENU_NOTE)
            ).height()
        return math.ceil(pad_v * 2 + max(metric.MENU_ROW_ICON, content))

    @property
    def is_selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_ground(painter)
        fg = design.bar_color("ROW_SELECTED_FG" if self._selected else "ROW_IDLE_FG")
        left = self._paint_glyph(painter, fg)
        right = self._paint_shortcut(painter, self._paint_tick(painter))
        self._paint_text(painter, left, right, fg)
        painter.end()

    def _paint_ground(self, painter: QPainter) -> None:
        # Hover wins over the selected fill, so the ticked row still reads as
        # something that can be pressed.
        if not (self._hovered or self._selected):
            return
        radius = design.tokens.BarMetric.MENU_ROW_RADIUS
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(design.bar_color("ROW_HOVER_BG" if self._hovered else "ROW_SELECTED_BG"))
        painter.drawRoundedRect(QRectF(self.rect()), radius, radius)

    def _paint_glyph(self, painter: QPainter, fg: QColor) -> float:
        """Paint the glyph, and say where the text after it starts."""
        metric = design.tokens.BarMetric
        _pad_v, pad_h = metric.MENU_ROW_PAD
        icon = metric.MENU_ROW_ICON
        design.icon(self._glyph, fg).paint(
            painter, round(float(pad_h)), round((self.height() - icon) / 2), icon, icon
        )
        return float(pad_h) + icon + metric.MENU_ROW_GAP

    def _paint_tick(self, painter: QPainter) -> float:
        """Paint the tick, and say where what is left of it ends."""
        metric = design.tokens.BarMetric
        _pad_v, pad_h = metric.MENU_ROW_PAD
        tick = metric.MENU_TICK
        right = self.width() - pad_h - tick
        if self._selected:
            design.icon("check", design.bar_color("ACCENT")).paint(
                painter, round(right), round((self.height() - tick) / 2), tick, tick
            )
        return right - metric.MENU_ROW_GAP

    def _paint_shortcut(self, painter: QPainter, right: float) -> float:
        """Paint the key up to `right`, and say where what is left of it ends."""
        if not self._shortcut:
            return right
        font = self._font(design.tokens.BarFont.MENU_SHORTCUT, mono=True)
        painter.setFont(font)
        painter.setPen(design.bar_color("SHORTCUT_FG"))
        width = QFontMetricsF(font).horizontalAdvance(self._shortcut)
        painter.drawText(
            QRectF(right - width, 0, width, self.height()),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            self._shortcut,
        )
        return right - (width + design.tokens.BarMetric.MENU_ROW_GAP)

    def _paint_text(self, painter: QPainter, left: float, right: float, fg: QColor) -> None:
        metric = design.tokens.BarMetric
        label_font = self._font(design.tokens.BarFont.MENU_LABEL)
        painter.setFont(label_font)
        painter.setPen(fg)
        if not self._note:
            painter.drawText(
                QRectF(left, 0, right - left, self.height()), _LEFT_CENTRED, self._label
            )
            return

        pad_v, _pad_h = metric.MENU_ROW_PAD
        label_h = QFontMetricsF(label_font).height()
        painter.drawText(QRectF(left, pad_v, right - left, label_h), _LEFT_CENTRED, self._label)
        note_font = self._font(design.tokens.BarFont.MENU_NOTE)
        painter.setFont(note_font)
        painter.setPen(design.bar_color("ROW_NOTE_FG"))
        top = pad_v + label_h + metric.MENU_NOTE_GAP
        painter.drawText(
            QRectF(left, top, right - left, QFontMetricsF(note_font).height()),
            _LEFT_CENTRED,
            self._note,
        )
