"""The annotate rail on the overlay: when it shows, and what its buttons do."""

from __future__ import annotations

from snipux import platform, setup_desktop
from snipux.overlay.part import OverlayPart
from snipux.rail import motion


class BarHost(OverlayPart):
    def connect(self) -> None:
        """Bound methods, never lambdas: one holding the window, kept by a
        bar the window owns, is a cycle Python cannot see into, and the
        window -- frozen frame and all -- would never be freed.
        """
        self._connect_endings()
        window, bar = self.window, self.window.bar
        bar.toolSelected.connect(window.tools.on_selected)
        bar.toolPicked.connect(window.menus.on_tool_picked)
        bar.menuRequested.connect(window.menus.toggle)
        bar.dropperRequested.connect(window.eyedropper.toggle)
        bar.hideSensitiveToggled.connect(self.switch_hide_sensitive)
        window.chooser.hideSensitiveChanged.connect(self.sync_hide_sensitive)
        bar.set_remembered_position(setup_desktop.load_bar_position())
        bar.dragStarted.connect(window.menus.on_bar_drag_started)
        bar.positionRemembered.connect(self._remember_position)

    def _connect_endings(self) -> None:
        window, bar = self.window, self.window.bar
        bar.undoRequested.connect(window.ink.undo)
        bar.recordRequested.connect(window.switching.to_record)
        bar.discardRequested.connect(window.cancel)
        bar.copyRequested.connect(window.delivery.copy_and_close)
        bar.saveRequested.connect(window.delivery.save_and_close)
        bar.openRequested.connect(window.delivery.open_and_close)
        bar.pinRequested.connect(window.delivery.pin_and_close)

    def switch_hide_sensitive(self, on: bool) -> None:
        """The rail's toggle: the same switch the top bar has, saved."""
        window = self.window
        window.menus.close()
        window.chooser.set_hide_sensitive(on)
        setup_desktop.save_hide_sensitive(on)
        window.hiding.on_switched(on)
        self.sync_hide_sensitive()

    def sync_hide_sensitive(self, _on: bool | None = None) -> None:
        current = platform.current
        reason = "" if current.recognizes_text() else current.text_recognition_unavailable_reason()
        self.window.bar.set_hide_sensitive(self.window.chooser.hide_sensitive, reason)

    def _remember_position(self, monitor: str, x: float, y: float) -> None:
        """Where the next snip with no room puts it: the monitor, relative to the
        selection's, and the fraction of its travel there that `FloatingBar.spot`
        describes -- not pixels, so it still means somewhere on another size.
        """
        setup_desktop.save_bar_position(setup_desktop.BarPosition(monitor, (x, y)))

    def sync(self) -> None:
        """Show, place or hide the rail for the selection there is.

        Only on a window that is shown: a child's own `show()` is enough to
        paint it into a `grab()` of a window that never was.
        """
        window = self.window
        bar = window.bar
        if not self._belongs() or window.selection.rect is None or not window.isVisible():
            window.menus.hide_rail()
            return
        window.destinations.sync_face()
        window.tools.arm_default()
        self.sync_hide_sensitive()
        window.tools.sync_style()
        before, was_hidden = bar.pos(), bar.isHidden()
        bar.reposition(
            window.selection.rect,
            window.placement.bounds(),
            window.placement.bar_elsewhere(),
        )
        if was_hidden:
            bar.show()
            bar.raise_()
            motion.appear(bar, motion.RISE)
        elif bar.pos() != before:
            # A menu would be left behind where its button was.
            window.popups.close(animate=False)

    def _belongs(self) -> bool:
        """Whether this is a stage with a bar, whatever is selected.

        A selection exists from the first pixel of a drag, but the bar waits
        for the release: until then there is no region to act on. Asked of the
        *kind*, not of a recording being armed, which comes later. A window
        hovered in Window mode is a preview, not a selection. And Instant
        finishes on the release that ends the drag, so a toolbar shown until
        then would only offer a pen for a snip on its way to the clipboard --
        except over the rectangle Last region opened on, where no release is
        coming to finish it.
        """
        window = self.window
        return (
            window.session.active
            and not window.region_drag.is_active
            and not window.recording.armed
            and not window.picking.window_armed
            and window.chooser.kind != "record"
            and (window.outcome != "instant" or window.selection.opened_on_region)
        )

    def sync_history(self) -> None:
        window = self.window
        window.bar.set_undo_enabled(window.ink.can_undo)
        window.bar.set_redo_enabled(window.ink.can_redo)
