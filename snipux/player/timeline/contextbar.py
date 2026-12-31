"""The bar over the timeline for what is selected on it."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ... import design
from ...annotate import RowButton
from ...i18n import tr
from ...winchrome import ui_font
from ..effects.kinds import kind_of
from ..effects.model import Segment
from ..speed import TIMES
from ..times import format_tenths

_HEIGHT = 32


class ContextBar(QWidget):
    """What it is, when it is, and what can be done with it."""

    timesChosen = Signal(float)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("context")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(
            "QWidget#context { background: rgba(255, 255, 255, 0.04); border-radius: 8px; }"
        )
        self.setFixedHeight(_HEIGHT)
        self._make_labels()
        self._make_buttons()
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 2, 4, 2)
        row.setSpacing(8)
        for widget in (self.dot, self.name_label, self.range_label, self.hint_label):
            row.addWidget(widget)
        row.addStretch(1)
        for button in (*self.times_buttons.values(), self.show_from_button,
                       self.show_to_button, self.show_always_button, self.remove_button):
            row.addWidget(button)
        self.hide()

    def _make_labels(self) -> None:
        self.dot = QLabel()
        self.dot.setFixedSize(9, 9)
        self.name_label = QLabel()
        self.name_label.setFont(ui_font(12, 600))
        self.name_label.setStyleSheet("color: #f4f4f5;")
        self.range_label = QLabel()
        self.range_label.setFont(ui_font(12, 400))
        self.range_label.setStyleSheet("color: #c9cbd0;")
        self.hint_label = QLabel(tr("Drag to move · drag its ends to resize"))
        self.hint_label.setFont(ui_font(12, 400))
        self.hint_label.setStyleSheet("color: #6f747c;")
        # The first thing to give way in a narrow window.
        self.hint_label.setMinimumWidth(0)

    def _make_buttons(self) -> None:
        self.times_buttons: dict[int, RowButton] = {}
        for times in TIMES:
            button = RowButton(f"{times}×", "", flat=True)
            button.clicked.connect(lambda t=times: self.timesChosen.emit(float(t)))
            self.times_buttons[times] = button
        self.show_from_button = RowButton(tr("Show from here"), edge="left")
        self.show_to_button = RowButton(tr("Show to here"), edge="right")
        self.show_always_button = RowButton(tr("Whole clip"), flat=True)
        self.remove_button = _remove_button()

    def show_segment(self, segment: Segment | None) -> None:
        self.setVisible(segment is not None)
        if segment is None:
            return
        kind = kind_of(segment.kind)
        self.dot.setStyleSheet(f"background: {kind.colour}; border-radius: 3px;")
        self.name_label.setText(kind.name)
        self.range_label.setText(
            f"{format_tenths(segment.start)} – {format_tenths(segment.end)}"
        )
        for times, button in self.times_buttons.items():
            button.setVisible(segment.kind == "speed")
            button.set_muted_look(times != segment.times)
        for button in (self.show_from_button, self.show_to_button, self.show_always_button):
            button.setVisible(segment.mark is not None)
        if segment.mark is not None:
            self.show_always_button.set_muted_look(segment.mark.span is None)
        self._fit_hint()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_hint()

    def _fit_hint(self) -> None:
        self.hint_label.setVisible(self.width() >= 820)


def _remove_button() -> QPushButton:
    button = QPushButton(tr("Remove"))
    button.setIcon(design.icon("trash", "#ff9b91"))
    button.setFont(ui_font(12, 500))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setToolTip(tr("Remove it (Delete)"))
    button.setStyleSheet(
        "QPushButton { color: #ff9b91; background: rgba(255, 107, 94, 0.12);"
        " border: none; border-radius: 7px; padding: 5px 12px; }"
        "QPushButton:hover { background: rgba(255, 107, 94, 0.22); }"
    )
    return button
