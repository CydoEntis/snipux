"""A label, an optional note under it, and a control pushed to the right."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..design import tokens
from ..winchrome import Switch, ui_font
from .spinbox import SpinBox
from .text import note_label


def _row(widget: QWidget) -> QHBoxLayout:
    row = QHBoxLayout(widget)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(12)
    return row


def _label_and_note(label: str, note: str) -> QVBoxLayout:
    text = QVBoxLayout()
    text.setSpacing(2)
    title = QLabel(label)
    title.setFont(ui_font(12.5, 500))
    title.setStyleSheet(f"color: {tokens.Win.TEXT_BODY};")
    text.addWidget(title)
    if note:
        text.addWidget(note_label(note, tokens.Win.TEXT_NOTE))
    return text


class SwitchRow(QWidget):
    """Label, optional note, and a switch pushed to the right."""

    def __init__(self, label: str, note: str = "", checked: bool = False, parent=None):
        super().__init__(parent)
        row = _row(self)
        text = _label_and_note(label, note)
        row.addLayout(text, 1)

        self.switch = Switch()
        self.switch.setChecked(checked)
        self.switch.setAccessibleName(label)
        self.switch.setAccessibleDescription(note)
        row.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignTop)


class ControlRow(QWidget):
    """Label, optional note, and any control pushed to the right -- the
    general form of `SwitchRow` and `SpinRow`."""

    def __init__(self, label: str, note: str, control: QWidget, parent=None):
        super().__init__(parent)
        row = _row(self)
        text = _label_and_note(label, note)
        # A bare label centres on its control; one with a note under it
        # tops out level with the control, as `SwitchRow`'s does.
        align = Qt.AlignmentFlag.AlignTop if note else Qt.AlignmentFlag.AlignVCenter
        # Topped out by a stretch under it rather than by aligning the
        # layout: an aligned layout loses its height-for-width, and a note
        # that wraps to one line more than guessed -- as a longer
        # language's does -- had its last line cut off.
        if note:
            text.addStretch()
        row.addLayout(text, 1)

        self.control = control
        # The slider inside, where there is one: that is what takes focus.
        named = getattr(control, "slider", control)
        named.setAccessibleName(label)
        row.addWidget(control, 0, align)


class SpinRow(QWidget):
    """Label, optional note, and a bounded spin box pushed to the right --
    the numeric-control sibling of `SwitchRow`, for a setting that isn't a
    plain on/off (ticket 9's frame rate).
    """

    def __init__(
        self,
        label: str,
        note: str = "",
        value: int = 0,
        minimum: int = 1,
        maximum: int = 120,
        parent=None,
    ):
        super().__init__(parent)
        row = _row(self)
        text = _label_and_note(label, note)
        row.addLayout(text, 1)

        self.spin = SpinBox()
        self.spin.setRange(minimum, maximum)
        self.spin.setValue(value)
        self.spin.setAccessibleName(label)
        self.spin.setAccessibleDescription(note)
        row.addWidget(self.spin, 0, Qt.AlignmentFlag.AlignTop)
