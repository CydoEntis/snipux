"""Controls only the Watermark page has."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QLabel, QPushButton, QWidget

from .. import design
from ..design import tokens
from ..i18n import tr
from ..winchrome import ui_font


def style_label(text: str) -> QLabel:
    """What one row of the text mark's style is about."""
    label = QLabel(text)
    label.setFont(ui_font(12.5, 500))
    label.setStyleSheet(f"color: {tokens.Win.TEXT_BODY};")
    label.setFixedWidth(tokens.WatermarkMetric.STYLE_LABEL_W)
    return label


class PreviewLabel(QLabel):
    """A label whose picture is painted to fit it, and so again on resize."""

    resized = Signal()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.resized.emit()


class ColorSwatch(QPushButton):
    """One colour on the watermark page's row: a rounded square, ringed
    while it is the picked one. Painted rather than styled, as the overlay's
    ink swatches are, because a stylesheet cannot draw the ring outside the
    colour with a gap between."""

    def __init__(self, name: str, color: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.color = color
        self.setCheckable(True)
        self.setToolTip(name)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        size = tokens.WatermarkMetric.SWATCH
        self.setFixedSize(size, size)

    def set_color(self, color: str) -> None:
        self.color = color
        self.setToolTip(color)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        mark = tokens.WatermarkMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        inset = mark.SWATCH_RING + 2 if self.isChecked() else 1
        inner = outer.adjusted(inset, inset, -inset, -inset)
        if self.isChecked():
            painter.setPen(QPen(QColor(tokens.BarColor.SWATCH_RING), mark.SWATCH_RING))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            half = mark.SWATCH_RING / 2
            painter.drawRoundedRect(
                outer.adjusted(half, half, -half, -half), mark.SWATCH_RADIUS, mark.SWATCH_RADIUS
            )
        border = design.bar_color("SWATCH_BORDER")
        painter.setPen(QPen(border, 1))
        painter.setBrush(QColor(self.color))
        radius = max(2.0, mark.SWATCH_RADIUS - inset + 1)
        painter.drawRoundedRect(inner, radius, radius)
        painter.end()


def _combo_style() -> str:
    win, metric = tokens.Win, tokens.WinMetric
    return (
        f"QComboBox {{ background: {win.FIELD_BG}; border: 1px solid {win.FIELD_BORDER};"
        f" border-radius: {metric.CONTROL_RADIUS}px; color: {win.TEXT_PRIMARY};"
        " padding: 0 11px; }"
        "QComboBox::drop-down { border: none; background: transparent;"
        f" width: {tokens.WatermarkMetric.FONT_COMBO_ARROW_W}px; }}"
        "QComboBox::down-arrow { image: none; }"
        f"QComboBox QAbstractItemView {{ background: {win.FIELD_BG};"
        f" color: {win.TEXT_PRIMARY}; selection-background-color: {win.ROW_HOVER}; }}"
    )


class FontCombo(QComboBox):
    """Every installed family, after the app's own.

    Styled like the Settings fields. Once a stylesheet touches a combo box Qt
    stops drawing its arrow, so this paints the app's own chevron where the
    drop-down sits.
    """

    def __init__(self, current: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFont(ui_font(12.5, 400))
        self.setFixedHeight(tokens.WinMetric.CONTROL_H)
        self.setFixedWidth(tokens.WatermarkMetric.FONT_COMBO_W)
        self.setMaxVisibleItems(16)
        self.setStyleSheet(_combo_style())
        self.setAccessibleName(tr("Watermark font"))
        self.addItem(tokens.WATERMARK_FONT_DEFAULT_LABEL, "")
        families = sorted(
            {f for f in QFontDatabase.families() if not QFontDatabase.isPrivateFamily(f)},
            key=str.casefold,
        )
        # A family saved on a machine that no longer has it still shows, so
        # opening Settings never quietly swaps it for something else.
        if current and current not in families:
            families.insert(0, current)
        for family in families:
            self.addItem(family, family)
        self.setCurrentIndex(max(0, self.findData(current)))

    def family(self) -> str:
        return self.currentData() or ""

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        size = tokens.WatermarkMetric.FONT_COMBO_CHEVRON
        width = tokens.WatermarkMetric.FONT_COMBO_ARROW_W
        pixmap = design.icon("chevron", tokens.Win.TEXT_MUTED).pixmap(size, size)
        painter = QPainter(self)
        painter.drawPixmap(
            self.width() - width + (width - size) // 2 - 4,
            (self.height() - size) // 2,
            pixmap,
        )
        painter.end()
