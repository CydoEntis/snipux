"""Binding the record shortcut beside the snip one, and what is said of it."""

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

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
from snipux.app import first_launch
from snipux.capture import BackendRegistry
from snipux.platform.windows import HotkeyEventFilter
from snipux.platform.windows.hotkey import HISTORY_HOTKEY_ID, RECORD_HOTKEY_ID


class TestTheRecordShortcutIsBoundWithTheSnipOne:
    def _tray_messages(self, monkeypatch):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        messages = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: messages.append(message),
        )
        return messages

    def test_saving_settings_rebinds_both_and_reports_once(
        self, make_controller, monkeypatch
    ):
        order = []
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: order.append("snip") or "Bound the snip shortcut.",
        )
        monkeypatch.setattr(
            platform.current,
            "bind_record_shortcut",
            lambda shortcut=None: order.append("record") or "Bound the record shortcut.",
        )
        messages = self._tray_messages(monkeypatch)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller._on_settings_saved()

        # The snip shortcut first: a clash is the record shortcut's to lose.
        assert order == ["snip", "record"]
        # One balloon. A second would replace the first before it was read.
        assert messages == ["Bound the snip shortcut.\nBound the record shortcut."]

    def test_a_platform_with_no_record_shortcut_still_reports_the_snip_one(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            platform.current, "bind_shortcut", lambda shortcut=None: "Bound the snip shortcut."
        )

        def unimplemented(shortcut=None):
            raise platform.UnimplementedPlatformError("macOS", "bind_record_shortcut")

        monkeypatch.setattr(platform.current, "bind_record_shortcut", unimplemented)
        messages = self._tray_messages(monkeypatch)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller._on_settings_saved()

        assert messages == ["Bound the snip shortcut."]

    def test_an_upgrade_does_not_bind_it(self, make_controller, monkeypatch):
        # A new global shortcut is something the user turns on -- by
        # saving Settings or running --setup -- not something an update
        # writes into their compositor config on the next launch.
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: False))
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/here/snipux")
        )
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/here/snipux"))
        )
        monkeypatch.setattr(setup_desktop, "load_integration_revision", lambda cd=None: 1)
        monkeypatch.setattr(
            setup_desktop, "save_integration_revision", lambda revision, cd=None: True
        )
        monkeypatch.setattr(platform.current, "install_editor_integration", lambda: 0)
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: pytest.fail("an upgrade re-bound the snip shortcut"),
        )
        monkeypatch.setattr(
            platform.current,
            "bind_record_shortcut",
            lambda shortcut=None: pytest.fail("an upgrade bound the record shortcut"),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()

    def test_the_first_launch_message_names_both_shortcuts(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)
        monkeypatch.setattr(platform.current, "shortcut_problem", None)
        monkeypatch.setattr(platform.current, "record_shortcut_problem", None)
        monkeypatch.setattr(
            platform.current, "install_desktop_integration", lambda **kwargs: 0
        )
        messages = self._tray_messages(monkeypatch)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()

        assert len(messages) == 1
        assert "Control+Alt+S starts a snip" in messages[0]
        assert "Control+Alt+R a recording" in messages[0]

    def test_the_first_launch_message_leaves_out_a_record_shortcut_that_is_off(
        self, make_controller, monkeypatch
    ):
        setup_desktop.save_record_shortcut(None)
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)
        monkeypatch.setattr(platform.current, "shortcut_problem", None)
        monkeypatch.setattr(platform.current, "record_shortcut_problem", None)
        monkeypatch.setattr(
            platform.current, "install_desktop_integration", lambda **kwargs: 0
        )
        messages = self._tray_messages(monkeypatch)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()

        assert len(messages) == 1
        assert "recording" not in messages[0]
        assert "Control+Alt+S starts a snip" in messages[0]

    def test_the_first_launch_message_does_not_offer_one_that_was_not_bound(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)
        monkeypatch.setattr(platform.current, "shortcut_problem", None)
        monkeypatch.setattr(platform.current, "record_shortcut_problem", None)

        def install(**kwargs):
            platform.current.record_shortcut_problem = "it is already taken"
            return 0

        monkeypatch.setattr(platform.current, "install_desktop_integration", install)
        messages = self._tray_messages(monkeypatch)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()

        assert len(messages) == 1
        assert "Control+Alt+S starts a snip" in messages[0]
        assert "a recording" not in messages[0] and "it is already taken" in messages[0]

    def test_an_upgrade_that_cannot_rebind_it_says_so(self, make_controller, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(first_launch, "integration_target", lambda: "/new/snipux")
        monkeypatch.setattr(setup_desktop, "load_integration_target", lambda cd=None: "/old")
        monkeypatch.setattr(platform.current, "shortcut_problem", None)
        monkeypatch.setattr(platform.current, "record_shortcut_problem", None)

        def install(**kwargs):
            platform.current.record_shortcut_problem = "gsettings not found"
            return 0

        monkeypatch.setattr(platform.current, "install_desktop_integration", install)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))

        controller.run_first_launch_setup()

        assert said == [
            "The record shortcut could not be pointed at this Snipux: gsettings not found"
        ]


