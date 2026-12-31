from pathlib import Path

import pytest
from PySide6.QtCore import QMargins, QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QSystemTrayIcon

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
from snipux.app.recorder.placement import place_recording_hud
from snipux.capture import BackendRegistry
from snipux.config.recording import save_recording_microphone
from snipux.design import tokens
from snipux.flowbars import RecordingBar
from snipux.platform import microphones
from snipux.platform.base.sound import Microphone
from snipux.rail import style
from snipux.recording import RecorderRegistry
from snipux.recordrail import RecordRail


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


REGION = QRectF(100, 100, 400, 250)
MICS = [Microphone("alsa_input.built-in", "Built-in microphone"),
        Microphone("alsa_input.usb", "USB microphone")]


class MixingBackend(FakeRecordingBackend):
    mixes_sound = True


def _controller(make_controller, monkeypatch, backend=None, geometries=None):
    monkeypatch.setattr(
        QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
    )
    backend = backend or FakeRecordingBackend()
    controller = make_controller(
        BackendRegistry([FakeCaptureBackend(make_capture_frame((800, 600)))]),
        FakeTransport(make_transport_state()),
        recorder_registry=RecorderRegistry([backend]),
        monitor_geometries=geometries or [QRectF(0, 0, 800, 600)],
    )
    return controller, backend


def _armed(controller, rect=REGION, delay="No delay", *after):
    """Arm over an open overlay, which is where the rail lives. Returns the
    rail."""
    controller.start_capture()
    assert controller.overlay.window.isVisible()
    controller.recording.request(rect, delay, *after)
    return controller.recording.bar.rail


def _committed(controller):
    """Armed the way a drag arms it, so the overlay knows it is."""
    controller.start_capture()
    window = controller.overlay.window
    window.chooser.set_kind("record")
    window.commit_selection(REGION.toRect())
    return controller.recording.bar.rail


def _sound_works(monkeypatch, reasons=None):
    monkeypatch.setattr(
        platform.current, "audio_source_unavailable_reason",
        lambda source: (reasons or {}).get(source, ""),
    )


def _microphones(monkeypatch, found=MICS):
    monkeypatch.setattr(microphones, "unavailable_reason", lambda: "")
    monkeypatch.setattr(microphones, "list_microphones", lambda: list(found))


def _pick(controller, identifier):
    controller.recording.menus.menu.rows[identifier].click()


