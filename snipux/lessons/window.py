"""A lesson's window: each step acted out above its words, Back and Next,
and Try it, which hands the step's action back and gets out of the way."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from snipux.design import tokens
from snipux.i18n import tr
from snipux.tour.dots import PageDots
from snipux.winchrome import AccentButton, SecondaryButton, WinWindow, mono_font, ui_font

from .model import Lesson, Step
from .stage import Stage

_WIDTH = 720
_HEIGHT = 616
_MARGIN = 22


class LessonWindow(WinWindow):
    """`tried` is a step's action, as Try it was pressed on it."""

    tried = Signal(str)

    def __init__(self, lesson: Lesson, steps: list[Step]):
        super().__init__(lesson.title, size=(_WIDTH, _HEIGHT))
        self.steps = steps
        self.index = 0
        self.maximise_button.hide()
        self.minimise_button.hide()
        self.setFixedSize(_WIDTH, _HEIGHT)
        self._build_body()
        self._build_buttons()
        self._show()

    def _build_body(self) -> None:
        self.stage = Stage()
        self.stage.setFixedHeight(self.stage.heightForWidth(_WIDTH - 2 * _MARGIN))
        self.counter = _label(11.5, 600, tokens.Color.ACCENT)
        self.title = _label(18, 600, tokens.Win.TEXT_PRIMARY)
        self.text = _label(13.5, 400, tokens.Win.TEXT_SECONDARY)
        self.keys = QHBoxLayout()
        self.keys.setSpacing(6)
        self.dots = PageDots(len(self.steps))
        column = QVBoxLayout(self.body)
        column.setContentsMargins(_MARGIN, 18, _MARGIN, 14)
        column.setSpacing(0)
        for widget, gap in ((self.stage, 18), (self.counter, 4), (self.title, 6), (self.text, 10)):
            column.addWidget(widget)
            column.addSpacing(gap)
        column.addLayout(self.keys)
        column.addStretch()
        column.addWidget(self.dots, alignment=Qt.AlignmentFlag.AlignHCenter)

    def _build_buttons(self) -> None:
        self.try_button = SecondaryButton(tr("Try it now"))
        self.try_button.clicked.connect(self.try_it)
        self.footer_left.addWidget(self.try_button)
        self.back_button = SecondaryButton(tr("Back"))
        self.back_button.clicked.connect(self.previous_step)
        self.next_button = AccentButton(tr("Next"))
        self.next_button.clicked.connect(self.next_step)
        for button in (self.try_button, self.back_button, self.next_button):
            button.setAutoDefault(True)
        self.footer_right.addWidget(self.back_button)
        self.footer_right.addWidget(self.next_button)

    @property
    def step(self) -> Step:
        return self.steps[self.index]

    @property
    def is_last(self) -> bool:
        return self.index == len(self.steps) - 1

    def next_step(self) -> None:
        if self.is_last:
            self.close()
            return
        self.index += 1
        self._show()

    def previous_step(self) -> None:
        if self.index > 0:
            self.index -= 1
            self._show()

    def try_it(self) -> None:
        action = self.step.action
        if not action:
            return
        self.close()
        self.tried.emit(action)

    def _show(self) -> None:
        step = self.step
        self.stage.show_scene(step.scene)
        self.counter.setText(tr("Step {step} of {steps}", step=self.index + 1, steps=len(self.steps)))
        self.title.setText(step.title)
        self.text.setText(step.text)
        _show_keys(self.keys, step.keys)
        self.dots.show_page(self.index)
        self.try_button.setVisible(bool(step.action))
        self.back_button.setVisible(self.index > 0)
        self.next_button.setText(tr("Done") if self.is_last else tr("Next"))
        self.next_button.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.close()
        elif key == Qt.Key.Key_Right:
            self.next_step()
        elif key == Qt.Key.Key_Left:
            self.previous_step()
        else:
            super().keyPressEvent(event)

    def _handle_edge_event(self, event) -> bool:
        """There is nothing to resize."""
        return False


def _label(size: float, weight: int, colour: str) -> QLabel:
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setFont(ui_font(size, weight))
    label.setStyleSheet(f"color: {colour};")
    return label


def _show_keys(row: QHBoxLayout, keys: tuple[str, ...]) -> None:
    while row.count():
        widget = row.takeAt(0).widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
    for key in keys:
        row.addWidget(_cap(key))
    row.addStretch()


def _cap(key: str) -> QWidget:
    win = tokens.Win
    cap = QLabel(key)
    cap.setFont(mono_font(11.5, 600))
    cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
    cap.setFixedHeight(26)
    cap.setMinimumWidth(28)
    cap.setStyleSheet(
        f"background: {win.CONTROL_BG}; color: {win.TEXT_PRIMARY};"
        f" border: 1px solid {win.CONTROL_BORDER_HOVER}; border-bottom-width: 3px;"
        " border-radius: 6px; padding: 0 8px;"
    )
    return cap
