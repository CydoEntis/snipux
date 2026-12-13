"""The picture over the timeline, and how the room is shared between them."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ... import setup_desktop
from .divider import SplitDivider
from .panel import ROWS_MIN_H, TimelinePanel

# Logical pixels: the picture is never squeezed shorter than this to show
# more of the timeline's rows.
PICTURE_MIN_H = 120


class PictureSplit(QWidget):
    """The picture, the divider and the timeline, top to bottom.

    What the divider moves is how much of the timeline's rows show: the
    transport above them always does, and so do the video's and the
    effects' rows (`ROWS_MIN_H`). The picture has the rest, and is fitted
    to it. How tall the rows were left is remembered for every recording;
    None is all of them, however many there are.
    """

    def __init__(self, picture: QWidget, panel: TimelinePanel, parent: QWidget | None = None):
        super().__init__(parent)
        self.picture, self.panel = picture, panel
        self.divider = SplitDivider()
        picture.setMinimumHeight(PICTURE_MIN_H)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(picture, 1)
        column.addWidget(self.divider)
        column.addWidget(panel)
        self._chosen = setup_desktop.load_editor_timeline_height()
        self._held_from = 0
        self.divider.pressed.connect(self._take_hold)
        self.divider.dragged.connect(self._drag)
        self.divider.released.connect(self._let_go)
        self.divider.resetRequested.connect(lambda: self.choose(None))
        # A row added, or a bar shown over the rows, changes what fits.
        panel.rail.rows_changed.connect(self._apply)
        panel.installEventFilter(self)
        self._apply()

    @property
    def chosen(self) -> int | None:
        """How tall the rows were left, in logical pixels, or None for all."""
        return self._chosen

    def choose(self, height: int | None) -> None:
        """Show `height` of the rows from now on, and remember it."""
        if height is not None and height >= self.panel.rows_height:
            height = None
        self._chosen = height
        setup_desktop.save_editor_timeline_height(height)
        self._apply()

    # -- the divider -----------------------------------------------------------

    def _take_hold(self) -> None:
        self._held_from = self.panel.rows.height()

    def _drag(self, down: float) -> None:
        # Down gives the picture more room, and the rows less.
        self._chosen = max(ROWS_MIN_H, round(self._held_from - down))
        self._apply()

    def _let_go(self) -> None:
        self.choose(self.panel.rows.height())

    # -- sharing the room ------------------------------------------------------

    def _apply(self) -> None:
        room = self._room_for_rows()
        wanted = self.panel.rows_height if self._chosen is None else self._chosen
        # None while all of them fit, so that a row added later shows too.
        fits_all = self._chosen is None and wanted <= room
        self.panel.show_rows(None if fits_all else min(wanted, room))

    def _room_for_rows(self) -> int:
        """How tall the rows can be with the picture no shorter than its least."""
        rest_of_panel = self.panel.minimumSizeHint().height() - self.panel.rows.height()
        return self.height() - self.divider.height() - PICTURE_MIN_H - rest_of_panel

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.panel and event.type() == QEvent.Type.LayoutRequest:
            self._apply()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply()