class TestTheRailsSound:
    """Mic and system audio are two switches, and what they say is what the
    recorder is handed."""

    @pytest.fixture(autouse=True)
    def _machine(self, monkeypatch):
        _sound_works(monkeypatch)
        _microphones(monkeypatch)

    def test_a_recorder_that_mixes_takes_both(self, make_controller, monkeypatch):
        controller, backend = _controller(make_controller, monkeypatch, MixingBackend())
        rail = _armed(controller)

        rail.key(Qt.Key.Key_M)
        rail.system.click()
        assert not rail.mic.is_off and not rail.system.is_off
        rail.record.click()

        assert backend.audio_source == "both"

    def test_elsewhere_one_switches_the_other_off(self, make_controller, monkeypatch):
        controller, backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller)

        rail.key(Qt.Key.Key_M)
        rail.system.click()

        assert not rail.system.is_off and rail.mic.is_off
        rail.record.click()
        assert backend.audio_source == "system"

    def test_a_source_this_machine_lacks_is_greyed_with_its_reason(
        self, make_controller, monkeypatch
    ):
        _sound_works(monkeypatch, {"system": "No speakers or headphones found"})
        controller, _backend = _controller(make_controller, monkeypatch)

        rail = _armed(controller)

        assert not rail.system.isEnabled()
        assert rail.system.tip_text == "No speakers or headphones found"
        assert rail.mic.isEnabled()

    def test_a_source_that_went_away_records_muted_instead_of_failing(
        self, make_controller, monkeypatch
    ):
        _sound_works(monkeypatch, {"mic": "No microphone found"})
        controller, backend = _controller(make_controller, monkeypatch)
        controller.recording.request(REGION, "No delay")
        controller.recording.audio.source = "mic"

        controller.recording.begin()

        assert len(backend.start_calls) == 1
        assert backend.audio_source == "off"

    def test_the_switches_are_remembered_across_restarts(
        self, make_controller, monkeypatch
    ):
        controller, _backend = _controller(make_controller, monkeypatch, MixingBackend())
        rail = _armed(controller)

        rail.key(Qt.Key.Key_M)
        rail.system.click()

        assert setup_desktop.load_recording_audio() == "both"
        again, _backend = _controller(make_controller, monkeypatch, MixingBackend())
        assert again.recording.audio.source == "both"

    def test_a_stored_source_nobody_knows_is_muted(self):
        setup_desktop.save_recording_audio("loopback")

        assert setup_desktop.load_recording_audio() == "off"

    def test_its_button_lists_the_microphones_and_the_choice_is_recorded(
        self, make_controller, monkeypatch
    ):
        controller, backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller)

        rail.mic.click()
        assert list(controller.recording.menus.menu.rows) == [
            "off", "", *(m.id for m in MICS),
        ]
        assert controller.overlay.window.popups.current is controller.recording.menus.menu
        _pick(controller, MICS[1].id)

        assert not controller.overlay.window.popups.is_open
        assert not rail.mic.is_off
        assert rail.mic.tip_text == "Microphone: USB microphone"
        rail.record.click()
        assert backend.options.microphone == MICS[1].id

    def test_no_microphone_in_the_menu_switches_it_off(
        self, make_controller, monkeypatch
    ):
        setup_desktop.save_recording_audio("mic")
        controller, backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller)

        rail.mic.click()
        _pick(controller, "off")

        assert rail.mic.is_off
        rail.record.click()
        assert backend.audio_source == "off"

    def test_a_microphone_that_was_unplugged_leaves_the_default(
        self, make_controller, monkeypatch
    ):
        save_recording_microphone("alsa_input.gone")
        setup_desktop.save_recording_audio("mic")
        controller, backend = _controller(make_controller, monkeypatch)

        _armed(controller).record.click()

        assert backend.audio_source == "mic"
        assert backend.options.microphone == ""

    def test_where_microphones_cannot_be_listed_the_menu_says_why(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(microphones, "unavailable_reason", lambda: "needs pactl")
        monkeypatch.setattr(microphones, "list_microphones", lambda: [])
        controller, _backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller)

        rail.mic.click()

        menu = controller.recording.menus.menu
        assert list(menu.rows) == ["off", ""]
        assert "needs pactl" in [label.text() for label in menu.findChildren(QLabel)]

    def test_m_switches_the_microphone(self, make_controller, monkeypatch):
        controller, _backend = _controller(make_controller, monkeypatch)
        rail = _committed(controller)

        QTest.keyClick(controller.overlay.window, Qt.Key.Key_M)
        assert not rail.mic.is_off
        QTest.keyClick(controller.overlay.window, Qt.Key.Key_M)
        assert rail.mic.is_off


