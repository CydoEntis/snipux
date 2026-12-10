"""A small labelled button, with its key on it."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QMouseEvent, QPainter
from PySide6.QtWidgets import QWidget

from ..design import tokens
from ..winchrome import mono_font, ui_font

_M = tokens.PlayerMetric
_C = tokens.PlayerColor

_LEFT_MIDDLE = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


class RowButton(QWidget):
    """A 26px control.

    `edge` puts a 2px accent bar on the side the button affects -- left for
    `Start here`, right for `End here` -- so the pair reads as a range
    without either label having to say "of the clip".
    """

    clicked = Signal()

    def __init__(
        self,
        text: str,
        shortcut: str = "",
        *,
        edge: str = "",
        flat: bool = False,
        fits: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._text = text
        self._shortcut = shortcut
        self._edge = edge
        self._flat = flat
        self._hover = False
        self._muted = False
        self._fits = fits
        self._shortcut_shown = True
        self._shortcut_tip = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(_M.ROW_BTN_H)
        self.setFixedWidth(self.full_width())

    def full_width(self) -> int:
        """Wide enough for its text and its key."""
        return self._natural_width(with_shortcut=True)

    def show_shortcut(self, shown: bool) -> None:
        """Without its key where a row has no room for it -- German and
        French labels run a third longer than English. The key moves to the
        tooltip, unless that already says something."""
        if shown == self._shortcut_shown or not self._shortcut:
            return
        self._shortcut_shown = shown
        if not shown and not self.toolTip():
            self.setToolTip(self._shortcut)
            self._shortcut_tip = True
        elif shown and self._shortcut_tip:
            self.setToolTip("")
            self._shortcut_tip = False
        self.setFixedWidth(self._natural_width(with_shortcut=shown))
        self.update()

    def _natural_width(self, *, with_shortcut: bool) -> int:
        metrics = QFontMetrics(ui_font(11.5, 500))
        # Room for what else it is going to say, so that saying it moves
        # nothing.
        width = 20 + max(metrics.horizontalAdvance(each) for each in (self._text, self._fits))
        if self._edge:
            width += 8
        if self._shortcut and with_shortcut:
            width += 6 + QFontMetrics(mono_font(10)).horizontalAdvance(self._shortcut)
        return width

    def set_text(self, text: str) -> None:
        self._text = text
        self.update()

    def set_muted_look(self, muted: bool) -> None:
        """Reset greys out when there is nothing to reset."""
        self._muted = muted
        self.update()

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        event.accept()

    # -- paint ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_body(painter)
        x = 10.0
        if self._edge == "left":
            self._paint_edge(painter, x)
            x += 8
        x += self._paint_text(painter, x)
        if self._edge == "right":
            self._paint_edge(painter, x + 6)
            x += 8
        if self._shortcut and self._shortcut_shown:
            self._paint_shortcut(painter, x + 6)
        painter.end()

    def _paint_body(self, painter: QPainter) -> None:
        body = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        background, border = self._body_colours()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(body, 7, 7)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(border)
        painter.drawRoundedRect(body, 7, 7)

    def _body_colours(self) -> tuple[QColor, QColor]:
        if self._flat:
            background = QColor(
                tokens.Win.ROW_HOVER if self._hover else Qt.GlobalColor.transparent
            )
            return background, QColor(tokens.Win.FIELD_BORDER)
        background = QColor(
            tokens.Win.CONTROL_BG_HOVER if self._hover else tokens.Win.CONTROL_BG
        )
        return background, QColor(tokens.Win.CONTROL_BORDER)

    def _paint_edge(self, painter: QPainter, x: float) -> None:
        painter.fillRect(QRectF(x, (self.height() - 11) / 2, 2, 11), QColor(_C.TRIM))

    def _paint_text(self, painter: QPainter, x: float) -> int:
        painter.setFont(ui_font(11.5, 500))
        painter.setPen(self._text_colour())
        width = QFontMetrics(painter.font()).horizontalAdvance(self._text)
        painter.drawText(QRectF(x, 0, width, self.height()), _LEFT_MIDDLE, self._text)
        return width

    def _text_colour(self) -> QColor:
        if self._muted:
            return QColor(tokens.Win.TEXT_DISABLED)
        return QColor(tokens.Win.TEXT_SECONDARY if self._flat else tokens.Win.TEXT_BODY)

    def _paint_shortcut(self, painter: QPainter, x: float) -> None:
        painter.setFont(mono_font(10))
        painter.setPen(QColor(tokens.Win.TEXT_FAINT))
        painter.drawText(
            QRectF(x, 0, self.width() - x, self.height()), _LEFT_MIDDLE, self._shortcut
        )
