"""Taking a snip: one grab of the desktop, and the overlay over it."""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication

from snipux import design, platform, setup_desktop, webui
from snipux.app.notices import Notices
from snipux.app.pins import Pins
from snipux.app.recorder.flow import RecordingFlow
from snipux.app.screens import Screens
from snipux.app.scrolling.flow import ScrollFlow
from snipux.app.webcam import WebcamPhotoFlow
from snipux.app.snip.captured import CapturedSnips
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.app.snip.timing import SnipTiming
from snipux.capture import (
    BackendRegistry,
    CaptureError,
    Frame,
    GeometryProvider,
    detect_session_type,
)
from snipux.i18n import tr

if TYPE_CHECKING:
    from snipux.overlay import OverlayWindow


class SnipFlow:
    """Every way of asking for a snip -- the shortcut, the tray, a request
    from a later launch -- comes through `start`."""

    def __init__(
        self,
        registry: BackendRegistry,
        geometry_provider: GeometryProvider,
        screens: Screens,
        overlay: OpenOverlay,
        recording: RecordingFlow,
        scrolling: ScrollFlow,
        webcam: WebcamPhotoFlow,
        captured: CapturedSnips,
        pins: Pins,
        notices: Notices,
    ):
        self._registry = registry
        self._geometry_provider = geometry_provider
        self._screens = screens
        self._overlay = overlay
        self._recording = recording
        self._scrolling = scrolling
        self._webcam = webcam
        self._captured = captured
        self._pins = pins
        self._notices = notices
        self.timing = SnipTiming()

    def start(self, *, kind: str = design.tokens.KIND_DEFAULT, asked_for: str = "") -> None:
        """`kind` is the side of the chooser the overlay opens on: "record"
        from the record shortcut. `asked_for` is what an AI tool asked the
        user to show it, for the overlay to say."""
        if self._recording.takes_snip_request():
            return
        if self._scrolling.takes_snip_request():
            return
        self._recording.make_way_for_a_snip()
        self._captured.make_way()
        if self._surface_the_open_overlay(kind):
            return

        self._prefetch()
        requested = time.perf_counter()
        try:
            frame = self._registry.capture()
        except CaptureError as exc:
            # A failed capture must not take down the resident process --
            # but silently returning to idle left a Print Screen press with
            # no feedback at all, indistinguishable from the key doing nothing.
            self._notices.notify(str(exc), title=tr("Snip failed"), warning=True)
            self._captured.asked.failed(f"The screen could not be captured: {exc}")
            return

        captured = time.perf_counter()
        self._overlay.window = self._open(frame, kind, asked_for)
        self.timing.note(requested, captured, time.perf_counter())

    def warm_up(self) -> None:
        from snipux.app.snip.warmup import build_an_unseen_overlay

        if self._overlay.window is None:
            build_an_unseen_overlay(self._registry, self._geometry_provider)

    def _surface_the_open_overlay(self, kind: str) -> bool:
        """Bring back an overlay that is already open, if one is.

        Opening a second on top of the first would be wrong, but so was the
        silent no-op this used to be: an overlay the user has lost track of
        turns every later press of the shortcut into nothing at all, which
        is indistinguishable from the keybinding having stopped working, and
        was reported as exactly that. Showing the one they have is both the
        honest answer and the actionable one -- it is right there, and Esc
        closes it.
        """
        overlay = self._overlay.window
        if overlay is None:
            return False
        if overlay.isVisible() or overlay.counting_down:
            # Covers the request landing inside the window's own opacity-0
            # reveal delay, which would otherwise raise something still
            # invisible.
            overlay.reveal()
            overlay.raise_()
            overlay.activateWindow()
            # The record shortcut over an overlay that is already up is the
            # switch on its chooser, pressed from the keyboard.
            if kind == "record" and not overlay.counting_down:
                overlay.set_kind(kind)
            return True
        # Hidden and not waiting out a delay: whatever was meant to show
        # it again failed. There is nothing to bring back, and returning
        # here turned every later press into nothing at all, so it is
        # dropped and this press snips afresh.
        self._overlay.window = None
        overlay.close()
        return False

    def _prefetch(self) -> None:
        """While the screenshot is being taken, ask the desktop the things
        the overlay will want to know the moment it has the picture."""
        threading.Thread(
            target=platform.current.prefetch_snip_state,
            args=(
                [screen.name() for screen in QGuiApplication.screens()],
                self._geometry_provider,
            ),
            name="snipux-prefetch",
            daemon=True,
        ).start()

    def _open(self, frame: Frame, kind: str, asked_for: str) -> OverlayWindow:
        """The overlay manages its own dismissal (Esc, Enter-to-copy, the
        bar's Copy/Save) and is already on screen when this returns, with any
        Wayland multi-monitor veil companions."""
        # Imported with the first snip, or the warm-up that stands in for it:
        # nothing before the tray is up needs an overlay.
        from snipux.overlay import open_overlay

        return open_overlay(
            frame,
            self._screens.geometries(),
            # Detected here, never assumed: a client can't position its own
            # window on Wayland, which is what open_overlay() covers.
            wayland=detect_session_type() == "wayland",
            # Read fresh for each snip: the Settings toggle must take effect
            # on the very next capture, not just the next launch.
            hints_enabled=setup_desktop.load_hints_enabled(),
            geometry_provider=self._geometry_provider,
            # So a delayed capture and Window/Full screen mode inside the
            # overlay itself have the same registry the initial capture used.
            registry=self._registry,
            on_dismissed=self._on_dismissed,
            # Fires only for a real capture, never for a cancelled snip.
            on_captured=self._captured.on_captured,
            on_pin_requested=self._pins.show,
            on_recording_requested=self._on_recording_requested,
            # Enter fires the stage's primary action, and while a recording
            # is armed that is Record. Without it Enter fell through to the
            # stills path and copied a *screenshot* of the region.
            on_recording_start=self._recording.begin,
            on_scrolling_requested=self._scrolling.request,
            on_webcam_requested=self._webcam.request,
            # The bar follows the armed region as its handles reframe it.
            on_recording_reframed=self._recording.reframe,
            # Choosing a fresh region on another Wayland output abandons
            # only the ready recording, not the whole capture session.
            on_recording_reselect=self._recording.reselect,
            # On multi-output Wayland the pointer may choose any one of the
            # stationary per-output surfaces. Keep pointing at that one for
            # outcome, recording chrome and cleanup.
            on_active_changed=self._on_activated,
            kind=kind,
            asked_for=asked_for,
        )

    def _on_recording_requested(self, *request) -> bool:
        # One may have come up over this overlay since it opened.
        self._captured.make_way()
        self._captured.note_recording(self._overlay.window)
        return self._recording.request(*request)

    def _on_activated(self, overlay: OverlayWindow) -> None:
        self._overlay.window = overlay

    def _on_dismissed(self) -> None:
        """Called once, the moment the overlay's session actually ends --
        Copy, Save, Enter, or Esc, every one of which routes through its
        `closeEvent`. The one place a live overlay is let go of: a guard that
        re-derived "is it still open" from `isVisible()` refused every later
        snip for the rest of the session once a dismissal left it stale.
        """
        overlay = self._overlay.window
        self._captured.note_where(overlay)
        self._overlay.window = None
        self._recording.on_overlay_gone()
        if not self._picture_on_its_way(overlay):
            self._captured.asked.cancelled()

    def _picture_on_its_way(self, overlay: OverlayWindow | None) -> bool:
        """Whether the snip that just closed still has a picture to deliver:
        a save written after closing, a scrolling screenshot, a webcam photo."""
        writing = overlay is not None and overlay.delivery.writing
        return writing or self._scrolling.is_running or self._webcam.is_running
