from pathlib import Path

import pytest
from PySide6.QtCore import QMargins, QPoint, QPointF, QRectF, QSize
from PySide6.QtWidgets import QSystemTrayIcon

from app_support import (
    FakeCaptureBackend,
    FakeRecordingBackend,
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
from snipux import platform, player, setup_desktop
from snipux.app.recorder import menus
from snipux.app.recorder.placement import place_recording_hud
from snipux.capture import BackendRegistry
from snipux.design import tokens
from snipux.flowbars import FlowMenu, RecordingBar
from snipux.recording import RecorderRegistry


class TestPlaceRecordingHud:
    """SNX-123 ticket 8, reshaped by the recording-flow fixes:
    `place_recording_hud` is a pure function of plain `QRectF`/`QSize`
    values, unit-tested directly the same way test_recording.py tests
    `_rect_to_screen_pixels` -- no `QApplication` widgets involved.
    """

    HUD_SIZE = QSize(220, 44)
    SCREEN = QRectF(0, 0, 1000, 800)

    GAP = tokens.FlowMetric.BAR_OFFSET_Y

    def test_sits_centred_under_the_region_like_the_stills_bar(self):
        rect = QRectF(100, 300, 200, 150)

        result = place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE)

        assert result is not None
        assert result.top() == round(rect.bottom() + self.GAP)
        assert result.left() == round(rect.center().x() - 220 / 2)

    def test_the_bar_follows_the_region(self):
        # It sat top-centre whatever the region, and was reported as the
        # thing to fix: "the controls should follow the region no like how
        # screenshotting works?"
        first = place_recording_hud(
            QRectF(300, 100, 200, 200), [self.SCREEN], self.HUD_SIZE
        )
        second = place_recording_hud(
            QRectF(600, 300, 250, 200), [self.SCREEN], self.HUD_SIZE
        )

        assert first is not None and second is not None
        assert (first.left(), second.left()) == (400 - 110, 725 - 110)
        assert first.top() != second.top()

    def test_a_region_against_an_edge_keeps_its_bar_on_the_screen(self):
        rect = QRectF(0, 300, 50, 50)

        result = place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE)

        assert result is not None
        assert result.left() == 12

    def test_no_room_below_falls_back_to_top_centre(self):
        rect = QRectF(100, 600, 200, 190)

        result = place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE)

        assert result is not None
        assert result.top() == round(self.SCREEN.top() + 12.0)
        assert result.left() == round(self.SCREEN.center().x() - 220 / 2)

    def test_a_full_screen_recording_still_gets_somewhere_to_arm_from(self):
        # This returned None before, which made "no pill in a full-screen
        # recording" true by construction. Arming needs a visible Start for
        # a full-screen recording as much as any other, so that rule moved
        # to `_start_recording_ui`, which takes the pill down at the moment
        # recording actually begins.
        result = place_recording_hud(None, [self.SCREEN], self.HUD_SIZE)

        assert result is not None
        assert result.top() == round(self.SCREEN.top() + 12.0)

    def test_moves_below_a_region_that_covers_the_top_of_the_screen(self):
        rect = QRectF(0, 0, 1000, 200)

        result = place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE)

        assert result is not None
        assert result.top() == round(rect.bottom() + self.GAP)

    def test_never_overlaps_the_recorded_area(self):
        # The pill sitting inside the recording is the one thing top-centre
        # placement could newly get wrong, so it is checked across the
        # shapes that reach for the fallback rather than just one.
        for rect in (
            QRectF(0, 0, 1000, 200),
            QRectF(300, 0, 400, 100),
            QRectF(0, 0, 600, 60),
            QRectF(450, 30, 100, 500),
            QRectF(100, 300, 200, 150),
        ):
            result = place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE)
            assert result is not None, rect
            assert not QRectF(result).intersects(rect), rect

    def test_never_lands_under_a_dock_along_the_bottom(self, monkeypatch):
        # Placed below a recorded area that covers the top-centre strip, the
        # bar used to be checked against the screen's real bottom edge,
        # which a fixed dock paints over. Small enough to sit on the
        # offscreen test screen at any scale factor, so `screenAt` finds it
        # and the platform is actually asked.
        screen = QRectF(0, 0, 500, 500)
        rect = QRectF(0, 0, 500, 420)
        monkeypatch.setattr(platform.current, "reserved_margins", lambda found: QMargins())
        assert place_recording_hud(rect, [screen], self.HUD_SIZE) is not None

        monkeypatch.setattr(
            platform.current, "reserved_margins", lambda found: QMargins(0, 0, 0, 71)
        )

        assert place_recording_hud(rect, [screen], self.HUD_SIZE) is None

    def test_a_whole_monitor_recording_puts_the_bar_on_another_monitor(self):
        # The bar is the only visible Stop. Recording a whole monitor
        # leaves no room for it on that monitor -- top-centre is inside the
        # recorded area and "below" falls off the bottom -- and a second
        # monitor is guaranteed unfilmed, because only one is recorded.
        # Without this a full-monitor recording had no Stop at all.
        second = QRectF(1000, 0, 1000, 800)
        recorded = self.SCREEN

        result = place_recording_hud(recorded, [self.SCREEN, second], self.HUD_SIZE)

        assert result is not None
        assert not QRectF(result).intersects(recorded)
        assert second.contains(QRectF(result))

    def test_it_prefers_the_nearest_unrecorded_monitor(self):
        # Nearest, so the Stop button turns up beside the recording rather
        # than three displays away where nobody looks.
        near = QRectF(1000, 0, 1000, 800)
        far = QRectF(9000, 0, 1000, 800)

        result = place_recording_hud(
            self.SCREEN, [self.SCREEN, far, near], self.HUD_SIZE
        )

        assert result is not None
        assert near.contains(QRectF(result))

    def test_a_monitor_the_recording_reaches_into_is_not_a_home_for_the_bar(self):
        # A recording spanning two displays makes the second one filmed
        # too, so it is no safer than the first.
        second = QRectF(1000, 0, 1000, 800)
        spanning = QRectF(500, 0, 1200, 800)

        result = place_recording_hud(
            spanning, [self.SCREEN, second], self.HUD_SIZE
        )

        if result is not None:
            assert not QRectF(result).intersects(spanning)

    def test_none_when_the_region_leaves_nowhere_to_put_it(self):
        rect = QRectF(0, 0, 1000, 800)

        assert place_recording_hud(rect, [self.SCREEN], self.HUD_SIZE) is None

    def test_none_without_any_monitor_geometry(self):
        assert place_recording_hud(QRectF(0, 0, 10, 10), [], self.HUD_SIZE) is None

    def test_uses_the_monitor_the_recording_is_actually_on(self):
        # Including one at negative coordinates, the arrangement this
        # project already tests against real multi-monitor hardware.
        left_monitor = QRectF(-1920, 0, 1920, 1080)
        rect = QRectF(-1500, 400, 300, 200)

        result = place_recording_hud(
            rect, [self.SCREEN, left_monitor], self.HUD_SIZE
        )

        assert result is not None
        assert left_monitor.contains(QRectF(result))
        assert result.top() == round(rect.bottom() + self.GAP)
        assert result.left() == round(rect.center().x() - 220 / 2)

    def test_falls_back_to_the_union_for_a_region_between_two_monitors(self):
        # A centre landing in the gap between two non-adjacent monitors
        # belongs to neither; the union is the only rect that contains it.
        right_monitor = QRectF(1200, 0, 1000, 800)
        rect = QRectF(1000, 100, 200, 200)

        result = place_recording_hud(
            rect, [self.SCREEN, right_monitor], self.HUD_SIZE
        )

        assert result is not None
        union = self.SCREEN.united(right_monitor)
        assert result.left() == round(union.center().x() - 220 / 2)