class TestSavingSettings:
    """On a desktop whose shortcuts stay bound between runs: what is bound is
    left alone unless Save changed it, or it is not what it should be."""

    @pytest.fixture
    def saved(self, make_controller, monkeypatch):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: False))
        self.bound = []
        for name in ("bind_shortcut", "bind_record_shortcut"):
            monkeypatch.setattr(
                platform.current, name,
                lambda shortcut=None, name=name: self.bound.append(name) or "Bound.",
            )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        controller.open_settings()
        yield controller._on_settings_saved
        controller.settings.dialog.close()

    def test_a_save_that_changed_neither_binds_neither(self, saved):
        saved()

        assert self.bound == []

    def test_a_new_one_is_bound_and_the_snip_shortcut_left_alone(self, saved):
        setup_desktop.save_record_shortcut("Control+Alt+K")

        saved()

        assert self.bound == ["bind_record_shortcut"]

    def test_turning_it_off_takes_it_off(self, saved):
        setup_desktop.save_record_shortcut(None)

        saved()

        assert self.bound == ["bind_record_shortcut"]

    def test_one_an_upgrade_never_bound_is_bound_by_a_save_that_changed_nothing(
        self, saved, monkeypatch
    ):
        monkeypatch.setattr(platform.current, "holds_record_shortcut", lambda: False)

        saved()

        assert self.bound == ["bind_record_shortcut"]

    def test_once_it_is_off_there_is_nothing_more_to_do(self, saved, monkeypatch):
        monkeypatch.setattr(platform.current, "holds_record_shortcut", lambda: False)
        setup_desktop.save_record_shortcut(None)
        saved()
        self.bound.clear()

        saved()

        assert self.bound == []


class TestWindowsRecordHotkeyIntegration:
    """The second `RegisterHotKey`, through `install_hotkey_listener()`,
    with the real calls stubbed as `TestWindowsHotkeyIntegration` does.
    """

    def _install(self, make_controller, monkeypatch, *, record_message, registered):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(QApplication, "installNativeEventFilter", lambda self, f: None)
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: "Bound Control+Alt+S to start a snip.",
        )
        monkeypatch.setattr(
            type(platform.current), "registered_shortcut", "Control+Alt+S", raising=False
        )
        record_calls = []
        monkeypatch.setattr(
            platform.current,
            "bind_record_shortcut",
            lambda shortcut=None: record_calls.append(shortcut) or record_message,
        )
        monkeypatch.setattr(platform.current, "holds_record_shortcut", lambda: registered)
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        messages = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: messages.append(message),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        controller.install_hotkey_listener()
        return controller, record_calls, messages

    def test_it_is_registered_at_startup_and_a_routine_bind_says_nothing(
        self, make_controller, monkeypatch
    ):
        _controller, record_calls, messages = self._install(
            make_controller,
            monkeypatch,
            record_message="Bound Control+Alt+R to start a recording.",
            registered=True,
        )

        assert record_calls == [None]
        assert messages == []

    def test_a_clash_at_startup_is_reported(self, make_controller, monkeypatch):
        clash = (
            "Control+Alt+R is already in use by another application — "
            "Snipux cannot use it to start a recording."
        )
        _controller, _calls, messages = self._install(
            make_controller, monkeypatch, record_message=clash, registered=False
        )

        assert messages == [clash]

    def test_one_that_is_off_is_not_reported_as_a_failure(self, make_controller, monkeypatch):
        setup_desktop.save_record_shortcut(None)

        _controller, _calls, messages = self._install(
            make_controller,
            monkeypatch,
            record_message="The record shortcut is off.",
            registered=False,
        )

        assert messages == []

    def test_the_filter_is_given_every_callback(self, make_controller, monkeypatch):
        controller, _calls, _messages = self._install(
            make_controller,
            monkeypatch,
            record_message="Bound Control+Alt+R to start a recording.",
            registered=True,
        )

        # Bound methods compare equal when they are the same method of the
        # same object, which is all that is being asked.
        assert controller.shortcut.hotkey_filter._on_triggered == controller.start_capture
        heard = controller.shortcut.hotkey_filter._on_optional
        tools = [heard.pop(id_) for id_ in sorted(set(heard) - {RECORD_HOTKEY_ID, HISTORY_HOTKEY_ID})]
        assert [(tool.func, *tool.args) for tool in tools] == [
            (controller.use_tool, name) for name in ("text", "measure", "steps", "draw", "replay")
        ]
        assert heard == {
            RECORD_HOTKEY_ID: controller.start_recording_capture,
            HISTORY_HOTKEY_ID: controller.toggle_history,
        }

    def test_both_clashes_are_said_at_once(self, make_controller, monkeypatch):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(QApplication, "installNativeEventFilter", lambda self, f: None)
        monkeypatch.setattr(type(platform.current), "registered_shortcut", None, raising=False)
        monkeypatch.setattr(platform.current, "holds_record_shortcut", lambda: False)
        monkeypatch.setattr(platform.current, "bind_shortcut", lambda shortcut=None: "No snip.")
        monkeypatch.setattr(
            platform.current, "bind_record_shortcut", lambda shortcut=None: "No record."
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))

        controller.install_hotkey_listener()

        assert said == ["No snip.\nNo record."]
