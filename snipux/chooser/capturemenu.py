"""The capture dropdown: the modes, and Hide sensitive. The delay and the
after-selection choice live in Settings, which seeds them for each snip."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from snipux.design import tokens
from snipux.i18n import tr
from snipux.rail import Menu, MenuRow, style

from .choices import Choices
from .modes import mode_rows

_PAD = 8
_COLUMN_GAP = 14


def _columns() -> list[tuple[str, tuple[str, ...]]]:
    """Each column's caption, and the modes under it, in the order shown. A
    mode that is missing from every column is not offered at all."""
    return [
        (tr("Area"), (
            tokens.LAST_REGION_MODE, "Region", tokens.FREEFORM_MODE, tokens.SCROLL_MODE,
        )),
        (tr("Window"), ("Window", tokens.ACTIVE_WINDOW_MODE, tokens.BROWSER_MODE)),
        (tr("Screen"), ("Full screen", tokens.WEBCAM_MODE)),
    ]


class CaptureMenu(Menu):
    """Built fresh each time it opens, from the choices as they stand."""

    modePicked = Signal(str)

    def __init__(self, choices: Choices, parent=None):
        super().__init__(parent)
        self.rows = {}
        self._add_modes(choices)

    def _add_modes(self, choices: Choices) -> None:
        specs = {spec.value: spec for spec in mode_rows(choices)}
        block = QWidget(self)
        layout = QHBoxLayout(block)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_COLUMN_GAP)
        for caption, values in _columns():
            column = self._column(caption, [specs[v] for v in values], choices, block)
            layout.addWidget(column, alignment=Qt.AlignmentFlag.AlignTop)
        self.row.addWidget(block, alignment=Qt.AlignmentFlag.AlignHCenter)

    def _column(self, caption: str, specs, choices: Choices, parent: QWidget) -> QWidget:
        column = QWidget(parent)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        layout.addWidget(_caption(caption, "muted", column, indent=_PAD, centred=True))
        for spec in specs:
            row = MenuRow(
                spec.label, icon=spec.glyph,
                # Only a greyed-out mode says anything here: why it cannot be picked.
                key=spec.aside if spec.disabled else "",
                checked=spec.value == choices.mode, parent=column,
            )
            row.value = spec.value
            row.setEnabled(not spec.disabled)
            row.setToolTip(spec.tooltip)
            row.clicked.connect(self._on_mode_clicked)
            layout.addWidget(row)
            self.rows[spec.value] = row
        return column

    def _on_mode_clicked(self) -> None:
        self.modePicked.emit(self.sender().value)


def _caption(
    text: str, colour: str, parent: QWidget, *, indent: int = 0, centred: bool = False,
) -> QLabel:
    label = QLabel(text, parent)
    label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    label.setFont(style.font(12 if colour == "muted" else 13, 400))
    label.setStyleSheet(f"color: {style.colour(colour).name()};")
    label.setContentsMargins(indent, 0, 0, 0)
    label.setWordWrap(bool(indent) and not centred)
    if centred:
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label
