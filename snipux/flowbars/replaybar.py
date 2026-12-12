"""The bar that asks how much of an instant replay to save, and of what."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from snipux import glass
from snipux.design import tokens
from snipux.i18n import tr

from .actionbutton import _ActionButton
from .buttons import _Divider
from .labelled import _TextButton
from .painting import paint_bar_glass


class ReplayBar(QWidget):
    """A view: says which choice is the one, and reports clicks. Enter saves
    what is chosen, Esc saves nothing.

    `lengths` are (seconds, label); `window_why_not` greys Focused window
    with the reason, where no window can be found."""

    saveClicked = Signal()
    cancelClicked = Signal()
    lengthChosen = Signal(int)
    windowChosen = Signal(bool)

    def __init__(
        self,
        lengths: list[tuple[int, str]],
        window_why_not: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(tr("Save replay"))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.glass = glass.Glass(self)
        self.length_buttons: dict[int, _TextButton] = {}
        self._build(lengths, window_why_not)

    def show_length(self, seconds: int) -> None:
        for length, button in self.length_buttons.items():
            button.set_active(length == seconds)

    def show_window(self, focused: bool) -> None:
        self.screen_button.set_active(not focused)
        self.window_button.set_active(focused)

    def _build(self, lengths: list[tuple[int, str]], window_why_not: str) -> None:
        metric = tokens.FlowMetric
        border = (metric.ROW_H - metric.BTN - 2 * metric.PAD) // 2
        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            metric.PAD, metric.PAD + border, metric.PAD, metric.PAD + border
        )
        layout.setSpacing(metric.GAP)
        self.save_button = _ActionButton(tr("Save"), shortcut="Enter", parent=self)
        self.save_button.clicked.connect(self.saveClicked)
        self.screen_button = self._button(tr("Whole screen"), lambda: self.windowChosen.emit(False))
        self.window_button = self._button(tr("Focused window"), lambda: self.windowChosen.emit(True))
        self.window_button.set_enabled(not window_why_not)
        self.window_button.setToolTip(window_why_not)
        self.cancel_button = self._button(tr("Cancel"), self.cancelClicked.emit)
        for seconds, label in lengths:
            self.length_buttons[seconds] = self._button(
                label, lambda seconds=seconds: self.lengthChosen.emit(seconds)
            )
        for widget in (
            self.save_button, _Divider(self), *self.length_buttons.values(),
            _Divider(self), self.screen_button, self.window_button,
            _Divider(self), self.cancel_button,
        ):
            layout.addWidget(widget)
        self.setFixedHeight(metric.ROW_H)
        self.adjustSize()

    def _button(self, label: str, clicked) -> _TextButton:
        button = _TextButton(label, self)
        button.clicked.connect(clicked)
        return button

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.saveClicked.emit()
        elif event.key() == Qt.Key.Key_Escape:
            self.cancelClicked.emit()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        paint_bar_glass(painter, self.glass, rect, tokens.FlowMetric.RADIUS, live=False)
        painter.end()