class TestAppControllerArmingARecording:
    """The gap between "I have chosen what to record" and "it is
    recording", which did not exist before: committing a selection started
    a backend on the spot, so the opening seconds of every recording were
    of the user getting ready.
    """

    def test_the_rail_is_on_the_overlay_and_offers_to_record(
        self, make_controller, monkeypatch
    ):
        controller, backend = _controller(make_controller, monkeypatch)

        rail = _armed(controller)

        assert backend.start_calls == []
        assert rail.parentWidget() is controller.overlay.window
        assert rail.isVisible()
        assert rail.state() == RecordRail.READY
        assert rail.record.label == "Record"

    def test_reselecting_removes_only_the_ready_recording(self, make_controller, monkeypatch):
        controller, backend = _controller(make_controller, monkeypatch)
        _armed(controller)
        path = Path(controller.recording.state.armed[3])
        assert path.exists()

        controller.recording.reselect()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        assert controller.recording.bar.widget is None
        assert controller.overlay.window.recording.rail is None
        assert not path.exists()

    def test_pressing_record_starts_and_swaps_the_rail_for_the_bar(
        self, make_controller, monkeypatch
    ):
        controller, backend = _controller(make_controller, monkeypatch)

        _armed(controller).record.click()

        assert len(backend.start_calls) == 1
        bar = controller.recording.bar.widget
        assert bar.state() == RecordingBar.LIVE
        assert bar.parentWidget() is None
        assert not bar.stop_button.isHidden()

    def test_the_capture_hotkey_abandons_an_armed_recording_for_a_new_snip(
        self, make_controller, monkeypatch
    ):
        # It used to start the recording, on the reasoning that the hotkey
        # and the bar should agree. Wrong about which thing they agree on:
        # this shortcut means "give me a new snip" everywhere else, and a
        # user who drew the wrong region reaches for it to draw another.
        controller, backend = _controller(make_controller, monkeypatch)
        controller.recording.request(REGION, "No delay")

        controller.start_capture()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        assert controller.overlay.window is not None

    def test_the_count_is_inside_the_region_with_the_bars_away(
        self, make_controller, monkeypatch
    ):
        controller, _backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller, delay="3s")

        rail.record.click()

        assert rail.state() == RecordRail.COUNTING
        assert not rail.isVisible()
        assert not controller.overlay.window.chooser.row.isVisible()
        numeral = controller.recording.countdown._numeral
        assert numeral.parentWidget() is controller.overlay.window
        local = controller.overlay.window.to_local_point(REGION.center())
        assert (numeral.geometry().center() - local.toPoint()).manhattanLength() <= 2

        assert numeral._seconds == 3
        controller.recording.countdown._timer.timeout.emit()

        assert numeral._seconds == 2

    def test_the_numeral_is_gone_before_the_recording_starts(
        self, make_controller, monkeypatch
    ):
        # It stands inside the region: left up, it was in the whole recording.
        controller, backend = _controller(make_controller, monkeypatch)
        _armed(controller, delay="3s").record.click()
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

    def test_escape_during_the_countdown_goes_back_to_the_rail(
        self, make_controller, monkeypatch
    ):
        controller, backend = _controller(make_controller, monkeypatch)
        rail = _committed(controller)
        controller.recording.state.armed = controller.recording.state.armed._replace(
            delay="3s"
        )
        rail.record.click()
        window = controller.overlay.window

        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert backend.start_calls == []
        assert controller.recording.countdown._timer is None
        assert controller.recording.countdown._numeral is None
        assert controller.recording.state.armed is not None
        assert rail.state() == RecordRail.READY and rail.isVisible()
        assert window.mode_badge.rect() is not None

    def test_closing_after_that_cancels_without_recording(
        self, make_controller, monkeypatch
    ):
        controller, backend = _controller(make_controller, monkeypatch)
        _committed(controller)
        path = controller.recording.state.armed.path

        controller.overlay.window.chooser.row.close_button.click()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        assert controller.recording.bar.widget is None
        # The reserved temp file goes with it -- the next crash sweep
        # could not tell an abandoned reservation from a recording that
        # was genuinely cut short.
        assert not Path(path).exists()

    def test_the_hotkey_abandons_a_countdown_for_a_new_snip_too(
        self, make_controller, monkeypatch
    ):
        controller, backend = _controller(make_controller, monkeypatch)
        _armed(controller, delay="3s").record.click()

        controller.start_capture()

        assert backend.start_calls == []
        assert controller.recording.state.armed is None
        assert controller.recording.countdown._timer is None
        assert controller.overlay.window is not None

    def test_dismissing_the_overlay_abandons_the_armed_recording(
        self, make_controller, monkeypatch
    ):
        # The overlay holds the region a recording is being set up around,
        # so Esc is the user saying they do not want this one.
        controller, backend = _controller(make_controller, monkeypatch)
        _armed(controller)

        controller.snips._on_dismissed()

        assert controller.recording.state.armed is None
        assert controller.recording.bar.widget is None
        assert backend.start_calls == []

    def test_a_second_start_press_does_not_stack_a_second_countdown(
        self, make_controller, monkeypatch
    ):
        controller, _backend = _controller(make_controller, monkeypatch)
        controller.recording.request(REGION, "3s")
        controller.recording.begin()
        first_timer = controller.recording.countdown._timer

        controller.recording.begin()

        assert controller.recording.countdown._timer is first_timer

    def test_a_full_screen_recording_has_a_rail_to_arm_and_no_bar_after(
        self, make_controller, monkeypatch
    ):
        controller, backend = _controller(make_controller, monkeypatch)

        rail = _armed(controller, rect=None)
        assert rail.isVisible()
        rail.record.click()

        # The moment it could film itself, there is nothing; the tray tooltip
        # carries elapsed time from here.
        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget is None
        assert controller.tray.qt.toolTip() == "00:00"