class TestAppControllerRecordingAudio:
    """The audio menu offers what the platform can record, and the choice
    reaches the recorder."""

    def _controller(self, make_controller, backend):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
        )

    def _platform_reasons(self, monkeypatch, reasons):
        monkeypatch.setattr(
            platform.current, "audio_source_unavailable_reason",
            lambda source: reasons.get(source, ""),
        )

    def test_menu_greys_each_source_with_its_own_reason(self, make_controller, monkeypatch):
        self._platform_reasons(monkeypatch, {"system": "no desktop sound"})
        opened = []

        class RecordingFlowMenu(FlowMenu):
            def __init__(self, rows, *args, **kwargs):
                opened.append(rows)
                super().__init__(rows, *args, **kwargs)

        monkeypatch.setattr(menus, "FlowMenu", RecordingFlowMenu)
        controller = self._controller(make_controller, FakeRecordingBackend())
        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")

        controller.recording.menus.open_audio()

        reasons = {row[0]: row[4] for row in opened[0]}
        assert reasons == {"system": "no desktop sound", "mic": "", "off": ""}

    def test_the_chosen_source_reaches_the_backend(self, make_controller, monkeypatch):
        self._platform_reasons(monkeypatch, {})
        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)
        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")
        controller.recording.audio.source = "mic"

        controller.recording.begin()

        assert backend.audio_source == "mic"

    def test_a_source_that_went_away_records_muted_instead_of_failing(
        self, make_controller, monkeypatch
    ):
        self._platform_reasons(monkeypatch, {"mic": "No microphone found"})
        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)
        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")
        controller.recording.audio.source = "mic"

        controller.recording.begin()

        assert len(backend.start_calls) == 1
        assert backend.audio_source == "off"

    def test_the_last_source_is_what_the_next_recording_starts_with(
        self, make_controller, monkeypatch
    ):
        # Every recording used to start muted again, so sound was two
        # clicks away each time and easy to record without.
        self._platform_reasons(monkeypatch, {})
        # Whether this machine can record sound at all is the platform's
        # answer too (on Linux: is ffmpeg installed), so it is faked with
        # the per-source one rather than left to the runner.
        monkeypatch.setattr(platform.current, "records_audio", lambda: True)
        controller = self._controller(make_controller, FakeRecordingBackend())
        controller.recording.audio.source = "system"

        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")

        assert controller.recording.audio.source == "system"
        assert controller.recording.bar.widget.audio_control().toolTip() == "Audio: System"

    def test_choosing_a_source_is_remembered_across_restarts(
        self, make_controller, monkeypatch
    ):
        self._platform_reasons(monkeypatch, {})
        chosen = []

        class ChoosingFlowMenu(FlowMenu):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                chosen.append(self)

            def open_clear_of(self, *args, **kwargs):
                pass

        monkeypatch.setattr(menus, "FlowMenu", ChoosingFlowMenu)
        controller = self._controller(make_controller, FakeRecordingBackend())
        assert controller.recording.audio.source == "off"
        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")
        controller.recording.menus.open_audio()

        chosen[0].chosen.emit("system")

        assert setup_desktop.load_recording_audio() == "system"
        assert self._controller(
            make_controller, FakeRecordingBackend()
        ).recording.audio.source == "system"

    def test_a_remembered_source_that_went_away_shows_as_muted(
        self, make_controller, monkeypatch
    ):
        self._platform_reasons(monkeypatch, {"mic": "No microphone found"})
        controller = self._controller(make_controller, FakeRecordingBackend())
        controller.recording.audio.source = "mic"

        controller.recording.request(QRectF(10, 20, 300, 200), "No delay")

        assert controller.recording.audio.source == "off"

    def test_a_stored_source_nobody_knows_is_muted(self):
        setup_desktop.save_recording_audio("loopback")

        assert setup_desktop.load_recording_audio() == "off"


