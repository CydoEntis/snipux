"""Everything under the picture: the transport, what is selected, and the
timeline."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ...i18n import tr
from ..rail import TimelineRail
from ..transport import TransportBar
from ..trim import TrimState
from .contextbar import ContextBar
from .headers import TrackHeaders
from .trackbar import TrackBar


class TimelinePanel(QWidget):
    """Its buttons and its rail are what there is to connect to."""

    def __init__(self, state: TrimState, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("timeline")
        # Or a subclass of QWidget paints no background of its stylesheet's.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(
            "QWidget#timeline { background: #111215;"
            " border-top: 1px solid rgba(255, 255, 255, 0.06); }"
        )
        self._state = state
        self.transport = TransportBar()
        self.context = ContextBar()
        self.track_bar = TrackBar()
        self.headers = TrackHeaders()
        self.rail = TimelineRail(state)
        column = QVBoxLayout(self)
        column.setContentsMargins(20, 10, 20, 12)
        column.setSpacing(8)
        column.addWidget(self.transport)
        column.addWidget(self.context)
        column.addWidget(self.track_bar)
        tracks = QHBoxLayout()
        tracks.setSpacing(0)
        tracks.addWidget(self.headers, 0, Qt.AlignmentFlag.AlignTop)
        tracks.addWidget(self.rail, 1)
        column.addLayout(tracks)
        self._name_buttons()
        self.rail.rows_changed.connect(self._sync_rows)
        self._sync_rows()

    def _name_buttons(self) -> None:
        """What the commands are wired to, wherever in the panel they are."""
        transport, context = self.transport, self.context
        self.readout = transport.readout
        self.reset_button = transport.reset_button
        self.shorten_button = transport.more_button
        self.cut_button = transport.cut_button
        self.hide_button = transport.hide_button
        self.show_from_button = context.show_from_button
        self.show_to_button = context.show_to_button
        self.show_always_button = context.show_always_button

    def sync(self) -> None:
        self.readout.set_state(self._state)
        self.reset_button.set_muted_look(
            not (self._state.trimmed or self._state.stretches)
        )

    def _sync_rows(self) -> None:
        self.headers.set_has_audio(self.rail.geo.has_audio)
        self.headers.set_tracks(self.rail.sounds.ordered())
        self.headers.setFixedHeight(self.rail.height())

    def show_cut_started(self, started: bool) -> None:
        self.cut_button.setVisible(started)

    def show_faster_started(self, started: bool) -> None:
        self.shorten_button.set_text(tr("Faster to here") if started else tr("More…"))

    def show_checking(self, checking: bool) -> None:
        """The check for sensitive text, and the button that stops it."""
        self.hide_button.setVisible(checking)
