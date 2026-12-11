"""The effects as the window shows them: the shelf, the row on the timeline,
the bar for the one selected, and a drag from one to another."""

from __future__ import annotations

from PySide6.QtCore import QObject, QPoint
from PySide6.QtWidgets import QLabel, QWidget

from ...winchrome import ui_font
from ..playback import Playback
from ..timeline import TimelinePanel
from . import adding
from .editing import Effects
from .kinds import kind_of
from .model import Segment
from .shelf import EffectsShelf


class EffectsWiring(QObject):
    def __init__(
        self,
        effects: Effects,
        panel: TimelinePanel,
        shelf: EffectsShelf,
        playback: Playback,
        window: QWidget,
    ):
        super().__init__(window)
        self._effects = effects
        self._panel = panel
        self._rail = panel.rail
        self._playback = playback
        self._window = window
        self.shelf = shelf
        # What follows the pointer while a card is dragged.
        self.ghost = _ghost(window)
        self._connect_shelf()
        self._connect_timeline()

    def _connect_shelf(self) -> None:
        self._panel.transport.effects_toggled.connect(self.toggle_shelf)
        self._panel.headers.add_button.clicked.connect(self.open_shelf)
        self.shelf.closed.connect(self.close_shelf)
        self.shelf.picked.connect(self._add)
        self.shelf.dragged.connect(self._drag_card)
        self.shelf.dropped.connect(self._drop_card)

    def _connect_timeline(self) -> None:
        rail, context = self._rail, self._panel.context
        rail.effect_pressed.connect(self._on_pressed)
        rail.effect_dragged.connect(self._on_dragged)
        rail.effect_released.connect(self._effects.end_drag)
        context.remove_button.clicked.connect(self._effects.remove_selected)
        context.timesChosen.connect(self._effects.set_times)
        self._effects.selectionChanged.connect(self.sync)

    # -- the shelf ---------------------------------------------------------

    @property
    def shelf_open(self) -> bool:
        return not self.shelf.isHidden()

    def toggle_shelf(self) -> None:
        self._set_shelf(not self.shelf_open)

    def open_shelf(self) -> None:
        self._set_shelf(True)

    def close_shelf(self) -> bool:
        """Whether it was open."""
        was_open = self.shelf_open
        self._set_shelf(False)
        return was_open

    def _set_shelf(self, open_: bool) -> None:
        self.shelf.setVisible(open_)
        if open_:
            self.shelf.raise_()
        self._rail.set_shelf_open(open_)
        self.sync()

    # -- adding --------------------------------------------------------------

    def _add(self, kind_id: str) -> None:
        self._playback.pause()
        self._effects.add(kind_id)

    def _drag_card(self, kind_id: str, at: QPoint) -> None:
        kind = kind_of(kind_id)
        self.ghost.setText(f"<span style='color:{kind.colour}'>■</span>  {kind.name}")
        self.ghost.adjustSize()
        self.ghost.move(self._window.mapFromGlobal(at) + QPoint(10, -14))
        self.ghost.show()
        self.ghost.raise_()
        seconds = self._rail.time_under(at)
        if seconds is None:
            self._rail.show_drop(None)
            return
        span = adding.new_span(self._rail.state, kind_id, seconds, centred=True)
        self._rail.show_drop((kind_id, *span))

    def _drop_card(self, kind_id: str, at: QPoint) -> None:
        self.ghost.hide()
        self._rail.show_drop(None)
        seconds = self._rail.time_under(at)
        if seconds is not None:
            self._playback.pause()
            self._effects.add(kind_id, seconds)

    # -- on the timeline ------------------------------------------------------

    def _on_pressed(self, segment: Segment, grip: str, seconds: float) -> None:
        self._playback.pause()
        self._effects.begin_drag(segment, grip, seconds)
        position = self._rail.state.position
        if segment.mark is not None and not segment.start <= position <= segment.end:
            # Onto a frame it is on, so that it can be seen and dragged.
            self._playback.scrub(segment.start)
            self._rail.state.position = segment.start

    def _on_dragged(self, seconds: float) -> None:
        shown = self._effects.drag(seconds)
        if shown is not None:
            self._rail.state.position = shown
            self._playback.scrub(shown)
            self.sync()

    # -- what is shown --------------------------------------------------------

    def sync(self) -> None:
        selected = self._effects.selected
        self._rail.set_effects(self._effects.all(), selected)
        self._panel.context.show_segment(selected)
        self._panel.transport.show_effects(self._effects.count, self.shelf_open)


def _ghost(window: QWidget) -> QLabel:
    ghost = QLabel(window)
    ghost.setFont(ui_font(12, 500))
    ghost.setStyleSheet(
        "background: #26282d; color: #f4f4f5; padding: 5px 10px;"
        " border: 1px solid rgba(255, 255, 255, 0.14); border-radius: 7px;"
    )
    ghost.hide()
    return ghost
