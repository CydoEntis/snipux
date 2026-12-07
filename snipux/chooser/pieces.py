"""The chooser's three widgets: what they show, and where they hang."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QWidget

from snipux.design import tokens
from snipux.i18n import tr

from .choices import Choices
from .hintpill import _HintPill
from .row import ChooserRow
from .tab import _Tab


class Pieces:
    """The row and its hint pill while choosing, or the tab once collapsed."""

    def __init__(self, parent: QWidget | None):
        self.row = ChooserRow(parent)
        self.hint = _HintPill(parent)
        self.tab = _Tab(parent)

    def show(self, choices: Choices, explaining: QWidget | None) -> None:
        """Show `choices`, with the hint pill borrowed for the control being
        explained when there is one."""
        self._fill_row(choices)
        if explaining is not None:
            self.hint.set_content(explaining.hint_glyph, explaining.toolTip())
        else:
            self.hint.set_content(choices.glyph, choices.next_step())
        _glyph, after_label, _note = choices.after_display()
        hide = self.row.hide_flag
        self.tab.set_content(
            choices.glyph, tokens.mode_label(choices.mode),
            tr("then {destination}", destination=after_label),
            choices.kind == "stills" and hide.is_armed() and hide.is_available(),
        )

    def _fill_row(self, choices: Choices) -> None:
        row = self.row
        stills = choices.kind == "stills"
        row.stills.set_active(stills)
        row.record.set_active(not stills)
        row.mode_chip.set_content(choices.glyph, tokens.mode_label(choices.mode))
        after_glyph, _label, _note = choices.after_display()
        row.destination.set_glyph(after_glyph)
        row.destination.setToolTip(choices.destination_tooltip())
        # Stills only: recognition reads a frozen frame, and a recording has
        # no frozen frame to read.
        row.hide_flag.setVisible(stills)
        row.hide_flag.setToolTip(row.hide_flag.explanation())
        # The mirror of the line above: the pointer flag is a recording
        # question, and a still has no pointer in it to keep or drop.
        row.cursor_flag.setVisible(not stills)
        row.cursor_flag.setToolTip(row.cursor_flag.explanation())
        armed_delay = choices.delay != tokens.DELAY_DEFAULT
        row.delay_flag.set_value(choices.delay if armed_delay else "")
        row.delay_flag.setToolTip(choices.delay_tooltip())
        row.refit()

    def place(self, local: QRectF, *, choosing: bool) -> None:
        """Hang from `local`, the monitor's rect in the host window's own
        logical coordinates."""
        metric = tokens.BarMetric
        centre = local.x() + local.width() / 2
        top = local.y()
        self.row.move(round(centre - self.row.width() / 2), round(top))
        self.hint.move(
            round(centre - self.hint.width() / 2), round(top + metric.ROW_H + metric.HINT_GAP)
        )
        self.tab.move(round(centre - self.tab.width() / 2), round(top))
        self.row.setVisible(choosing)
        self.hint.setVisible(choosing)
        self.tab.setVisible(not choosing)
        if choosing:
            # The pill sits under the row; an open menu is its own window
            # and paints over both.
            self.hint.raise_()
            self.row.raise_()
        else:
            self.tab.raise_()

    def hide(self) -> None:
        for widget in (self.row, self.hint, self.tab):
            widget.hide()
