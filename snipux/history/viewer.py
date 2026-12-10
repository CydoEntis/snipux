"""One thing picked out and looked at."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from ..design import tokens
from ..i18n import tr
from ..winchrome import AccentButton, SecondaryButton, scrollbar_style, ui_font
from .actions import Action, actions_for
from .bigpicture import BigPicture
from .entries import Entry, caption_of, is_recording, name_of, text_of
from .metrics import VIEW_GAP, VIEW_MARGIN, WORDS_MAX_W

_MIDDLE = Qt.AlignmentFlag.AlignHCenter
_STEP_SIZE = 44


class Viewer(QWidget):
    """The picture as big as it fits, what can be done with it underneath,
    and the one before and after it at either side."""

    acted = Signal(object, object)      # an Action, an Entry
    stepped = Signal(int)

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.entry: Entry | None = None
        self.buttons: dict[Action, QPushButton] = {}
        self._body: QWidget | None = None
        self.before_button = self._step_button("‹", tr("Previous"), -1)
        self.after_button = self._step_button("›", tr("Next"), 1)
        self._title = _label(14.0, 600, tokens.Win.TEXT_PRIMARY)
        self._caption = _label(12.0, 400, tokens.Win.TEXT_SECONDARY)
        self._row = QHBoxLayout()
        self._row.setSpacing(8)
        self._lay_out()

    def _lay_out(self) -> None:
        self._middle = QHBoxLayout()
        self._middle.setSpacing(VIEW_GAP)
        self._middle.addWidget(self.before_button)
        # A widget and not only a layout, so that what is narrower than its
        # room leaves the buttons at the edges.
        stage = QWidget()
        self._bodies = QHBoxLayout(stage)
        self._bodies.setContentsMargins(0, 0, 0, 0)
        self._middle.addWidget(stage, 1)
        self._middle.addWidget(self.after_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(VIEW_GAP, VIEW_MARGIN, VIEW_GAP, VIEW_MARGIN)
        layout.setSpacing(VIEW_GAP)
        layout.addWidget(self._title, 0, _MIDDLE)
        layout.addLayout(self._middle, 1)
        layout.addWidget(self._caption, 0, _MIDDLE)
        layout.addLayout(self._row)

    def _step_button(self, text: str, name: str, by: int) -> QPushButton:
        button = SecondaryButton(text)
        button.setFixedSize(_STEP_SIZE, _STEP_SIZE)
        button.setFont(ui_font(20.0, 500))
        button.setAccessibleName(name)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setProperty("by", by)
        button.clicked.connect(self._on_step)
        return button

    # -- what is shown -----------------------------------------------------

    def look_at(self, entry: Entry, *, before: bool, after: bool, can_pin: bool) -> None:
        # Read again only where it can look different: a poster may have landed.
        if entry != self.entry or is_recording(entry):
            self._show_body(_body_for(entry))
        self.entry = entry
        self._title.setText(name_of(entry))
        self._caption.setText(caption_of(entry))
        self.before_button.setEnabled(before)
        self.after_button.setEnabled(after)
        self._show_buttons(actions_for(entry, can_pin=can_pin))

    def _show_body(self, body: QWidget) -> None:
        if self._body is not None:
            self._bodies.removeWidget(self._body)
            self._body.hide()
            self._body.deleteLater()
        self._body = body
        if isinstance(body, BigPicture):
            body.play_clicked.connect(self._on_play)
        self._bodies.addWidget(body)

    def _show_buttons(self, actions: list[Action]) -> None:
        while self._row.count():
            item = self._row.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        self._row.addStretch(1)
        self.buttons = {action: self._action_button(action) for action in actions}
        for button in self.buttons.values():
            self._row.addWidget(button)
        self._row.addStretch(1)

    def _action_button(self, action: Action) -> QPushButton:
        kind = AccentButton if action is Action.COPY else SecondaryButton
        button = kind(action.label)
        button.setProperty("action", action)
        button.clicked.connect(self._on_button)
        return button

    # -- events ------------------------------------------------------------

    def _on_button(self) -> None:
        self.acted.emit(self.sender().property("action"), self.entry)

    def _on_play(self) -> None:
        self.acted.emit(Action.EDIT, self.entry)

    def _on_step(self) -> None:
        self.stepped.emit(self.sender().property("by"))


class _Words(QPlainTextEdit):
    def __init__(self, text: str):
        super().__init__(text)
        self.setReadOnly(True)
        self.setMaximumWidth(WORDS_MAX_W)
        # The keys are the overlay's.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFont(ui_font(14.0, 400))
        win = tokens.Win
        self.setStyleSheet(
            f"QPlainTextEdit {{ background: {win.WINDOW_BG}; color: {win.TEXT_BODY};"
            f" border: 1px solid {win.BORDER}; border-radius: 9px; padding: 16px; }}"
            + scrollbar_style()
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        super().mousePressEvent(event)
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        event.accept()


def _body_for(entry: Entry) -> QWidget:
    words = text_of(entry)
    return BigPicture(entry) if words is None else _Words(words)


def _label(size: float, weight: int, colour: str) -> QLabel:
    label = QLabel()
    label.setFont(ui_font(size, weight))
    label.setStyleSheet(f"color: {colour}; background: transparent;")
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label
