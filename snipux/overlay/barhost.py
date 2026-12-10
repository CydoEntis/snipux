"""The floating bar on the overlay: when it shows, and what its buttons do."""

from __future__ import annotations

from snipux import setup_desktop
from snipux.overlay.part import OverlayPart


class BarHost(OverlayPart):
    def connect(self) -> None:
        """Bound methods, never lambdas: one holding the window, kept by a
        bar the window owns, is a cycle Python cannot see into, and the
        window -- frozen frame and all -- would never be freed.
        """
        self._connect_endings()
        self._connect_tools()
        bar = self.window.bar
        bar.set_remembered_position(setup_desktop.load_bar_position())
        bar.dragStarted.connect(self.window.menus.on_bar_drag_started)
        bar.dragMoved.connect(self._on_dragged)
        bar.positionRemembered.connect(self._remember_position)

    def _connect_endings(self) -> None:
        window, bar = self.window, self.window.bar
        bar.undoRequested.connect(window.ink.undo)
        bar.redoRequested.connect(window.ink.redo)
        bar.clearRequested.connect(window.ink.clear)
        bar.copyRequested.connect(window.delivery.copy_and_close)
        bar.saveRequested.connect(window.delivery.save_and_close)
        bar.openRequested.connect(window.delivery.open_and_close)
        bar.pinRequested.connect(window.delivery.pin_and_close)
        bar.destinationMenuRequested.connect(window.destinations.open_menu)

    def _connect_tools(self) -> None:
        window, bar = self.window, self.window.bar
        bar.toolSelected.connect(window.tools.on_selected)
        bar.toolPicked.connect(window.menus.on_tool_picked)
        bar.familyMenuRequested.connect(window.menus.toggle_family)
        bar.styleRequested.connect(window.tools.toggle_style)
        bar.captureChipClicked.connect(window.menus.toggle_capture)
        # Hovering a control names it in the strip, and only there.
        bar.toolHovered.connect(window.tool_hint.preview_tool)
        bar.controlHovered.connect(window.tool_hint.preview_control)
        bar.toolUnhovered.connect(window.tool_hint.sync)

    def _on_dragged(self) -> None:
        """The strip naming the tool still hangs off the bar, on whichever monitor
        the drag has taken it to.
        """
        self.window.tool_hint.sync()

    def _remember_position(self, monitor: str, x: float, y: float) -> None:
        """Where the next snip with no room puts it: the monitor, relative to the
        selection's, and the fraction of its travel there that `FloatingBar.spot`
        describes -- not pixels, so it still means somewhere on another size.
        """
        setup_desktop.save_bar_position(setup_desktop.BarPosition(monitor, (x, y)))

    def sync(self) -> None:
        """Show, place or hide the bar for the selection there is.

        Only on a window that is shown: a child's own `show()` is enough to
        paint it into a `grab()` of a window that never was.
        """
        window = self.window
        if not self._belongs() or window.selection.rect is None or not window.isVisible():
            window.menus.hide_all()
            return
        window.destinations.sync_face()
        window.tools.arm_default()
        window.bar.reposition(
            window.selection.rect,
            window.placement.bounds(),
            window.placement.bar_elsewhere(),
        )
        window.bar.show()
        window.tool_hint.sync()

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