class TestAppControllerArmingARecording:
    """The gap between "I have chosen what to record" and "it is
    recording", which did not exist before: committing a selection started
    a backend on the spot, so the opening seconds of every recording were
    of the user getting ready.
    """

    def _controller(self, make_controller, monkeypatch, geometries=None):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=geometries or [QRectF(0, 0, 800, 600)],
        )
        return controller, backend

    def test_the_pill_offers_to_start_and_names_the_action(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)

        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        assert backend.start_calls == []
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.state() == RecordingBar.READY
        # Legible without being told: the label says what a click does.
        assert "Record" in controller.recording.bar.widget._action._label

    def test_reselecting_removes_only_the_ready_recording(self, make_controller, monkeypatch):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        path = Path(controller.recording.state.armed[3])
        assert path.exists()

        controller.recording.reselect()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        assert controller.recording.bar.widget is None
        assert not path.exists()

    def test_clicking_the_pill_starts_an_armed_recording(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert "Stop" in controller.recording.bar.widget._action._label

    def test_the_capture_hotkey_abandons_an_armed_recording_for_a_new_snip(
        self, make_controller, monkeypatch
    ):
        # It used to start the recording, on the reasoning that the hotkey
        # and the bar should agree. Wrong about which thing they agree on:
        # this shortcut means "give me a new snip" everywhere else, and a
        # user who drew the wrong region reaches for it to draw another.
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        controller.start_capture()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        # And it does what it always means: a fresh snip is open.
        assert controller.overlay.window is not None

    def test_the_countdown_pill_counts_down_and_names_the_action(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "3s")

        controller.recording.begin()

        assert controller.recording.bar.widget.state() == RecordingBar.COUNTING
        assert "3" in controller.recording.bar.widget._action._label
        assert controller.recording.countdown._numeral is not None

        controller.recording.countdown._timer.timeout.emit()

        assert "2" in controller.recording.bar.widget._action._label

    def test_the_numeral_is_gone_before_the_recording_starts(
        self, make_controller, monkeypatch
    ):
        # It stands inside the region: left up, it was in the whole recording.
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "3s")
        controller.recording.begin()
        numeral = controller.recording.countdown._numeral
        seen = []
        start = backend.start
        monkeypatch.setattr(
            backend, "start",
            lambda *args: (seen.append(numeral.isVisible()), start(*args))[1],
        )

        for _second in range(3):
            controller.recording.countdown._timer.timeout.emit()

        assert seen == [False]
        assert controller.recording.countdown._numeral is None

    def test_clicking_during_the_countdown_cancels_without_recording(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "3s")
        controller.recording.begin()
        _rect, _delay, _after, path = controller.recording.state.armed

        controller.recording.bar.widget.cancelClicked.emit()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        assert controller.recording.countdown._timer is None
        assert controller.recording.bar.widget is None
        # The reserved temp file goes with it -- the next crash sweep
        # could not tell an abandoned reservation from a recording that
        # was genuinely cut short.
        assert not Path(path).exists()

    def test_the_hotkey_abandons_a_countdown_for_a_new_snip_too(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "3s")
        controller.recording.begin()

        controller.start_capture()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        assert controller.recording.countdown._timer is None
        assert controller.overlay.window is not None

    def test_dismissing_the_overlay_abandons_the_armed_recording(
        self, make_controller, monkeypatch
    ):
        # The overlay holds the region a recording is being set up around,
        # so Esc is the user saying they do not want this one. Leaving it
        # armed left a bar offering to Record a region no longer on screen,
        # and a Record button that would have filmed it anyway.
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        assert controller.recording.bar.widget is not None

        controller.snips._on_dismissed()

        assert controller.recording.state.armed is None
        assert controller.recording.bar.widget is None
        assert backend.start_calls == []

    def test_a_second_start_press_does_not_stack_a_second_countdown(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "3s")
        controller.recording.begin()
        first_timer = controller.recording.countdown._timer

        controller.recording.begin()

        # A second timer would strand the first, still counting towards a
        # recording nothing holds a handle to.
        assert controller.recording.countdown._timer is first_timer

    def test_a_full_screen_recording_shows_the_pill_to_arm_then_hides_it(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)

        controller.recording.request(None, "No delay")

        # Nothing is being captured yet, so a Start control is safe here --
        # and without one there would be no way to begin a full-screen
        # recording at all.
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.state() == RecordingBar.READY

        controller.recording.begin()

        # The moment it could film itself, it goes; the tray tooltip
        # carries elapsed time from here, as it always did for this case.
        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget is None
        assert controller.tray.qt.toolTip() == "00:00"


