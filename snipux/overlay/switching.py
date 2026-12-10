"""Changing your mind with a region already chosen: from a screenshot to a
recording of it and back, by the top bar's switch or Tab, and from a
recording back to choosing an area.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent

from snipux.i18n import tr
from snipux.overlay.part import OverlayPart


class Switching(OverlayPart):
    def key(self, event: QKeyEvent) -> bool:
        """Tab swaps screenshot and recording. Space goes back to choosing
        from an armed recording; over a screenshot it opens the top bar's
        menu."""
        window = self.window
        if event.modifiers() != Qt.KeyboardModifier.NoModifier:
            return False
        if event.key() == Qt.Key.Key_Space and window.recording.armed:
            self.to_top_bar()
            return True
        if event.key() != Qt.Key.Key_Tab or window.selection.rect is None:
            return False
        if window.chooser.kind == "record":
            self.to_stills()
        else:
            self.to_record()
        return True

    def pick(self, kind: str) -> None:
        """The top bar's switch. A region already chosen is kept."""
        if not self._has_region():
            self.window.chooser.set_kind(kind)
        elif kind == "record":
            self.to_record()
        else:
            self.to_stills()

    def to_record(self) -> None:
        """Arm a recording of the selection. Marks stay where they are, for
        the way back: a recording has none, which is said."""
        window = self.window
        if not self._has_region() or window.chooser.kind == "record":
            return
        window.popups.close(animate=False)
        window.ink.text_editor.commit()
        window.markpick.deselect()
        # Asking to film a recalled rectangle is adopting it.
        window.selection.recalled = False
        marked = bool(window.ink.drawn_in_selection())
        # Which commits the selection (`Choosing._on_kind_changed`).
        window.chooser.set_kind("record")
        if not window.recording.armed:
            # Refused, and `app` has said why.
            self._show_stills()
        elif marked:
            window.notices.say(
                "camcorder", tr("Marks are not recorded. Tab brings them back.")
            )

    def to_stills(self) -> None:
        window = self.window
        if (
            not self._has_region()
            or window.chooser.kind == "stills"
            or window.recording.counting
        ):
            return
        window.popups.close(animate=False)
        window.recording.stand_down()
        self._show_stills()

    def to_top_bar(self) -> None:
        window = self.window
        if window.recording.counting:
            return
        window.popups.close(animate=False)
        window.recording.stand_down()
        window.set_selection(None)
        window.apply_idle_cursor()

    def _has_region(self) -> bool:
        window = self.window
        return (
            window.selection.rect is not None
            and not window.region_drag.is_active
            and not window.picking.window_armed
        )

    def _show_stills(self) -> None:
        window = self.window
        # No release is coming to finish an Instant snip, so its rail stays.
        window.selection.opened_on_region = True
        window.chooser.set_kind("stills")
        window.bar_host.sync()
        window.choosing.sync()
        window.hiding.start()
        window.update()
