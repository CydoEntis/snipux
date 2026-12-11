"""The sounds as the window shows them: the rows' buttons, the bar for the
one selected, and what each of them does."""

from __future__ import annotations

from PySide6.QtCore import QObject

from ..edit import Edit
from ..effects.editing import Effects
from ..exporting import Exporting
from ..timeline import TimelinePanel
from .editing import TrackEditing


class TracksWiring(QObject):
    def __init__(
        self,
        edit: Edit,
        panel: TimelinePanel,
        effects: Effects,
        exporting: Exporting,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._edit = edit
        self._panel = panel
        self._effects = effects
        self._exporting = exporting
        self.editing = TrackEditing(edit, panel.rail, self)
        headers, bar = panel.headers, panel.track_bar
        # Bound methods, not lambdas: one holding this object, kept by a
        # widget the window owns, would keep the window from being freed.
        headers.linkClicked.connect(self._on_link)
        headers.muteClicked.connect(self._on_mute)
        bar.volumeChosen.connect(self._on_volume)
        bar.muteClicked.connect(self._on_bar_mute)
        bar.deleteClicked.connect(self._on_bar_delete)
        bar.exportClicked.connect(self._on_bar_export)
        self.editing.selectionChanged.connect(self._on_selected)
        self.editing.changed.connect(self.sync)
        effects.selectionChanged.connect(self._on_effect_selected)

    def reset(self) -> None:
        self.editing.select(None)
        self.sync()

    def sync(self) -> None:
        self._panel.headers.show_tracks()
        self._panel.rail.update()
        self._panel.track_bar.show_track(self.editing.selected)

    def _on_link(self, kind: str) -> None:
        self.editing.toggle_link(self._edit.tracks.of(kind))

    def _on_mute(self, kind: str) -> None:
        self.editing.toggle_mute(self._edit.tracks.of(kind))

    def _on_volume(self, volume: int) -> None:
        if self.editing.selected is not None:
            self.editing.set_volume(self.editing.selected, volume)

    def _on_bar_mute(self) -> None:
        if self.editing.selected is not None:
            self.editing.toggle_mute(self.editing.selected)

    def _on_bar_delete(self) -> None:
        if self.editing.selected is not None:
            self.editing.toggle_deleted(self.editing.selected)

    def _on_bar_export(self) -> None:
        if self.editing.selected is not None:
            self._exporting.export_track(self.editing.selected)

    def _on_selected(self) -> None:
        if self.editing.selected is not None:
            self._effects.select(None)
        self.sync()

    def _on_effect_selected(self) -> None:
        if self._effects.selected is not None:
            self.editing.select(None)
