"""The top bar on the overlay: what it opens on, what its choices do, and
when it is up.

`snipux.chooser.Chooser` owns the mode, the destination and the delay it
shows; the overlay's other parts own everything downstream of them.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF

from snipux import design, platform, setup_desktop
from snipux.overlay.part import OverlayPart


class Choosing(OverlayPart):
    def __init__(self, window, kind: str):
        """`kind` is the side of the switch this snip opens on."""
        super().__init__(window)
        # Whether `sync` last saw a selection, so the letters pass to the
        # rail once, as one appears, rather than on every sync -- which
        # would undo Space opening the bar's menu.
        self._had_selection = False
        # What the frame was last painted as, so arming repaints it.
        self._painted_armed = False
        self._connect_picks()
        self._seed_destination()
        self._seed_availability()
        self._seed_hide_sensitive()
        # The stored value Settings edits too, so the two cannot disagree.
        window.chooser.set_record_cursor(setup_desktop.load_recording_draw_cursor())
        # Not remembered -- every snip opens on stills, because a snip that
        # started filming since the session before was a recording is the
        # wrong surprise (bars/divergences.md 25) -- but acted on: the
        # switch is on a row that reopens over a selection.
        #
        # The record shortcut is recording chosen on purpose, before the
        # overlay is up rather than on it: the same switch, already flipped.
        # Ahead of the connection and of Last region, so it arms nothing and
        # the overlay does not open on a recalled rectangle, which would be
        # an offer to film something nobody framed.
        window.chooser.set_kind(kind)
        window.chooser.kindChanged.connect(self._on_kind_changed)
        self._seed_last_region()
        window.chooser.hide_all()

    def _connect_picks(self) -> None:
        chooser = self.window.chooser
        chooser.modeChosen.connect(self.on_mode)
        # A mode with nothing left to aim at: Browser, and Full screen on a
        # desk with one monitor (`Chooser._fires_immediately`).
        chooser.fireImmediately.connect(self.on_mode)
        chooser.cancelled.connect(self.window.cancel)

    def _seed_destination(self) -> None:
        """Seeded from Settings. A pick from the dropdown's Then column is
        written back, so it is what the next snip opens on too."""
        chooser = self.window.chooser
        chooser.set_after(setup_desktop.load_after_capture())
        chooser.set_record_after_default(setup_desktop.load_recording_after())
        # The bar comes back over a selection, with the rail up.
        chooser.afterChanged.connect(self.window.destinations.sync_face)
        chooser.stepPicked.connect(self._on_step_picked)

    def _on_step_picked(self, step: str) -> None:
        window = self.window
        after = _destination(step)
        setup_desktop.save_after_capture(after)
        window.chooser.set_after(after)
        window.bar_host.sync()
        window.update()
        # Picked over a region already framed: that is the region to finish.
        framed = window.selection.rect is not None and not window.picking.window_armed
        if after == "instant" and framed:
            window.delivery.finish_instantly()

    def _seed_availability(self) -> None:
        window, chooser = self.window, self.window.chooser
        chooser.set_browser_available(window.picking.browser_tab is not None)
        chooser.set_active_window_available(
            window.picking.active_window is not None,
            design.tokens.ACTIVE_WINDOW_UNAVAILABLE
            if window.picking.provider.is_available()
            else design.tokens.ACTIVE_WINDOW_UNSUPPORTED,
        )
        chooser.set_scroll_available(
            platform.current.follows_scrolling(),
            platform.current.scrolling_unavailable_reason(),
        )
        # Whether Full screen fires on the pick or arms. The monitors this
        # window covers: no others can be offered from here.
        chooser.set_monitor_count(len(window.desk.monitors))

    def _seed_hide_sensitive(self) -> None:
        chooser = self.window.chooser
        chooser.set_hide_sensitive(setup_desktop.load_hide_sensitive())
        chooser.set_hide_sensitive_available(
            platform.current.recognizes_text(),
            platform.current.text_recognition_unavailable_reason(),
        )
        chooser.hideSensitiveChanged.connect(setup_desktop.save_hide_sensitive)
        chooser.hideSensitiveChanged.connect(self.window.hiding.on_switched)

    def _seed_last_region(self) -> None:
        """After the kind, because opening on a rectangle is stills-only."""
        chooser = self.window.chooser
        self.window.last_region.seed()
        chooser.set_reuse_last_region(setup_desktop.load_reuse_last_region())

    def connect_delay(self) -> None:
        """One delay, on the row and on the bar's popover, which has to exist
        before the first change can land."""
        window = self.window
        window.menus.capture.modeSelected.connect(window.picking.select_mode)
        window.menus.capture.delayChanged.connect(window.delayed.set_delay)
        window.chooser.delayChanged.connect(window.delayed.set_delay)
        # After the connections, so the stored countdown reaches the countdown
        # and the popover, which do not both exist until this point.
        window.chooser.set_delay(setup_desktop.load_capture_delay())

    def sync(self) -> None:
        """Up for as long as the overlay is, a selection or not: it holds the
        screenshot/record switch. Away while a region is being dragged out and
        while a recording counts down.
        """
        window, chooser = self.window, self.window.chooser
        # A Window-mode hover is not a selection: nothing is chosen until
        # the click.
        selected = window.selection.rect is not None and not window.picking.window_armed
        if selected and not self._had_selection:
            chooser.collapse()
        elif not selected and chooser.phase != "choosing":
            chooser.reopen()
        self._had_selection = selected
        if (
            not window.isVisible()
            or not window.session.active
            or window.region_drag.is_active
            or window.recording.counting
        ):
            chooser.hide_all()
        else:
            self._place(selected)
        if self._painted_armed != window.recording.armed:
            self._painted_armed = window.recording.armed
            window.update()
        window.notices.place_close_button()

    def _place(self, selected: bool) -> None:
        """On the selection's own monitor, or the one being worked on, and
        inside the part of it the desktop's own bar leaves free.

        Converted by the frame's origin, like every other absolute rect this
        window places, not by `geometry().topLeft()`. On Wayland a client is
        never told where its window is, so a primary monitor anywhere but
        the desktop's origin put the bar off it.
        """
        window = self.window
        placement, origin = window.placement, window.desk.frame.logical_origin
        monitor = placement.monitor() if selected else placement.active_monitor()
        window.chooser.set_screen(
            window.desk.usable_area(monitor),
            QPoint(round(origin.x()), round(origin.y())),
            QRectF(window.selection.rect) if selected else None,
            self._rail_rect() if selected else None,
        )

    def _rail_rect(self) -> QRectF | None:
        """The annotate rail's or the record rail's, whichever is up."""
        window = self.window
        for rail in (window.bar, window.recording.rail):
            if rail is not None and not rail.isHidden():
                return QRectF(rail.geometry())
        return None

    def _on_kind_changed(self, kind: str) -> None:
        """The stills/record switch flipped. Over a selection already made,
        Record is the user choosing to film it, so it is committed the way a
        drag on the record side is.

        Only a selection the user made: one this window recalled is an
        offer. Nor on a window the session is not on, where the kind is
        being seeded (`session.adopt`), and seeding must arm nothing.
        """
        window = self.window
        if (
            kind == "record"
            and window.session.active
            and window.selection.rect is not None
            and not window.selection.recalled
            and not window.picking.window_armed
            and not window.region_drag.is_active
        ):
            window.commit_selection(window.selection.rect)
            return
        # The bar is gated on the kind, and the size chip words itself by it.
        window.bar_host.sync()
        window.notices.place_close_button()
        window.update()

    def on_mode(self, mode: str) -> None:
        window = self.window
        if not window.session.accepts(replace_selection=True):
            return
        if window.recording.armed:
            # Another area: the recording of this one is given up first.
            window.recording.stand_down()
            window.set_selection(None)
        window.picking.select_mode(mode)


def _destination(step: str) -> str:
    """A Then pick as the stored `after_capture`. Annotating keeps the
    button Settings has waiting on the bar: Save where it finishes by
    saving, Copy otherwise."""
    if step != "annotate":
        return step
    stored = setup_desktop.load_after_capture()
    saves = stored == "save" or (stored == "instant" and setup_desktop.load_instant_saves())
    return "save" if saves else "edit"
