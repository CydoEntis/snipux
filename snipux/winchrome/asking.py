"""Questions and warnings that have to be answered before anything goes on.

Called like QMessageBox's own, and answered like it. Drawn with Entis where
that can be; anywhere else it is Qt's box, which `dialogs` colours.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QRegion
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from .. import webui
from ..design import tokens
from .buttons import AccentButton, SecondaryButton
from .fonts import ui_font

_Button = QMessageBox.StandardButton
# The way out comes first and the way on last, whichever of them there are.
_OUT = (_Button.No, _Button.Cancel, _Button.Close)
_ON = (_Button.Yes, _Button.Save, _Button.Ok)
_ORDER = (*_OUT, _Button.Discard, *_ON)
_WIDTH, _PAD, _GAP, _RADIUS = 420, 24, 12, 12
# A question under this title says nothing more by it.
_NO_TITLE = "Snipux"
# A page is there in a tenth of this, unless something is wrong with it.
_PATIENCE_MS = 1500


def question(parent: QWidget | None, title: str, text: str, *buttons) -> _Button:
    return _ask(QMessageBox.question, "question", parent, title, text, *buttons)


def warning(parent: QWidget | None, title: str, text: str, *buttons) -> _Button:
    return _ask(QMessageBox.warning, "warning", parent, title, text, *buttons)


def information(parent: QWidget | None, title: str, text: str, *buttons) -> _Button:
    return _ask(QMessageBox.information, "information", parent, title, text, *buttons)


def _ask(plain, tone: str, parent, title: str, text: str, *buttons) -> _Button:
    if webui.is_available():
        box = AskBox(parent, tone, title, text, *buttons)
        webui.dress(box, "ask", window_has_the_keys=True)
        if box.entis is not None:
            box.leave_to_the_page()
            return box.ask()
        box.deleteLater()
    return plain(parent, title, text, *buttons)


class AskBox(QDialog):
    def __init__(
        self, parent: QWidget | None, tone: str, title: str, text: str,
        buttons: _Button = _Button.Ok, default: _Button = _Button.NoButton,
    ):
        super().__init__(parent)
        self.entis = None
        self.tone = tone
        self.setWindowTitle(title)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        if parent is not None:
            # Its own window waits and no other: over a snip taken meanwhile
            # neither a click nor Esc would do anything.
            self.setWindowModality(Qt.WindowModality.WindowModal)
        says, more = (text, "") if title == _NO_TITLE else (title, text)
        self.heading = _label(says, 16, 600, tokens.Win.TEXT_PRIMARY)
        self.words = _label(more, 13.5, 400, tokens.Win.TEXT_SECONDARY)
        self.words.setVisible(bool(more))
        shown = [each for each in _ORDER if buttons & each]
        # What closing it, or Esc, answers.
        self.answer = shown[0]
        self.buttons = self._build_buttons(shown, default)
        self._lay_out()

    def ask(self) -> _Button:
        self.exec()
        self.deleteLater()
        return self.answer

    def fit(self, height: int) -> None:
        """As tall as the page needs, about the same middle."""
        if height == self.height():
            return
        top = self.y() + (self.height() - height) // 2
        self.setFixedHeight(height)
        self.move(self.x(), top)

    def leave_to_the_page(self) -> None:
        """Keep Qt's words from showing for the moment before the page has
        its own, which would stand a little beside them."""
        for part in self._parts():
            part.setMask(QRegion(-2, -2, 1, 1))
        self.entis.installEventFilter(self)
        QTimer.singleShot(_PATIENCE_MS, self, self._show_without_a_page)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.entis and event.type() == QEvent.Type.HideToParent:
            self._show_without_a_page()
        return super().eventFilter(watched, event)

    def _show_without_a_page(self) -> None:
        if not self.entis.is_drawing:
            for part in self._parts():
                part.clearMask()

    def _parts(self) -> list[QWidget]:
        return [self.heading, self.words, *self.buttons]

    def _build_buttons(self, shown: list[_Button], default: _Button) -> list[QPushButton]:
        words = QDialogButtonBox(_as_box_buttons(shown))
        made = []
        for each in shown:
            text = words.button(QDialogButtonBox.StandardButton(each.value)).text()
            button = AccentButton(text) if each in _ON else SecondaryButton(text)
            if each is _Button.Discard and len(shown) == 2:
                button.setProperty("kit", "danger")
            button.clicked.connect(lambda _on=False, answer=each: self._take(answer))
            made.append(button)
        ready = default if default in shown else _return_presses(shown)
        made[shown.index(ready)].setDefault(True)
        made[shown.index(ready)].setFocus()
        return made

    def _take(self, answer: _Button) -> None:
        self.answer = answer
        self.accept()

    def _lay_out(self) -> None:
        row = QHBoxLayout()
        row.setSpacing(9)
        row.addStretch()
        for button in self.buttons:
            row.addWidget(button)
        column = QVBoxLayout(self)
        column.setContentsMargins(_PAD, _PAD, _PAD, _PAD)
        column.setSpacing(_GAP)
        column.addWidget(self.heading)
        column.addWidget(self.words)
        column.addSpacing(_GAP)
        column.addLayout(row)
        self.setFixedWidth(_WIDTH)
        self.setFixedHeight(column.totalHeightForWidth(_WIDTH))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(tokens.Win.BORDER))
        painter.setBrush(QColor(tokens.Win.WINDOW_BG))
        edge = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(edge, _RADIUS, _RADIUS)
        painter.end()


def _return_presses(shown: list[_Button]) -> _Button:
    """The way on, unless all it does is throw something away."""
    return shown[-1] if shown[-1] in _ON else shown[0]


def _as_box_buttons(shown: list[_Button]) -> QDialogButtonBox.StandardButton:
    together = QDialogButtonBox.StandardButton.NoButton
    for each in shown:
        together |= QDialogButtonBox.StandardButton(each.value)
    return together


def _label(text: str, size: float, weight: int, colour: str) -> QLabel:
    label = QLabel(text)
    # File names are in it, and they are anybody's to choose.
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setFont(ui_font(size, weight))
    label.setStyleSheet(f"color: {colour};")
    return label
