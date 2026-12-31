"""The card's buttons, and the dismiss cross."""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QPainter
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QWidget

from snipux.i18n import tr
from snipux.rail import icons, tooltip

from . import look
from .content import Answer, CardAction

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

    def __init__(self, action: CardAction, parent: QWidget | None = None):
        super().__init__(action.label, parent)
        self.icon_name = action.icon
        self.follow(action)

    def follow(self, action: CardAction) -> None:
        """Be the button for `action`, which has the same icon."""
        self.action = action
        self.label = action.label
        self.done_label = action.done
        self.setEnabled(True)
        self.show_label(not action.icon_only)
        self.give(action.answer)

    def give(self, answer: Answer) -> None:
        """Say in the button what became of pressing it."""
        self.answer = answer
        self.setAccessibleName(self.word)
        self.update()

    @property
    def word(self) -> str:
        return self.done_label if self._is_done and self.done_label else self.label

    @property
    def _is_done(self) -> bool:
        return self.answer is Answer.DONE

    @property
    def _drawing(self) -> str:
        return {Answer.DONE: "check", Answer.FAILED: "close"}.get(self.answer, self.icon_name)

    @property
    def labelled(self) -> bool:
        return not self.tip_text

    def show_label(self, shown: bool) -> None:
        self.tip_text = "" if shown else self.label
        width = look.BUTTON_H
        if shown:
            # The longest it will ever say, so an answer does not resize it.
            font = QFontMetricsF(look.button_font())
            words = max(map(font.horizontalAdvance, (self.label, self.done_label)))
            width = round(_PAD_LEFT + _ICON + _ICON_GAP + words + _PAD_RIGHT + 0.5)
        self.setFixedSize(width, look.BUTTON_H)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        over = self.underMouse() or self.answer is Answer.BUSY
        painter.setOpacity(1.0 if self.isEnabled() else 0.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(look.colour("button_hover" if over else "button"))
        painter.drawRoundedRect(QRectF(self.rect()), _RADIUS, _RADIUS)
        ink = look.colour("button_text_hover" if over else "button_text")
        left = _PAD_LEFT if self.labelled else (self.width() - _ICON) / 2
        icons.paint(
            painter, self._drawing, ink,
            QRectF(left, (self.height() - _ICON) / 2, _ICON, _ICON), weight=2.0,
        )
        if self.labelled:
            painter.setFont(look.button_font())
            painter.setPen(ink)
            painter.drawText(
                self.rect().adjusted(_PAD_LEFT + _ICON + _ICON_GAP, 0, 0, 0),
                Qt.AlignmentFlag.AlignVCenter, self.word,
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

    def fill(self, actions: tuple[CardAction, ...], on_click) -> None:
        """Have a button for each. One that was there already stays, for its
        answer to come up in it."""
        before = {button.icon_name: button for button in self.buttons}
        self.buttons = []
        for place, action in enumerate(actions):
            button = before.pop(action.icon, None)
            if button is None:
                button = ActionButton(action)
                button.clicked.connect(partial(on_click, button))
            else:
                self._row.removeWidget(button)
                button.follow(action)
            self._row.insertWidget(place, button)
            button.show()
            self.buttons.append(button)
        for button in before.values():
            button.hide()
            button.setParent(None)
        self._make_fit()

    def _make_fit(self) -> None:
        gaps = look.BUTTON_GAP * max(0, len(self.buttons) - 1)
        for button in reversed(self.buttons):
            if sum(each.width() for each in self.buttons) + gaps <= self.width():
                break
            button.show_label(False)

    def button_for(self, icon: str) -> ActionButton | None:
        return next((each for each in self.buttons if each.icon_name == icon), None)

    def rest_except(self, last: ActionButton | None) -> None:
        """Nothing here can be pressed any more, and all of it stays where it
        is."""
        for button in self.buttons:
            button.setEnabled(button is last)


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
