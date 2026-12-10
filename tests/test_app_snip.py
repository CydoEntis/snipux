import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QRect, QRectF, QSize
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from app_support import (
    FailingCaptureBackend,
    FakeCaptureBackend,
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_capture_frame,
    make_controller,
    make_transport_state,
    qapp,
)
from snipux import log, output, platform, setup_desktop
from snipux.overlay import delivery as overlay_module
from snipux.app.recorder.state import ActiveRecording
from snipux.app.snip import timing
from snipux.capture import BackendRegistry
from snipux.capture import GeometryProvider
from snipux.overlay import OverlayWindow


class FakeGeometryProvider(GeometryProvider):
    """Stands in for `X11WindowGeometryProvider` in controller tests, so
    they can assert on *identity* (this exact instance reached the
    overlay) without depending on a real X11 session or `wmctrl`.
    """

    def is_available(self):
        return True

    def window_at(self, point):
        return None


class TestAppControllerCapture:
    def test_start_capture_opens_the_overlay_window(self, make_controller):
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        geometries = [QRectF(0, 0, 200, 200), QRectF(200, 0, 200, 200)]
        controller = make_controller(
            registry, FakeTransport(make_transport_state()), monitor_geometries=geometries
        )

        controller.start_capture()

        # A single OverlayWindow spanning the whole desktop, not one Overlay
        # per monitor -- the new overlay's own capture-mode popover is what
        # picks Region/Window/Full screen/Browser now, so nothing here
        # constructs the old editor window either.
        assert isinstance(controller.overlay.window, OverlayWindow)

    def test_warming_the_first_snip_shows_nothing_and_captures_nothing(
        self, make_controller
    ):
        backend = FakeCaptureBackend(make_capture_frame())
        captures = []
        capture = backend.capture
        backend.capture = lambda: captures.append(1) or capture()
        controller = make_controller(
            BackendRegistry([backend]), FakeTransport(make_transport_state())
        )
        before = set(QApplication.topLevelWidgets())

        controller.warm_first_snip()

        assert captures == []
        assert controller.overlay.window is None
        opened = [
            widget
            for widget in set(QApplication.topLevelWidgets()) - before
            if widget.isVisible()
        ]
        assert opened == []

    def test_warming_leaves_an_open_snip_alone(self, make_controller):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        controller.start_capture()
        overlay = controller.overlay.window

        controller.warm_first_snip()

        assert controller.overlay.window is overlay
        assert overlay.isVisible()

    def test_a_snip_that_opens_quickly_is_timed_but_not_logged(
        self, make_controller, monkeypatch
    ):
        notes = []
        monkeypatch.setattr(log, "note", lambda message, **_: notes.append(message))
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        monkeypatch.setattr(timing, "_SLOW_SNIP_MS", 60_000)

        controller.start_capture()

        assert set(controller.snips.timing.last_ms) == {"capture", "overlay"}
        assert [note for note in notes if "slow snip" in note] == []

    def test_a_slow_snip_is_logged_with_where_the_time_went(
        self, make_controller, monkeypatch
    ):
        notes = []
        monkeypatch.setattr(log, "note", lambda message, **_: notes.append(message))
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        monkeypatch.setattr(timing, "_SLOW_SNIP_MS", 0)

        controller.start_capture()

        (note,) = [note for note in notes if "slow snip" in note]
        assert "reading the screen" in note
        assert "showing the overlay" in note

    def test_start_capture_reads_the_hint_bar_preference_fresh_from_settings(
        self, make_controller, monkeypatch
    ):
        # AC (SNX-78): toggling the hint-bar preference in Settings takes
        # effect on the very next snip, the same "read fresh, not cached at
        # startup" rule `_on_captured`'s own `load_review_window()` call
        # already follows for the after-capture behaviour.
        monkeypatch.setattr(setup_desktop, "load_hints_enabled", lambda cd=None: True)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.start_capture()

        assert controller.overlay.window.notices.hints_enabled is True

    def test_start_capture_passes_the_controllers_geometry_provider_to_the_overlay(
        self, make_controller
    ):
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        provider = FakeGeometryProvider()
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
            geometry_provider=provider,
        )

        controller.start_capture()

        # Identity, not just type: proves the *injected* provider reached
        # the overlay rather than some default of OverlayWindow's own.
        assert controller.overlay.window.picking.provider is provider

    def test_start_capture_prefetches_desktop_state_beside_the_screenshot(
        self, make_controller, monkeypatch
    ):
        order = []
        done = threading.Event()

        def prefetch(names, provider):
            order.append(("prefetch", provider))
            done.set()

        class OrderedBackend(FakeCaptureBackend):
            def capture(self):
                order.append(("capture", None))
                return super().capture()

        monkeypatch.setattr(platform.current, "prefetch_snip_state", prefetch)
        provider = FakeGeometryProvider()
        controller = make_controller(
            BackendRegistry([OrderedBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
            geometry_provider=provider,
        )

        controller.start_capture()

        assert done.wait(timeout=5)
        # Started with the controller's own provider, and before the capture
        # returned -- that is the whole point of asking early.
        assert ("prefetch", provider) in order
        assert any(kind == "capture" for kind, _ in order)

    def test_start_capture_defaults_to_the_controllers_own_geometry_provider(
        self, make_controller
    ):
        # No geometry_provider passed to make_controller: AppController
        # must have already resolved its own default (build_default_
        # geometry_provider(), typically UnsupportedGeometryProvider under
        # the test environment's non-X11 session) rather than leaving
        # OverlayWindow to fall back to a *different* default of its own --
        # the acceptance criterion is that AppController always decides
        # which provider is used, on every path.
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.start_capture()

        assert controller.overlay.window.picking.provider is controller.snips._geometry_provider

    def test_start_capture_passes_the_controllers_registry_to_the_overlay(self, make_controller):
        # OverlayWindow re-grabs through this same registry for its own
        # delayed capture (and Window/Full screen mode) -- an inert default
        # registry there could never actually re-capture anything.
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.start_capture()

        assert controller.overlay.window.delayed.registry is registry

    def test_start_capture_is_a_noop_while_the_overlay_is_already_open(self, make_controller):
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        controller.start_capture()
        first_overlay = controller.overlay.window

        controller.start_capture()

        assert controller.overlay.window is first_overlay

    def test_start_capture_opens_a_new_overlay_once_the_previous_one_is_closed(
        self, make_controller
    ):
        # Proves the re-entrancy guard reads live visibility rather than
        # "an overlay was built at some point" -- otherwise a second Snip
        # after the first capture finished would stay stuck idle forever.
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        controller.start_capture()
        first_overlay = controller.overlay.window
        first_overlay.close()

        controller.start_capture()

        assert controller.overlay.window is not first_overlay
        assert isinstance(controller.overlay.window, OverlayWindow)

    def test_failed_capture_leaves_controller_idle(self, make_controller):
        registry = BackendRegistry([FailingCaptureBackend()])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.start_capture()

        assert controller.overlay.window is None

    def test_failed_capture_reports_it_through_the_tray_icon(self, make_controller, monkeypatch):
        # Forces the "tray exists" branch regardless of what the machine
        # actually running the tests reports (typically False under the
        # offscreen platform tests run under) -- this test is specifically
        # about the tray-reporting path; the no-tray fallback has its own
        # test below.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        registry = BackendRegistry([FailingCaptureBackend()])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        controller.start_capture()

        assert len(calls) == 1
        # The message body carries what actually failed, not a generic
        # "something went wrong" -- CaptureError.__str__ already collects
        # every backend's own failure per CLAUDE.md's "must not stop the
        # next one" rule, so surfacing it here is free.
        assert "failing" in calls[0][1]
        assert "capture failed" in calls[0][1]

        # The tray icon (and thus the resident process) is still alive and
        # usable after the failure, not torn down by it.
        assert controller.menu.snip_action.text() == "Snip"
        controller.start_capture()  # must not raise a second time


class TestAppControllerOverlayDismissal:
    """SNX-62: `OverlayWindow.copy()`/`save()` used to flatten the image,
    toast, and return without ever dismissing the overlay -- so
    `start_capture()`'s re-entrancy guard (which read `self._overlay.
    isVisible()`) refused every later Snip request for the rest of the
    session, the instant a user pressed Copy or Save once. Drives the real
    floating-bar buttons through a real, controller-opened overlay -- not
    `overlay.delivery.copy()`/`overlay.delivery.save()` called directly, since the bug was
    specifically in what clicking the button did (or didn't) to the window,
    not in `copy()`/`save()`'s own flatten-and-emit behaviour, which
    test_overlay.py already covers.
    """

    def _start_capture_with_selection(self, make_controller):
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        controller.start_capture()
        overlay = controller.overlay.window
        QTest.qWaitForWindowExposed(overlay)
        overlay.set_selection(QRect(0, 0, 200, 200))
        return controller, overlay

    def test_copy_dismisses_the_overlay_and_a_later_snip_is_not_refused(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(output, "copy_image_to_clipboard", lambda image: None)
        controller, first_overlay = self._start_capture_with_selection(make_controller)

        # The overlay's bar leads with a split action now, not a pair of
        # icon buttons; its face fires whichever destination it shows.
        first_overlay.bar._action.activated.emit("Copy")

        # The bug: this used to still be `first_overlay`, still isVisible(),
        # forever -- so the request below was silently swallowed.
        assert controller.overlay.window is None

        controller.start_capture()

        assert controller.overlay.window is not None
        assert controller.overlay.window is not first_overlay

    def test_save_dismisses_the_overlay_and_a_later_snip_is_not_refused(
        self, make_controller, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        controller, first_overlay = self._start_capture_with_selection(make_controller)

        first_overlay.bar._action.activated.emit("Save")

        assert controller.overlay.window is None

        controller.start_capture()

        assert controller.overlay.window is not None
        assert controller.overlay.window is not first_overlay


class TestACaptureIsConfirmed:
    """A snip that dismisses leaves nothing on screen to say it worked.

    The overlay's own toast is raised by `copy()`/`save()` and then taken
    down by `hideEvent` in the same turn of the event loop, because both
    callers close the window immediately -- so it has never actually been
    visible for a dismissing snip. `instant` is the worst case: no bar, no
    overlay, no window, just a flicker.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def _reported(self, controller, monkeypatch):
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
        return said

    def test_a_copy_says_so(self, make_controller, monkeypatch):
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "edit"
        )
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.delivery.copy()

        assert said == ["Copied to clipboard"]

    def test_a_failed_save_says_so_and_keeps_the_snip(self, make_controller, monkeypatch):
        # It used to say "Copied to clipboard" while nothing had been
        # copied or saved -- the overlay's own "Could not save" toast died
        # with the window.
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "edit"
        )

        def refuse(image, directory):
            raise PermissionError("access denied")

        monkeypatch.setattr(overlay_module.output, "save_image", refuse)
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))
        QGuiApplication.clipboard().clear()

        controller.overlay.window.delivery.save()

        assert len(said) == 1
        assert "Could not save" in said[0] and "access denied" in said[0]
        assert QGuiApplication.clipboard().image().size() == QSize(100, 80)
        for review in controller.editors.reviews:
            review.discard_unsaved_work()
            review.close()

    def test_a_failed_save_is_reported_even_when_review_opens(
        self, make_controller, monkeypatch
    ):
        # The review window shows the snip, not that its file never landed.
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review"
        )

        def refuse(image, directory):
            raise PermissionError("access denied")

        monkeypatch.setattr(overlay_module.output, "save_image", refuse)
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.delivery.save()

        assert any("Could not save" in line for line in said)
        assert len(controller.editors.reviews) == 1
        for review in controller.editors.reviews:
            review.discard_unsaved_work()
            review.close()

    def test_an_instant_capture_says_so_too(self, make_controller, monkeypatch):
        # The case that prompted this: the destination that shows no bar
        # and no overlay, so the screen simply flickers.
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "instant"
        )
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)

        controller.overlay.window.commit_selection(QRect(10, 10, 100, 80))

        assert said == ["Copied to clipboard"]

    def test_a_save_names_where_it_went(self, make_controller, monkeypatch, tmp_path):
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "save"
        )
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.delivery.save()

        assert len(said) == 1
        # The configured save folder -- `_recordings_land_in_a_temp_folder`
        # points it at tmp_path -- not a hardcoded ~/Pictures/snipux. Save
        # used to ignore the setting entirely.
        assert said[0].startswith(f"Saved to {tmp_path.name}/")
        assert said[0].endswith(".png")

    def test_a_cancelled_snip_says_nothing(self, make_controller, monkeypatch):
        # Esc is not a capture, so there is nothing to confirm.
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "edit"
        )
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.close()

        assert said == []

    def test_a_snip_opening_the_review_window_is_not_also_announced(
        self, make_controller, monkeypatch
    ):
        # It announces itself by opening a window; a balloon as well would
        # be telling the user what they are already looking at.
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: "review"
        )
        controller = self._controller(make_controller)
        controller.start_capture()
        said = self._reported(controller, monkeypatch)
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))

        controller.overlay.window.delivery.copy()

        assert len(controller.editors.reviews) == 1
        assert said == []


class TestASaveLandsAfterItsOverlayHasGone:
    """Save and Open close the overlay first and write the file after, so
    the controller hears about the capture with no overlay left to ask --
    and must not hear about a file before it exists."""

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    @pytest.fixture
    def writing(self, monkeypatch, tmp_path):
        """The background write, held until the test lets it go."""
        folder = tmp_path / "snips"
        monkeypatch.setattr(overlay_module.setup_desktop, "load_save_folder", lambda *a, **k: folder)
        state = SimpleNamespace(folder=folder, go=threading.Event(), error=None)
        really_write = overlay_module.output.files.write_image

        def write_image(image, path):
            assert state.go.wait(10), "the test never let the write finish"
            if state.error is not None:
                raise state.error
            really_write(image, path)

        monkeypatch.setattr(overlay_module.output.files, "write_image", write_image)
        yield state
        state.go.set()
        self._landed()

    def _landed(self):
        deadline = time.monotonic() + 10
        while overlay_module.output.saves_in_flight():
            assert time.monotonic() < deadline, "the save never reported back"
            QTest.qWait(1)

    def _snip(self, controller, monkeypatch, after):
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture", lambda cd=None: after
        )
        controller.start_capture()
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
        overlay = controller.overlay.window
        overlay.set_selection(QRect(10, 10, 100, 80))
        return overlay, said

    def test_nothing_is_said_or_listed_until_the_file_exists(
        self, make_controller, monkeypatch, writing
    ):
        controller = self._controller(make_controller)
        overlay, said = self._snip(controller, monkeypatch, "edit")

        overlay.bar.saveRequested.emit()

        assert controller.overlay.window is None
        assert said == []
        assert setup_desktop.load_recent_captures() == []
        writing.go.set()
        self._landed()
        [path] = writing.folder.iterdir()
        assert said == [f"Saved to {path.parent.name}/{path.name}"]
        assert setup_desktop.load_recent_captures() == [path]

    def test_a_save_opens_no_review_window_though_settings_ask_for_one(
        self, make_controller, monkeypatch, writing
    ):
        # With the overlay gone the controller used to fall back to the
        # stored preference -- which is not what this snip chose.
        monkeypatch.setattr(setup_desktop, "load_review_window", lambda cd=None: True)
        controller = self._controller(make_controller)
        overlay, said = self._snip(controller, monkeypatch, "edit")

        overlay.bar.saveRequested.emit()
        writing.go.set()
        self._landed()

        assert controller.editors.reviews == []
        assert len(said) == 1 and said[0].startswith("Saved to ")

    def test_open_shows_the_review_window_with_the_written_file(
        self, make_controller, monkeypatch, writing
    ):
        monkeypatch.setattr(setup_desktop, "load_review_window", lambda cd=None: False)
        controller = self._controller(make_controller)
        overlay, _said = self._snip(controller, monkeypatch, "edit")

        overlay.bar.openRequested.emit()
        assert controller.editors.reviews == []
        writing.go.set()
        self._landed()

        [review] = controller.editors.reviews
        [path] = writing.folder.iterdir()
        assert path.is_file()
        review.close()

    def test_a_newer_snip_does_not_decide_what_an_older_save_does(
        self, make_controller, monkeypatch, writing
    ):
        controller = self._controller(make_controller)
        overlay, _said = self._snip(controller, monkeypatch, "edit")
        overlay.bar.saveRequested.emit()
        # The next snip is already open, and headed for the review window,
        # when the first one's file lands.
        newer, _ = self._snip(controller, monkeypatch, "review")

        writing.go.set()
        self._landed()

        assert controller.editors.reviews == []
        newer.close()

    def test_a_write_that_fails_says_so_and_keeps_the_snip(
        self, make_controller, monkeypatch, writing
    ):
        writing.error = PermissionError("access denied")
        controller = self._controller(make_controller)
        overlay, said = self._snip(controller, monkeypatch, "edit")
        QGuiApplication.clipboard().clear()

        overlay.bar.saveRequested.emit()
        writing.go.set()
        self._landed()

        assert len(said) == 1
        assert "Could not save" in said[0] and "access denied" in said[0]
        # A closed overlay's copy may never reach a Wayland clipboard: the
        # snip is in a window of its own, and nothing claims it was copied.
        assert "clipboard" not in said[0]
        [review] = controller.editors.reviews
        assert review._canvas.rendered_image().size() == QSize(100, 80)
        # The only place it is, so closing it asks.
        assert review.has_unsaved_work
        review.discard_unsaved_work()
        review.close()
        assert setup_desktop.load_recent_captures() == []


class TestChooserKindIntegration:
    """SNX-120: the stills/record switch has to remember which side was
    last used *across snips*, not just across a `reopen()` on one live
    `Chooser` -- `start_capture` builds a whole new `OverlayWindow` (and so
    a whole new `Chooser`) each time, so nothing survives a session ending
    unless it is read from and written to disk, the same as `after_capture`
    already is.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def test_a_fresh_snip_opens_on_stills(self, make_controller):
        controller = self._controller(make_controller)

        controller.start_capture()

        assert controller.overlay.window.chooser.kind == "stills"

    def test_the_snip_after_a_recording_one_opens_on_stills_again(self, make_controller):
        # The side is deliberately not remembered: a snip that starts filming
        # because the session before was a recording is the bug this stops.
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.chooser.set_kind("record")
        controller.overlay.window.close()

        controller.start_capture()

        assert controller.overlay.window.chooser.kind == "stills"


class TestASecondRequestSurfacesTheOverlay:
    """A snip request while one is already open used to be a silent no-op.

    An overlay the user has lost track of then turns every later press of
    the shortcut into nothing at all, with no clue why -- indistinguishable
    from the keybinding having stopped working, and reported as exactly
    that.
    """

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def test_it_does_not_open_a_second_overlay(self, make_controller):
        controller = self._controller(make_controller)
        controller.start_capture()
        first = controller.overlay.window

        controller.start_capture()

        assert controller.overlay.window is first

    def test_it_reveals_an_overlay_still_inside_its_opacity_delay(self, make_controller):
        # Raising something still transparent would look like nothing
        # happening, which is the whole complaint.
        controller = self._controller(make_controller)
        controller.start_capture()
        controller.overlay.window.setWindowOpacity(0.0)

        controller.start_capture()

        assert controller.overlay.window.windowOpacity() == 1.0

    def test_a_request_after_it_closes_opens_a_fresh_one(self, make_controller):
        controller = self._controller(make_controller)
        controller.start_capture()
        first = controller.overlay.window
        first.close()

        controller.start_capture()

        assert controller.overlay.window is not None
        assert controller.overlay.window is not first


class TestTheHotkeyCannotBeLeftDead:
    """Ways the capture hotkey used to stop doing anything until snipux was
    restarted: something failed and left state saying a snip or a stop was
    still under way."""

    def _controller(self, make_controller):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )

    def test_a_snip_left_hidden_is_replaced_by_the_next_press(self, make_controller):
        controller = self._controller(make_controller)
        controller.start_capture()
        stuck = controller.overlay.window
        stuck.hide()

        controller.start_capture()

        assert controller.overlay.window is not None
        assert controller.overlay.window is not stuck
        assert controller.overlay.window.isVisible()

    def test_a_snip_hidden_for_its_delay_is_left_counting(self, make_controller, monkeypatch):
        controller = self._controller(make_controller)
        controller.start_capture()
        waiting = controller.overlay.window
        waiting.hide()
        monkeypatch.setattr(type(waiting), "counting_down", property(lambda self: True))

        controller.start_capture()

        assert controller.overlay.window is waiting

    def test_a_delayed_snip_that_fails_to_reopen_ends_the_session(
        self, make_controller, monkeypatch
    ):
        controller = self._controller(make_controller)
        controller.start_capture()
        overlay = controller.overlay.window
        overlay.hide()

        def broken(*_args, **_kwargs):
            raise ValueError("replace_frame broke")

        monkeypatch.setattr(overlay, "replace_frame", broken)

        with pytest.raises(ValueError):
            overlay.delayed.finish()

        assert controller.overlay.window is None

    def test_a_stop_that_fails_unexpectedly_still_frees_the_hotkey(
        self, make_controller, monkeypatch
    ):
        controller = self._controller(make_controller)
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))

        class Backend:
            stops_off_thread = False

            def take_warning(self):
                return None

            def stop(self):
                pass

        def broken_landing(*_args, **_kwargs):
            raise ValueError("the player would not open")

        monkeypatch.setattr(controller.recording.lander, "land", broken_landing)
        controller.recording.state.active = ActiveRecording(Backend(), "/tmp/rec.mp4", "open")

        controller.recording.stop()

        assert controller.recording.state.active is None
        assert controller.recording.state.stopping is False
        assert any("the player would not open" in line for line in said)


class TestTheChoosersOutcomeWins:
    """What the user picked on the chooser a moment ago beats a setting
    they configured once.
    """

    def _controller(self, make_controller, monkeypatch, stored_review: bool):
        monkeypatch.setattr(
            overlay_module.setup_desktop, "load_after_capture",
            lambda cd=None: "review" if stored_review else "clip",
        )
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 400, 300)],
        )
        controller.start_capture()
        controller.overlay.window.set_selection(QRect(10, 10, 100, 80))
        return controller

    def test_review_opens_a_window_even_when_the_setting_says_otherwise(
        self, make_controller, monkeypatch
    ):
        controller = self._controller(make_controller, monkeypatch, stored_review=False)
        controller.overlay.window.chooser.set_after("review")

        controller.overlay.window.delivery.copy()

        assert len(controller.editors.reviews) == 1

    @pytest.mark.parametrize("outcome", ["clip", "file"])
    def test_the_other_outcomes_open_nothing(
        self, make_controller, monkeypatch, outcome
    ):
        controller = self._controller(make_controller, monkeypatch, stored_review=True)
        controller.overlay.window.chooser.set_after(outcome)

        controller.overlay.window.delivery.copy()

        assert controller.editors.reviews == []

    def test_an_untouched_chooser_carries_what_settings_said(
        self, make_controller, monkeypatch
    ):
        # It is seeded from Settings when the overlay opens, so "untouched"
        # and "agrees with Settings" are the same state.
        controller = self._controller(make_controller, monkeypatch, stored_review=True)

        assert controller.overlay.window.outcome == "review"

        controller.overlay.window.delivery.copy()

        assert len(controller.editors.reviews) == 1
