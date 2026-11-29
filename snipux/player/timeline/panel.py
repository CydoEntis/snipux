"""The panel: three rows of buttons, one at a time, and the rail under them."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...design import tokens
from ...winchrome import _ui_font
from ..rail import TimelineRail
from ..trim import TrimState
from .readout import TrimReadout
from .rowbutton import RowButton

_M = tokens.PlayerMetric


class TimelinePanel(QWidget):
    """Its buttons and its rail are what there is to connect to."""

    def __init__(self, state: TrimState, parent: QWidget | None = None):
        super().__init__(parent)
        # Or a subclass of QWidget paints no background of its stylesheet's.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(
            f"background: {tokens.Win.CHROME_BG};"
            f" border-top: 1px solid {tokens.Win.SEPARATOR};"
        )
        pad_top, pad_h, pad_bottom = _M.PANEL_PAD
        column = QVBoxLayout(self)
        column.setContentsMargins(pad_h, pad_top, pad_h, pad_bottom)
        column.setSpacing(_M.PANEL_GAP)
        column.addLayout(self._build_row())
        self.rail = TimelineRail(state)
        column.addWidget(self.rail)

    def _build_row(self) -> QHBoxLayout:
        self._make_heading()
        self._trim_row = self._make_trim_row()
        self._mark_row = self._make_mark_row()
        self._crop_row = self._make_crop_row()
        self.readout = TrimReadout()
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self._heading)
        for button in self._trim_row:
            row.addWidget(button)
        for button in (*self._mark_row, *self._crop_row):
            button.hide()
            row.addWidget(button)
        row.addWidget(self.readout, 1)
        return row

    def _make_heading(self) -> None:
        self._heading = QLabel("TRIM")
        self._heading.setFont(_ui_font(10.5, 600))
        self._heading.setStyleSheet(
            f"color: {tokens.Win.TEXT_SECTION}; letter-spacing: 1px; border: none;"
        )

    def _make_trim_row(self) -> tuple[RowButton, ...]:
        self.mark_in_button = RowButton("Start here", "I", edge="left")
        self.mark_out_button = RowButton("End here", "O", edge="right")
        self.cut_button = RowButton("Cut from here", "X", fits="Cut to here")
        self.cut_button.setToolTip(
            "Leave a piece out of the middle: from here, and then to here"
        )
        self.reset_button = RowButton("Reset", "", flat=True)
        return (
            self.mark_in_button, self.mark_out_button, self.cut_button,
            self.reset_button,
        )

    def _make_mark_row(self) -> tuple[RowButton, ...]:
        """In their place while a mark is selected: when it is there."""
        self.show_from_button = RowButton("Show from here", edge="left")
        self.show_to_button = RowButton("Show to here", edge="right")
        self.show_always_button = RowButton("Whole clip", flat=True)
        return self.show_from_button, self.show_to_button, self.show_always_button

    def _make_crop_row(self) -> tuple[RowButton, ...]:
        self.crop_done_button = RowButton("Crop", "Enter", edge="left")
        self.crop_whole_button = RowButton("Whole picture", flat=True)
        self.crop_cancel_button = RowButton("Cancel", "Esc", flat=True)
        return self.crop_done_button, self.crop_whole_button, self.crop_cancel_button

    def show_row(self, *, marking: bool, cropping: bool) -> None:
        self._heading.setText("CROP" if cropping else "MARK" if marking else "TRIM")
        for row, shown in (
            (self._trim_row, not marking and not cropping),
            (self._mark_row, marking),
            (self._crop_row, cropping),
        ):
            for button in row:
                button.setVisible(shown)

    def show_cut_started(self, started: bool) -> None:
        self.cut_button.set_text("Cut to here" if started else "Cut from here")
