"""The card's buttons, and the dismiss cross."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QPainter
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QWidget

from snipux.i18n import tr
from snipux.rail import icons, tooltip

from . import look

_ICON = 14
_PAD_LEFT, _PAD_RIGHT = 8, 10
_ICON_GAP = 6
_RADIUS = 7


class _Hovering(QAbstractButton):
    """Never takes the keyboard from the program the user is in."""

    def __init__(self, name: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAccessibleName(name)
        # What `rail.tooltip` reads.
        self.tip_text, self.tip_key = "", ""

    def enterEvent(self, event) -> None:
        tooltip.schedule(self)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        tooltip.hide(self)
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:
        tooltip.hide(self)
        super().hideEvent(event)


class ActionButton(_Hovering):
    """An icon and its label, or the icon alone with the label as a tip."""

    def __init__(self, icon: str, label: str, parent: QWidget | None = None):
        super().__init__(label, parent)
        self.icon_name = icon
        self.label = label
        self.show_label(True)

    @property
    def labelled(self) -> bool:
        return not self.tip_text

    def show_label(self, shown: bool) -> None:
        self.tip_text = "" if shown else self.label
        width = look.BUTTON_H
        if shown:
            words = QFontMetricsF(look.button_font()).horizontalAdvance(self.label)
            width = round(_PAD_LEFT + _ICON + _ICON_GAP + words + _PAD_RIGHT + 0.5)
        self.setFixedSize(width, look.BUTTON_H)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        over = self.underMouse()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(look.colour("button_hover" if over else "button"))
        painter.drawRoundedRect(QRectF(self.rect()), _RADIUS, _RADIUS)
        ink = look.colour("button_text_hover" if over else "button_text")
        left = _PAD_LEFT if self.labelled else (self.width() - _ICON) / 2
        icons.paint(
            painter, self.icon_name, ink,
            QRectF(left, (self.height() - _ICON) / 2, _ICON, _ICON), weight=2.0,
        )
        if self.labelled:
            painter.setFont(look.button_font())
            painter.setPen(ink)
            painter.drawText(
                self.rect().adjusted(_PAD_LEFT + _ICON + _ICON_GAP, 0, 0, 0),
                Qt.AlignmentFlag.AlignVCenter, self.label,
            )
        painter.end()


class ActionRow(QWidget):
    """The buttons side by side, never wrapping: where a language's words do
    not fit, labels give way to icons from the right."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(look.BODY_W, look.BUTTON_H)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(look.BUTTON_GAP)
        self._row.addStretch()
        self.buttons: list[ActionButton] = []

    def clear(self) -> None:
        for button in self.buttons:
            button.hide()
            button.setParent(None)
        self.buttons = []

    def fill(self, buttons: list[ActionButton], compact: list[ActionButton]) -> None:
        """Put `buttons` up, those in `compact` as icons from the start."""
        self.clear()
        self.buttons = buttons
        for button in buttons:
            button.show_label(button not in compact)
            self._row.insertWidget(self._row.count() - 1, button)
            button.show()
        gaps = look.BUTTON_GAP * max(0, len(buttons) - 1)
        for button in reversed(buttons):
            if sum(each.width() for each in buttons) + gaps <= self.width():
                break
            button.show_label(False)


class Dismiss(_Hovering):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(tr("Dismiss"), parent)
        self.setFixedSize(look.DISMISS, look.DISMISS)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        over = self.underMouse()
        if over:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(look.colour("dismiss_hover"))
            painter.drawRoundedRect(QRectF(self.rect()), 6, 6)
        ink = look.colour("button_text_hover" if over else "detail")
        side = _ICON
        icons.paint(
            painter, "close", ink,
            QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side),
            weight=2.0,
        )
        painter.end()