class TestTheReadyBarPicksTheEnding:
    """The chip beside Record says what Stop will do with this recording,
    and its menu changes that for this recording alone -- the same ids the
    chooser's record side offers."""

    _controller = TestAppControllerArmingARecording._controller

    @pytest.fixture(autouse=True)
    def _no_real_ffmpeg(self, monkeypatch):
        # The GIF row asks whether a system ffmpeg exists; a test must never
        # run a real one.
        monkeypatch.setattr(player, "system_ffmpeg", lambda: "/usr/bin/ffmpeg")

    @staticmethod
    def _open_destination_menu(controller):
        controller.recording.bar.widget.destinationMenuRequested.emit()
        menu = controller.recording.menus._menu
        assert menu is not None
        return menu

    def test_the_chip_shows_the_ending_the_chooser_handed_over(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._controller(make_controller, monkeypatch)

        controller.recording.request(QRectF(50, 50, 200, 150), "No delay", "save")

        assert controller.recording.bar.widget.destination() == "save"
        assert controller.recording.bar.widget._destination_chip.label() == "Save"

    def test_the_chip_offers_every_ending(self, make_controller, monkeypatch):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        menu = self._open_destination_menu(controller)
        try:
            offered = [row[0] for row in menu._rows]
            assert offered == [row[0] for row in tokens.RECORD_DESTINATIONS]
            assert all(not row[4] for row in menu._rows)
        finally:
            menu.close()

    def test_choosing_an_ending_is_for_this_recording_only(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        stored = setup_desktop.load_recording_after()

        menu = self._open_destination_menu(controller)
        menu.chosen.emit("open")
        menu.close()

        assert controller.recording.state.armed[2] == "open"
        assert controller.recording.bar.widget._destination_chip.label() == "Open"
        # A per-recording override, never the user's setting.
        assert setup_desktop.load_recording_after() == stored

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.state.active[2] == "open"

    def test_every_ending_fits_its_menu(self, make_controller, monkeypatch):
        # Measured in the font actually in use, per CLAUDE.md: a note that
        # overruns is clipped mid-word rather than wrapped.
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        menu = self._open_destination_menu(controller)
        try:
            assert FlowMenu.fitting_width(menu._rows, 0) <= menu.width()
        finally:
            menu.close()

    def test_the_armed_delay_is_on_the_bar_and_follows_its_menu(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "3s")
        assert controller.recording.bar.widget._delay.value() == "3s"

        controller.recording.bar.widget.delayClicked.emit()
        menu = controller.recording.menus._menu
        menu.chosen.emit("10s")
        menu.close()

        assert controller.recording.state.armed[1] == "10s"
        assert controller.recording.bar.widget._delay.value() == "10s"

    def test_the_bar_is_glass_over_the_overlay_only_while_it_is_up(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.start_capture()
        overlay = controller.overlay.window
        assert overlay is not None and overlay.isVisible()

        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        assert controller.recording.bar.widget.glass.host() is overlay

        controller.recording.bar.widget.startClicked.emit()

        # Recording closed the overlay; what is behind the bar now is the
        # live desktop, not the frame it was blurring.
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.glass.host() is None


class TestTheReadyBarFollowsTheRegion:
    """The recording bar sits under its region, as the stills bar does, and
    follows the region while its handles reframe it."""

    _controller = TestAppControllerArmingARecording._controller
    GAP = tokens.FlowMetric.BAR_OFFSET_Y

    def test_arming_puts_the_bar_under_the_region(self, make_controller, monkeypatch):
        controller, _backend = self._controller(make_controller, monkeypatch)

        controller.recording.request(QRectF(250, 50, 200, 150), "No delay")

        bar = controller.recording.bar.widget
        assert bar.geometry().top() == 200 + self.GAP
        assert abs(bar.geometry().center().x() - 350) <= 1

    def test_reframing_takes_the_bar_with_it(self, make_controller, monkeypatch):
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")

        controller.recording.reframe(QRectF(300, 200, 200, 150))

        bar = controller.recording.bar.widget
        assert bar.geometry().top() == 350 + self.GAP
        assert abs(bar.geometry().center().x() - 400) <= 1
        # And the reframed region is the one armed.
        assert controller.recording.state.armed[0] == QRectF(300, 200, 200, 150)

    def test_a_reframe_with_nowhere_clear_to_go_leaves_the_bar_be(
        self, make_controller, monkeypatch
    ):
        # Mid-drag, a bar that vanished whenever the region briefly covered
        # everything would flicker; it waits where it was.
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        before = controller.recording.bar.widget.geometry()

        controller.recording.reframe(QRectF(0, 0, 800, 600))

        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.geometry() == before

    def test_recording_a_region_the_bar_cannot_clear_takes_the_bar_down(
        self, make_controller, monkeypatch
    ):
        # The bar is placed for whatever the drag last passed through; what
        # is filmed is the region at Record. A bar inside that would be in
        # the recording, so it goes, and the tray note says how to stop.
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        controller.recording.reframe(QRectF(0, 0, 800, 600))

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget is None

    def test_the_bar_stays_put_from_ready_to_live(self, make_controller, monkeypatch):
        # Rule 1: a bar must not shift sideways between stages.
        controller, _backend = self._controller(make_controller, monkeypatch)
        controller.recording.request(QRectF(50, 50, 200, 150), "No delay")
        ready = controller.recording.bar.widget.geometry()

        controller.recording.bar.widget.startClicked.emit()

        live = controller.recording.bar.widget.geometry()
        assert abs(live.center().x() - ready.center().x()) <= 1
        assert live.top() == ready.top()


class TestRecordingWhereWindowsCannotBePlaced:
    """Wayland: a window of snipux's own lands wherever the compositor puts
    it -- measured on GNOME 46, the outline's strips cascaded across the
    recorded region. So the ready bar lives inside the overlay, and once
    the overlay closes nothing of snipux's is on screen."""

    _controller = TestAppControllerArmingARecording._controller

    @pytest.fixture(autouse=True)
    def _wayland(self, monkeypatch):
        monkeypatch.setattr(platform.current, "places_windows", lambda: False)
        monkeypatch.setattr(
            platform.current, "show_recording_frame", lambda widgets: False
        )

    def _armed(self, make_controller, monkeypatch, delay="No delay"):
        controller, backend = self._controller(make_controller, monkeypatch)
        controller.start_capture()
        assert controller.overlay.window is not None and controller.overlay.window.isVisible()
        controller.recording.request(QRectF(250, 50, 200, 150), delay)
        return controller, backend

    def test_the_ready_bar_is_inside_the_overlay(self, make_controller, monkeypatch):
        controller, _backend = self._armed(make_controller, monkeypatch)

        assert controller.recording.bar.widget.parentWidget() is controller.overlay.window

    def test_it_sits_under_the_region_in_the_overlays_own_coordinates(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._armed(make_controller, monkeypatch)
        bar = controller.recording.bar.widget
        local = controller.overlay.window.to_local_point(QPointF(350, 200 + tokens.FlowMetric.BAR_OFFSET_Y))

        assert abs(bar.geometry().center().x() - local.x()) <= 1
        assert bar.geometry().top() == round(local.y())

    def test_recording_runs_with_nothing_of_snipuxs_on_screen(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._armed(make_controller, monkeypatch)
        reports = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: reports.append(text))

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget is None
        assert not controller.recording.chrome.region_frame.is_showing()
        assert any("tray" in r for r in reports)

    def test_hyprland_promotes_the_embedded_bar_to_live_controls(
        self, make_controller, monkeypatch
    ):
        placements = []
        monkeypatch.setattr(
            platform.current,
            "place_recording_controls",
            lambda widget, point, size: (
                placements.append((widget, QPoint(point), QSize(size))) or True
            ),
        )
        controller, backend = self._armed(make_controller, monkeypatch)
        embedded = controller.recording.bar.widget

        embedded.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget is not embedded
        assert controller.recording.bar.widget.parentWidget() is None
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert placements
        assert placements[-1][1].y() >= 0
        assert placements[-1][2].height() > 0

    def test_hyprland_maps_live_controls_before_the_overlay_handoff(
        self, make_controller, monkeypatch
    ):
        overlay_visible_at_placement = []

        def place(widget, point, size):
            overlay_visible_at_placement.append(
                controller.overlay.window is not None
                and controller.overlay.window.isVisible()
            )
            return True

        monkeypatch.setattr(
            platform.current, "place_recording_controls", place
        )
        controller, _backend = self._armed(make_controller, monkeypatch)

        controller.recording.bar.widget.startClicked.emit()

        assert overlay_visible_at_placement[0] is True
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.isVisible()

    def test_hyprland_keeps_one_stable_boundary_while_recording(
        self, make_controller, monkeypatch
    ):
        frames = []
        monkeypatch.setattr(
            platform.current,
            "place_recording_controls",
            lambda widget, point, size: True,
        )
        monkeypatch.setattr(
            platform.current,
            "show_recording_frame",
            lambda widgets: frames.append(list(widgets)) or True,
        )
        monkeypatch.setattr(
            platform.current,
            "uses_single_recording_frame_window",
            lambda: True,
        )
        controller, backend = self._armed(make_controller, monkeypatch)

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert len(frames) == 1
        assert len(frames[0]) == 1
        assert all(edge._colour.alpha() > 0 for edge in frames[0])
        assert controller.recording.chrome.region_frame.is_showing()

    def test_hyprland_live_stop_reaches_the_backend(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            platform.current,
            "place_recording_controls",
            lambda widget, point, size: True,
        )
        controller, backend = self._armed(make_controller, monkeypatch)

        controller.recording.bar.widget.startClicked.emit()
        controller.recording.bar.widget.stopClicked.emit()

        assert backend.stop_calls == [True]

    def test_full_monitor_controls_move_to_an_unrecorded_output(
        self, make_controller, monkeypatch
    ):
        left = QRectF(0, 0, 800, 600)
        right = QRectF(800, 0, 800, 600)
        monkeypatch.setattr(
            platform.current, "active_screen_geometry", lambda: left.toRect()
        )
        placements = []
        monkeypatch.setattr(
            platform.current,
            "place_recording_controls",
            lambda widget, point, size: placements.append(QPoint(point)) or True,
        )
        controller, backend = self._controller(
            make_controller, monkeypatch, geometries=[left, right]
        )
        controller.start_capture()
        controller.recording.request(None, "No delay")

        controller.recording.bar.widget.startClicked.emit()

        assert len(backend.start_calls) == 1
        assert backend.start_calls[0][0] is None
        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert placements[-1].x() >= right.left()

    def test_the_countdown_is_the_bars_alone(self, make_controller, monkeypatch):
        controller, _backend = self._armed(make_controller, monkeypatch, delay="3s")

        controller.recording.begin()

        assert controller.recording.countdown._numeral is None
        assert "3" in controller.recording.bar.widget._action._label