class TestTheRailPicksTheEnding:
    """The chevron beside Record says what Stop will do with this recording,
    and its menu changes that for this recording alone."""

    @pytest.fixture(autouse=True)
    def _no_real_ffmpeg(self, monkeypatch):
        monkeypatch.setattr(player, "system_ffmpeg", lambda: "/usr/bin/ffmpeg")

    def test_it_names_the_ending_the_chooser_handed_over(self, make_controller, monkeypatch):
        controller, _backend = _controller(make_controller, monkeypatch)

        rail = _armed(controller, REGION, "No delay", "save")

        assert rail.destination_arrow.tip_text == "When it stops: Save"

    def test_the_menu_offers_every_ending_and_calls_the_editor_edit(
        self, make_controller, monkeypatch
    ):
        controller, _backend = _controller(make_controller, monkeypatch)

        _armed(controller).destination_arrow.click()

        rows = controller.recording.menus.menu.rows
        assert list(rows) == [row[0] for row in tokens.RECORD_DESTINATIONS]
        assert rows["open"].label == "Edit"

    def test_choosing_an_ending_is_for_this_recording_only(
        self, make_controller, monkeypatch
    ):
        controller, backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller)
        stored = setup_desktop.load_recording_after()

        rail.destination_arrow.click()
        _pick(controller, "open")

        assert controller.recording.state.armed.after == "open"
        assert rail.destination_arrow.tip_text == "When it stops: Edit"
        assert setup_desktop.load_recording_after() == stored
        rail.record.click()
        assert controller.recording.state.active.after == "open"

    def test_a_second_press_on_the_arrow_closes_its_menu(self, make_controller, monkeypatch):
        controller, _backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller)

        rail.destination_arrow.click()
        rail.destination_arrow.click()

        assert not controller.overlay.window.popups.is_open

    def test_the_delay_shows_on_the_rail_and_is_remembered(
        self, make_controller, monkeypatch
    ):
        controller, _backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller)

        rail.delay.click()
        _pick(controller, "5s")

        assert controller.recording.state.armed.delay == "5s"
        assert rail.delay.badge == "5"
        assert rail.delay.tip_text == "Starts after 5s"
        again, _backend = _controller(make_controller, monkeypatch)
        assert _armed(again).delay.badge == "5"

    @pytest.fixture
    def _mouse_can_be_chosen(self, monkeypatch):
        # Not so on a Windows without the fast recorder.
        monkeypatch.setattr(platform.current, "records_cursor", lambda: True)

    @pytest.mark.usefixtures("_mouse_can_be_chosen")
    def test_the_mouse_switch_is_remembered_and_says_so(self, make_controller, monkeypatch):
        controller, backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller)
        assert (rail.mouse.label, rail.mouse.icon_name) == ("Mouse", "mouse")
        assert rail.mouse.tip_text == "Mouse is recorded"

        rail.mouse.click()

        assert rail.mouse.is_off and rail.mouse.icon_name == "mouseOff"
        assert rail.mouse.tip_text == "Mouse is not recorded"
        toast = controller.overlay.window.notices.toast
        assert toast.isVisible()
        assert "will not be recorded until you turn it back on" in toast._text_label.text()
        assert setup_desktop.load_recording_draw_cursor() is False
        assert controller.overlay.window.chooser.record_cursor is False
        rail.record.click()
        assert backend.options.draw_cursor is False

    @pytest.mark.usefixtures("_mouse_can_be_chosen")
    def test_a_mouse_left_out_can_be_recorded_again(self, make_controller, monkeypatch):
        setup_desktop.save_recording_draw_cursor(False)
        controller, backend = _controller(make_controller, monkeypatch)
        rail = _committed(controller)
        assert rail.mouse.is_off

        QTest.keyClick(controller.overlay.window, Qt.Key.Key_P)

        assert not rail.mouse.is_off
        assert setup_desktop.load_recording_draw_cursor() is True
        assert controller.overlay.window.chooser.record_cursor is True
        rail.record.click()
        assert backend.options.draw_cursor is True

    def test_where_there_is_no_choice_the_switch_says_why(self, make_controller, monkeypatch):
        monkeypatch.setattr(platform.current, "records_cursor", lambda: False)
        monkeypatch.setattr(
            platform.current, "cursor_toggle_unavailable_reason", lambda: "No say here"
        )
        controller, _backend = _controller(make_controller, monkeypatch)
        rail = _committed(controller)

        QTest.keyClick(controller.overlay.window, Qt.Key.Key_P)

        assert not rail.mouse.isEnabled() and rail.mouse.tip_text == "No say here"
        assert setup_desktop.load_recording_draw_cursor() is True


