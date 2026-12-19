"""The capture dropdown: the modes, and on the screenshot side what happens
once a region is let go of. The delay lives in Settings, which seeds it for
each snip."""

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


# What can happen once a region is let go of, as Settings words it. "annotate"
# is `edit` or `save`: which button waits on the bar is Settings' to say.
def _steps() -> list[tuple[str, str, str, str]]:
    return [
        ("instant", "copy", tr("Finish right away"),
         tr("No overlay, no toolbar. The snip goes straight out.")),
        ("annotate", "pen", tr("Annotate first"),
         tr("The frozen frame stays up with the drawing tools on it.")),
        ("review", "show", tr("Open in Edit"),
         tr("A separate window to look it over. It annotates too.")),
    ]


def step_of(after: str) -> str:
    """The step a stills destination is."""
    return "annotate" if after in ("edit", "save") else after


class CaptureMenu(Menu):
    """Built fresh each time it opens, from the choices as they stand."""

    modePicked = Signal(str)
    # "instant", "annotate" or "review".
    stepPicked = Signal(str)

    def __init__(self, choices: Choices, parent=None):
        super().__init__(parent)
        self.rows = {}
        self.step_rows: dict[str, MenuRow] = {}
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
        if choices.kind == "stills":
            steps = self._steps_column(choices, block)
            layout.addWidget(steps, alignment=Qt.AlignmentFlag.AlignTop)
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
                checked=spec.value == choices.mode, parent=column,
            )
            row.value = spec.value
            row.setEnabled(not spec.disabled)
            row.setToolTip(spec.tooltip)
            row.clicked.connect(self._on_mode_clicked)
            layout.addWidget(row)
            self.rows[spec.value] = row
        return column

    def _steps_column(self, choices: Choices, parent: QWidget) -> QWidget:
        column = QWidget(parent)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        layout.addWidget(_caption(tr("Then"), "muted", column, indent=_PAD, centred=True))
        chosen = step_of(choices.after)
        for step, glyph, label, tip in _steps():
            row = MenuRow(label, icon=glyph, checked=step == chosen, parent=column)
            row.value = step
            row.setToolTip(tip)
            row.clicked.connect(self._on_step_clicked)
            layout.addWidget(row)
            self.step_rows[step] = row
        return column

    def _on_mode_clicked(self) -> None:
        self.modePicked.emit(self.sender().value)

    def _on_step_clicked(self) -> None:
        self.stepPicked.emit(self.sender().value)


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
