"""The tour from the app's side: when it opens by itself, what opens it, and
which shortcuts it is told about."""

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app_support import (
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_controller,
    make_transport_state,
    qapp,
)
from snipux import platform, setup_desktop
from snipux.app import first_launch, resident, tour as app_tour
from snipux.app.controller import AppController
from snipux.app.resident import run_resident_app
from snipux.capture import BackendRegistry
from snipux.config import startup
from snipux.tour import RECENTS, RECORD, SNIP, TEXT


@pytest.fixture(autouse=True)
def _every_shortcut_took(monkeypatch):
    monkeypatch.setattr(platform.current, "shortcut_problem", None)
    monkeypatch.setattr(platform.current, "record_shortcut_problem", None)
    monkeypatch.setattr(platform.current, "history_shortcut_problem", None)
    monkeypatch.setattr(platform.current, "tool_shortcut_problems", {})


@pytest.fixture
def controller(make_controller):
    return make_controller(BackendRegistry(), FakeTransport(make_transport_state()))


def _a_first_launch(monkeypatch):
    """Nothing has run yet, and setting up works -- with the real record of
    it, in this test's own config."""
    monkeypatch.setattr(setup_desktop, "load_setup_complete", startup.load_setup_complete)
    monkeypatch.setattr(platform.current, "install_desktop_integration", lambda **kw: 0)


class TestShownOnceOnTheFirstLaunch:
    def test_the_first_launch_says_so_and_remembers_it(self, monkeypatch):
        _a_first_launch(monkeypatch)

        assert first_launch.set_up_once(lambda said: None) is True
        assert first_launch.set_up_once(lambda said: None) is False
        assert startup.load_setup_complete() is True

    def test_a_launch_after_an_update_is_not_a_first_one(self):
        # What every launch after the first finds: setup ran long ago.
        assert first_launch.set_up_once(lambda said: None) is False

    def _resident(self, monkeypatch, first: bool) -> list:
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        shown, created = [], []

        class Tracking(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

            def run_first_launch_setup(self):
                return first

            def show_tour_after_first_launch(self):
                shown.append(True)

        monkeypatch.setattr(resident, "AppController", Tracking)
        try:
            run_resident_app(
                registry=BackendRegistry(), transport=FakeTransport(make_transport_state())
            )
        finally:
            created[0].tray.qt.hide()
        return shown

    def test_the_resident_shows_it_on_the_first_launch(self, monkeypatch):
        assert self._resident(monkeypatch, first=True) == [True]

    def test_the_resident_does_not_show_it_on_any_later_one(self, monkeypatch):
        assert self._resident(monkeypatch, first=False) == []

    def test_a_controller_alone_never_opens_it(self, controller, monkeypatch):
        # What a test builds runs first-launch setup without the resident
        # around it: no window may pop up in its way.
        _a_first_launch(monkeypatch)

        assert controller.run_first_launch_setup() is True
        QTest.qWait(10)
        assert controller.tour.window is None

    def test_it_opens_a_moment_after_the_first_launch(self, controller, monkeypatch):
        monkeypatch.setattr(app_tour, "_FIRST_LAUNCH_MS", 0)

        controller.show_tour_after_first_launch()
        QTest.qWait(20)

        assert controller.tour.window is not None
        assert controller.tour.window.isVisible()

    def test_it_waits_for_a_snip_already_on_screen(self, controller, monkeypatch):
        busy = [True]
        monkeypatch.setattr(app_tour, "_FIRST_LAUNCH_MS", 0)
        monkeypatch.setattr(app_tour, "_BUSY_RETRY_MS", 0)
        monkeypatch.setattr(controller.tour, "_is_busy", lambda: busy[0])

        controller.show_tour_after_first_launch()
        QTest.qWait(20)
        assert controller.tour.window is None

        busy[0] = False
        QTest.qWait(20)
        assert controller.tour.window.isVisible()


class TestOpenedWhenAsked:
    def test_the_tray_row_opens_it(self, controller):
        assert controller.menu.tour_action.text() == "How to use Snipux"

        controller.menu.tour_action.trigger()

        assert controller.tour.window.isVisible()
        assert controller.tour.window.index == 0

    def test_settings_opens_it(self, controller):
        controller.open_settings()
        row = controller.settings.dialog.pages["help"].tour_row
        assert not row.isHidden()
        button = row.control

        button.click()

        assert controller.tour.window.isVisible()
        controller.settings.dialog.close()

    def test_asking_again_raises_the_one_open(self, controller):
        controller.show_tour()
        first = controller.tour.window
        first.next_page()

        controller.show_tour()

        assert controller.tour.window is first
        assert first.index == 1

    def test_asking_after_it_closed_starts_over(self, controller):
        controller.show_tour()
        controller.tour.window.next_page()
        controller.tour.window.close()

        controller.show_tour()

        assert controller.tour.window.index == 0

    def test_an_update_restart_closes_it_with_the_other_windows(self, controller):
        controller.show_tour()

        assert controller.tour.window in controller._ordinary_windows()


class TestTheShortcutsItNames:
    def test_the_defaults(self):
        assert app_tour.bound_shortcuts() == {
            SNIP: "Control+Alt+S",
            RECORD: "Control+Alt+R",
            RECENTS: "Control+Alt+H",
            TEXT: "Control+Alt+C",
        }

    def test_a_changed_one(self):
        setup_desktop.save_shortcut("Control+Shift+X")
        setup_desktop.save_history_shortcut("Control+Shift+F9")

        bound = app_tour.bound_shortcuts()

        assert bound[SNIP] == "Control+Shift+X"
        assert bound[RECENTS] == "Control+Shift+F9"

    def test_one_turned_off(self):
        setup_desktop.save_record_shortcut(None)
        setup_desktop.save_text_shortcut(None)

        bound = app_tour.bound_shortcuts()

        assert bound[RECORD] is None
        assert bound[TEXT] is None

    def test_one_the_desktop_would_not_take(self, monkeypatch):
        monkeypatch.setattr(platform.current, "history_shortcut_problem", "Taken by Files.")
        monkeypatch.setattr(
            platform.current, "tool_shortcut_problems", {setup_desktop.TEXT: "Taken."}
        )

        bound = app_tour.bound_shortcuts()

        assert bound[RECENTS] is None
        assert bound[TEXT] is None
        assert bound[SNIP] == "Control+Alt+S"

    def test_the_window_shows_what_is_bound_now(self, controller):
        setup_desktop.save_shortcut("Control+Shift+4")
        setup_desktop.save_record_shortcut(None)

        controller.show_tour()
        snip, record = controller.tour.window.pages[:2]

        assert snip.keys == ("Ctrl", "Shift", "4")
        assert "Ctrl+Shift+4" in snip.text
        assert record.keys == ()
        assert "tray menu" in record.text
