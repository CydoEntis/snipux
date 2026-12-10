"""The panel: two rows of buttons, one at a time, and the rail under them."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...design import tokens
from ...winchrome import ui_font
from ..rail import TimelineRail
from ..trim import TrimState
from .readout import TrimReadout
from ...annotate import RowButton
from ...i18n import tr

_M = tokens.PlayerMetric
# What the readout beside the buttons needs to say anything at all.
_READOUT_ROOM = 160


class _ClicksButton(RowButton):
    """Only for a recording some are known of."""

    _offered = False
    _shown = True

    def offer(self, offered: bool) -> None:
        self._offered = offered
        self.setVisible(self._shown)

    def setVisible(self, visible: bool) -> None:
        self._shown = visible
        super().setVisible(visible and self._offered)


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
        self.readout = TrimReadout()
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self._heading)
        for button in self._trim_row:
            row.addWidget(button)
        for button in self._mark_row:
            button.hide()
            row.addWidget(button)
        row.addWidget(self.readout, 1)
        return row

    def _make_heading(self) -> None:
        self._heading = QLabel(tr("TRIM"))
        self._heading.setFont(ui_font(10.5, 600))
        self._heading.setStyleSheet(
            f"color: {tokens.Win.TEXT_SECTION}; letter-spacing: 1px; border: none;"
        )

    def _make_trim_row(self) -> tuple[RowButton, ...]:
        self.mark_in_button = RowButton(tr("Start here"), "Shift+I", edge="left")
        self.mark_out_button = RowButton(tr("End here"), "Shift+O", edge="right")
        self.cut_button = RowButton(tr("Cut from here"), "X", fits=tr("Cut to here"))
        self.cut_button.setToolTip(
            tr("Leave a piece out of the middle: from here, and then to here")
        )
        # One button for both ways to shorten a clip without losing what
        # happens in it: the row has no room for two more.
        self.shorten_button = RowButton(tr("Shorten…"), fits=tr("Faster to here"))
        self.shorten_button.setToolTip(tr("Play part of it faster, or cut out its silences"))
        self.reset_button = RowButton(tr("Reset"), "", flat=True)
        self.close_up_button = RowButton(tr("Zoom in"), "Shift+Z")
        self.close_up_button.setToolTip(tr("Closer to a part of the picture, from here"))
        self.clicks_button = _ClicksButton(tr("Clicks…"))
        self.clicks_button.setToolTip(tr("Zoom in on what you clicked, or show it"))
        self.hide_button = RowButton(tr("Hide sensitive"), fits=tr("Stop checking"))
        return (
            self.mark_in_button, self.mark_out_button, self.cut_button,
            self.shorten_button, self.close_up_button, self.clicks_button,
            self.hide_button,
            self.reset_button,
        )

    def _make_mark_row(self) -> tuple[RowButton, ...]:
        """In their place while a mark is selected: when it is there."""
        self.show_from_button = RowButton(tr("Show from here"), edge="left")
        self.show_to_button = RowButton(tr("Show to here"), edge="right")
        self.show_always_button = RowButton(tr("Whole clip"), flat=True)
        return self.show_from_button, self.show_to_button, self.show_always_button

    def show_row(self, *, marking: bool) -> None:
        self._heading.setText(tr("MARK") if marking else tr("TRIM"))
        for row, shown in ((self._trim_row, not marking), (self._mark_row, marking)):
            for button in row:
                button.setVisible(shown)
        self._fit_row()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_row()

    def _fit_row(self) -> None:
        """The buttons' keys go where the row has no room for them and the
        readout: in German and French its labels run a third longer."""
        buttons = [b for b in (*self._trim_row, *self._mark_row) if not b.isHidden()]
        needed = (
            2 * _M.PANEL_PAD[1] + self._heading.sizeHint().width() + _READOUT_ROOM
            + sum(button.full_width() + 10 for button in buttons)
        )
        for button in buttons:
            button.show_shortcut(needed <= self.width())

    def show_cut_started(self, started: bool) -> None:
        self.cut_button.set_text(tr("Cut to here") if started else tr("Cut from here"))

    def show_faster_started(self, started: bool) -> None:
        self.shorten_button.set_text(tr("Faster to here") if started else tr("Shorten…"))
