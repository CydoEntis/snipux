"""The capture dropdown: what to capture, and under a rule the rest of what
is chosen before a screenshot."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from snipux.design import tokens
from snipux.i18n import tr
from snipux.rail import Menu, RailButton, style

from .choices import Choices
from .destinations import AFTER_ROWS
from .modes import mode_rows

_OPTION_H = 26
_PAD = 8


class SegmentRow(QWidget):
    """A caption and a few options, one of them on."""

    picked = Signal(str)

    def __init__(self, caption: str, options, current: str, parent=None):
        """`options` is (value, label, tooltip) triples. With no `caption`
        the options start at the left."""
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(_PAD, 2, 0, 2)
        layout.setSpacing(2)
        if caption:
            layout.addWidget(_caption(caption, "text", self))
            layout.addStretch(1)
            layout.addSpacing(_PAD)
        self.buttons: dict[str, RailButton] = {}
        for value, label, tip in options:
            button = RailButton(label=label, tip=tip, size=_OPTION_H, parent=self)
            button.value = value
            button.clicked.connect(self._on_clicked)
            self.buttons[value] = button
            layout.addWidget(button)
        if not caption:
            layout.addStretch(1)
        self.set_value(current)

    def set_value(self, current: str) -> None:
        self.value = current
        for value, button in self.buttons.items():
            button.set_on(value == current)
            button.set_icon(None, style.colour("accent") if value == current else None)

    def _on_clicked(self) -> None:
        value = self.sender().value
        self.set_value(value)
        self.picked.emit(value)


class CaptureMenu(Menu):
    """Built fresh each time it opens, from the choices as they stand."""

    modePicked = Signal(str)
    delayPicked = Signal(str)
    afterPicked = Signal(str)
    hideToggled = Signal(bool)

    def __init__(self, choices: Choices, parent=None):
        super().__init__(parent)
        self.rows = {}
        self.delay_row: SegmentRow | None = None
        self.after_row: SegmentRow | None = None
        self.hide_row = None
        self._add_modes(choices)
        if choices.kind == "stills":
            self.add_separator()
            self._add_delay(choices)
            self._add_after(choices)
            self._add_hide(choices)

    def _add_modes(self, choices: Choices) -> None:
        for spec in mode_rows(choices):
            row = self.add_row(
                spec.label, icon=spec.glyph, key=spec.aside,
                checked=spec.value == choices.mode,
            )
            row.value = spec.value
            row.setEnabled(not spec.disabled)
            row.setToolTip(spec.tooltip)
            row.clicked.connect(self._on_mode_clicked)
            self.rows[spec.value] = row

    def _add_delay(self, choices: Choices) -> None:
        options = [
            (delay, tr("Off") if delay == tokens.DELAY_DEFAULT else delay, "")
            for delay in tokens.DELAYS
        ]
        self.delay_row = self.add(SegmentRow(tr("Delay"), options, choices.delay, self))
        self.delay_row.picked.connect(self.delayPicked)

    def _add_after(self, choices: Choices) -> None:
        self.add(_caption(tr("After selecting"), "muted", self, indent=_PAD))
        # Save is annotating too, with another button in front.
        current = "edit" if choices.after == "save" else choices.after
        self.after_row = self.add(SegmentRow("", AFTER_ROWS, current, self))
        self.after_row.picked.connect(self.afterPicked)

    def _add_hide(self, choices: Choices) -> None:
        reason = choices.hide_sensitive_reason
        row = self.add_row(
            tr("Hide sensitive"), icon="hide",
            checked=choices.hide_sensitive and reason is None,
        )
        row.setEnabled(reason is None)
        row.setToolTip(tokens.HIDE_SENSITIVE_HINT[choices.hide_sensitive])
        row.clicked.connect(self._on_hide_clicked)
        self.hide_row = row
        if reason:
            # Under the row, wrapped: these run to a sentence.
            self.add(_caption(reason, "muted", self, indent=_PAD))

    def _on_mode_clicked(self) -> None:
        self.modePicked.emit(self.sender().value)

    def _on_hide_clicked(self) -> None:
        on = not self.hide_row.is_checked
        self.hide_row.set_checked(on)
        self.hideToggled.emit(on)


def _caption(text: str, colour: str, parent: QWidget, *, indent: int = 0) -> QLabel:
    label = QLabel(text, parent)
    label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    label.setFont(style.font(12 if colour == "muted" else 13, 400))
    label.setStyleSheet(f"color: {style.colour(colour).name()};")
    label.setContentsMargins(indent, 0, 0, 0)
    label.setWordWrap(bool(indent))
    return label