class TestTheRailFollowsTheRegion:
    def _below(self, controller, rail, region):
        local = controller.overlay.window.to_local_point(region.center())
        bottom = controller.overlay.window.to_local_point(region.bottomLeft()).y()
        assert rail.y() == round(bottom + style.Metric.RAIL_GAP)
        assert abs(rail.geometry().center().x() - local.x()) <= 1

    def test_it_sits_under_the_region(self, make_controller, monkeypatch):
        controller, _backend = _controller(make_controller, monkeypatch)

        self._below(controller, _armed(controller), REGION)

    def test_reframing_takes_it_along(self, make_controller, monkeypatch):
        controller, _backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller)
        moved = QRectF(250, 150, 400, 250)

        controller.recording.reframe(moved)

        self._below(controller, rail, moved)
        assert controller.recording.state.armed.rect == moved

    def test_a_region_filling_the_screen_has_it_inside(self, make_controller, monkeypatch):
        controller, _backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller)

        controller.recording.reframe(QRectF(0, 0, 800, 600))

        assert rail.side == "inside"
        assert controller.overlay.window.rect().contains(rail.geometry())

    def test_the_live_bar_sits_under_the_region(self, make_controller, monkeypatch):
        controller, _backend = _controller(make_controller, monkeypatch)

        _armed(controller).record.click()

        bar = controller.recording.bar.widget
        assert bar.geometry().top() == REGION.bottom() + tokens.FlowMetric.BAR_OFFSET_Y
        assert abs(bar.geometry().center().x() - REGION.center().x()) <= 1

    def test_recording_a_region_the_bar_cannot_clear_has_no_bar(
        self, make_controller, monkeypatch
    ):
        controller, backend = _controller(make_controller, monkeypatch)
        _armed(controller, rect=QRectF(0, 0, 800, 600))

        controller.recording.begin()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget is None


class TestRecordingWhereWindowsCannotBePlaced:
    """Wayland: a window of snipux's own lands wherever the compositor puts
    it -- measured on GNOME 46, the outline's strips cascaded across the
    recorded region. So once the overlay closes nothing of snipux's is on
    screen, unless the compositor can be asked to place it."""

    @pytest.fixture(autouse=True)
    def _wayland(self, monkeypatch):
        monkeypatch.setattr(platform.current, "places_windows", lambda: False)
        monkeypatch.setattr(
            platform.current, "show_recording_frame", lambda widgets: False
        )

    def _placeable(self, monkeypatch, place=lambda widget, point, size: True):
        monkeypatch.setattr(platform.current, "place_recording_controls", place)

    def test_recording_runs_with_nothing_of_snipuxs_on_screen(
        self, make_controller, monkeypatch
    ):
        controller, backend = _controller(make_controller, monkeypatch)
        rail = _armed(controller)
        reports = []
        monkeypatch.setattr(
            controller.notices, "say", lambda text, picture=None: reports.append(text)
        )

        rail.record.click()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget is None
        assert not controller.recording.chrome.region_frame.is_showing()
        assert any("tray" in r for r in reports)

    def test_hyprland_gets_live_controls(self, make_controller, monkeypatch):
        placements = []
        self._placeable(
            monkeypatch,
            lambda widget, point, size: placements.append((QPoint(point), QSize(size))) or True,
        )
        controller, backend = _controller(make_controller, monkeypatch)

        _armed(controller).record.click()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert placements[-1][0].y() >= 0
        assert placements[-1][1].height() > 0

    def test_hyprland_maps_live_controls_before_the_overlay_handoff(
        self, make_controller, monkeypatch
    ):
        overlay_visible_at_placement = []

        def place(widget, point, size):
            overlay_visible_at_placement.append(controller.overlay.window.isVisible())
            return True

        self._placeable(monkeypatch, place)
        controller, _backend = _controller(make_controller, monkeypatch)

        _armed(controller).record.click()

        assert overlay_visible_at_placement[0] is True
        assert controller.recording.bar.widget.isVisible()

    def test_hyprland_keeps_one_stable_boundary_while_recording(
        self, make_controller, monkeypatch
    ):
        frames = []
        self._placeable(monkeypatch)
        monkeypatch.setattr(
            platform.current, "uses_single_recording_frame_window", lambda: True
        )
        controller, backend = _controller(make_controller, monkeypatch)
        ours = controller.recording.chrome.region_frame

        def show(widgets):
            # This controller's outline only: a recording left armed by an
            # earlier test can still start on a slow runner.
            widgets = list(widgets)
            if widgets == ours.widgets():
                frames.append(widgets)
            return True

        monkeypatch.setattr(platform.current, "show_recording_frame", show)

        _armed(controller).record.click()

        assert len(backend.start_calls) == 1
        assert len(frames) == 1
        assert len(frames[0]) == 1
        assert all(edge._colour.alpha() > 0 for edge in frames[0])
        assert controller.recording.chrome.region_frame.is_showing()

    def test_hyprland_live_stop_reaches_the_backend(self, make_controller, monkeypatch):
        self._placeable(monkeypatch)
        controller, backend = _controller(make_controller, monkeypatch)

        _armed(controller).record.click()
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
        self._placeable(
            monkeypatch,
            lambda widget, point, size: placements.append(QPoint(point)) or True,
        )
        controller, backend = _controller(
            make_controller, monkeypatch, geometries=[left, right]
        )

        _armed(controller, rect=None).record.click()

        assert backend.start_calls[0][0] is None
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert placements[-1].x() >= right.left()

    def test_the_count_is_inside_the_overlay(self, make_controller, monkeypatch):
        controller, _backend = _controller(make_controller, monkeypatch)

        _armed(controller, delay="3s").record.click()

        numeral = controller.recording.countdown._numeral
        assert numeral.parentWidget() is controller.overlay.window


class TestSwitchingToAScreenshot:
    def test_the_recording_is_dropped_and_the_overlay_stays(
        self, make_controller, monkeypatch
    ):
        controller, backend = _controller(make_controller, monkeypatch)
        _committed(controller)
        window = controller.overlay.window
        reserved = controller.recording.state.armed.path

        window.chooser.row.stills.click()

        assert controller.recording.state.armed is None
        assert controller.recording.bar.widget is None
        assert not Path(reserved).exists()
        assert controller.overlay.window is window and window.isVisible()
        assert not window.bar.isHidden()
        assert backend.start_calls == []

    def test_and_back_to_a_recording(self, make_controller, monkeypatch):
        controller, _backend = _controller(make_controller, monkeypatch)
        _committed(controller)
        window = controller.overlay.window
        window.chooser.row.stills.click()

        window.chooser.row.record.click()

        assert controller.recording.state.armed is not None
        assert controller.recording.bar.rail is not None
