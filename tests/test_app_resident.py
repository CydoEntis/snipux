import ctypes
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QRectF, SIGNAL
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from app_support import (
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
from conftest import disconnect_quit_time_unbind
from snipux import __version__, log, platform, setup_desktop
from snipux.app import crashlog, first_launch, resident
from snipux.app.controller import AppController
from snipux.app.crashlog import install_crash_log
from snipux.app.resident import ensure_qapplication, run_resident_app
from snipux.capture import BackendRegistry
from snipux.overlay import OverlayWindow
from snipux.platform.windows import hotkey as windows_hotkey
from snipux.platform.windows import HotkeyEventFilter


class TestCrashLog:
    """An exception escaping a Python override of a Qt virtual reaches
    `sys.excepthook` from the event loop -- which is how one missing provider
    method made Window mode fail with nothing to show for it. These pin that
    the crash log keeps the process alive, leaves something a user can find,
    and cannot flood the disk doing it.
    """

    @staticmethod
    def _raise_and_report(message):
        try:
            raise ValueError(message)
        except ValueError as error:
            sys.excepthook(type(error), error, error.__traceback__)

    def test_an_exception_in_a_qt_handler_is_logged_and_the_process_lives(
        self, tmp_path
    ):
        log = tmp_path / "crash.log"
        install_crash_log(lambda: log)

        class Exploding(QObject):
            def event(self, event):
                raise RuntimeError("raised inside a Qt handler")

        # Posted, not sent: sent from Python, PySide6 raises the error back
        # into the caller; from the event loop, where a handler really runs,
        # it goes to `sys.excepthook` and the loop carries on.
        exploding = Exploding()
        QCoreApplication.postEvent(exploding, QEvent(QEvent.Type.User))
        QCoreApplication.processEvents()

        text = log.read_text()
        assert "RuntimeError: raised inside a Qt handler" in text
        assert f"snipux {__version__}" in text

    def test_the_same_traceback_is_written_once(self, tmp_path):
        # The crash this exists for raised on every mouse move.
        log = tmp_path / "crash.log"
        install_crash_log(lambda: log)
        try:
            raise ValueError("every mouse move")
        except ValueError as error:
            for _ in range(50):
                sys.excepthook(type(error), error, error.__traceback__)

        assert log.read_text().count("ValueError: every mouse move") == 1

    def test_a_log_past_the_limit_keeps_only_whole_recent_entries(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(crashlog, "_CRASH_LOG_LIMIT_BYTES", 4000)
        log = tmp_path / "crash.log"
        install_crash_log(lambda: log)

        for n in range(100):
            self._raise_and_report(f"distinct failure {n}")

        text = log.read_text()
        assert "distinct failure 99" in text
        assert "distinct failure 0\n" not in text
        assert text.startswith("--- ")
        assert len(text.encode()) < 8000

    def test_a_log_that_cannot_be_written_does_not_raise(self, tmp_path):
        not_a_directory = tmp_path / "in-the-way"
        not_a_directory.write_text("")
        install_crash_log(lambda: not_a_directory / "crash.log")

        self._raise_and_report("nowhere to write this")

    def test_the_user_is_told_once_per_distinct_failure(self, tmp_path):
        # Logged and nothing else, a snip that failed to open looked like a
        # hotkey that had stopped working.
        told = []
        install_crash_log(lambda: tmp_path / "crash.log", notify=told.append)

        for _ in range(3):
            self._raise_and_report("the overlay would not open")

        assert len(told) == 1
        assert "the overlay would not open" in told[0]
        assert "crash.log" in told[0]

    def test_an_error_whose_message_changes_is_announced_once(self, tmp_path):
        # A paint error carrying a position would otherwise be a balloon on
        # every frame.
        told = []
        install_crash_log(lambda: tmp_path / "crash.log", notify=told.append)

        for n in range(5):
            self._raise_and_report(f"bad point ({n}, {n})")

        assert len(told) == 1

    def test_a_second_failure_of_the_same_type_elsewhere_is_announced(self, tmp_path):
        # Days into a session the second AttributeError is rarely the first
        # one again; keyed on the type alone it was logged and never shown.
        told = []
        install_crash_log(lambda: tmp_path / "crash.log", notify=told.append)

        self._raise_and_report("the overlay would not open")
        try:
            raise ValueError("the recording would not start")
        except ValueError as error:
            sys.excepthook(type(error), error, error.__traceback__)

        assert len(told) == 2
        assert "the recording would not start" in told[1]

    def test_a_tray_already_gone_does_not_raise_from_the_hook(self, tmp_path):
        def gone(_message):
            raise RuntimeError("wrapped C/C++ object has been deleted")

        install_crash_log(lambda: tmp_path / "crash.log", notify=gone)

        self._raise_and_report("while quitting")

    def test_becoming_resident_installs_it(self, monkeypatch):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        installed = []
        monkeypatch.setattr(
            resident, "install_crash_log", lambda **_kwargs: installed.append(True)
        )
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)

        try:
            run_resident_app(
                registry=BackendRegistry(),
                transport=FakeTransport(make_transport_state()),
            )

            assert installed == [True]
        finally:
            created[0].tray.qt.hide()


class TestRunResidentApp:
    """Exercises `run_resident_app()` itself, not just the two pieces it
    wires together — per REVIEW.md, `AppController`/`Transport` being
    individually tested above doesn't cover run_resident_app's own
    branching (try_claim() -> forward-and-return, vs. construct
    AppController and run the event loop). A flipped `not`, or an
    AppController built unconditionally, would pass every other test in
    this file.

    `QApplication.exec` is monkeypatched rather than genuinely entered:
    this file's `qapp` fixture shares one real QApplication across the
    whole module, so actually blocking in `.exec()` here would hang
    every test that runs after this one instead of failing this one.
    """

    def test_a_second_launch_asks_for_settings_not_a_snip(self, monkeypatch):
        # Proves the forwarding branch never reaches app.exec(): if it did
        # -- e.g. the try_claim() check inverted, or AppController built
        # regardless of the result -- this raises instead of silently
        # passing.
        def _must_not_be_called(self):
            raise AssertionError("app.exec() must not run when forwarding to an existing instance")

        monkeypatch.setattr(QApplication, "exec", _must_not_be_called)

        state = make_transport_state()
        state["claimed"] = True  # simulates a resident instance already running
        transport = FakeTransport(state)

        result = run_resident_app(registry=BackendRegistry(), transport=transport)

        assert result == 0
        assert state["forwarded_settings_requests"] == 1
        assert state["forwarded_requests"] == 0  # opening the app is not a snip
        # Nothing ever registered a listener: no AppController was built.
        assert state["primary_on_request"] is None

    def test_becomes_primary_and_runs_the_event_loop(self, monkeypatch):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)

        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)

        state = make_transport_state()
        transport = FakeTransport(state)

        try:
            result = run_resident_app(registry=BackendRegistry(), transport=transport)

            assert result == 0
            assert len(created) == 1
            # transport.listen() only happens inside AppController.__init__,
            # so this confirms the primary path actually constructed one
            # rather than just returning app.exec()'s value by coincidence.
            assert state["primary_on_request"] is not None
        finally:
            created[0].tray.qt.hide()

    def test_running_resident_for_the_first_time_runs_first_launch_setup(self, monkeypatch):
        # AC: "the first launch installs the desktop integration and binds
        # the shortcut without the user running --setup" -- proving
        # _become_resident() actually reaches run_first_launch_setup(), the
        # same way it already proves install_hotkey_listener() is reached
        # for the process that really becomes resident.
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)

        calls = []
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

            def run_first_launch_setup(self):
                calls.append(True)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)

        state = make_transport_state()
        transport = FakeTransport(state)

        try:
            result = run_resident_app(registry=BackendRegistry(), transport=transport)

            assert result == 0
            assert calls == [True]
        finally:
            created[0].tray.qt.hide()

    def test_running_resident_calls_ensure_stable_install(self, monkeypatch):
        # SNX-103: proves _become_resident() reaches
        # platform.current.ensure_stable_install() -- unlike
        # run_first_launch_setup() just above, this has to run on *every*
        # launch that becomes resident, not just the first, so a newer
        # portable download run over an already-set-up older install
        # still relocates itself rather than the record above staying
        # silent forever after the first launch.
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)

        calls = []
        monkeypatch.setattr(
            platform.current, "ensure_stable_install", lambda: calls.append(True) or None
        )

        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)

        state = make_transport_state()
        transport = FakeTransport(state)

        try:
            result = run_resident_app(registry=BackendRegistry(), transport=transport)

            assert result == 0
            assert calls == [True]
        finally:
            created[0].tray.qt.hide()


    def test_an_update_is_confirmed_from_the_event_loop_not_before_it(
        self, monkeypatch
    ):
        # Reaching the loop is what says the new version started; the one
        # before it is only dropped then.
        calls = []
        seen = []

        def run_the_loop(_self):
            seen.append(list(calls))
            QApplication.processEvents()
            return 0

        monkeypatch.setattr(QApplication, "exec", run_the_loop)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

            # On this one only: another test's launch may still have its own
            # queued on the application they share.
            def confirm_update(self):
                calls.append(True)

            def warm_first_snip(self):
                pass

        monkeypatch.setattr(resident, "AppController", TrackingAppController)

        try:
            run_resident_app(
                registry=BackendRegistry(), transport=FakeTransport(make_transport_state())
            )

            assert seen == [[]] and calls == [True]
        finally:
            created[0].tray.qt.hide()


class TestTheQuitTimeUnbindDoesNotOutliveItsTest:
    """`install_hotkey_listener()` leaves `unbind_shortcut` connected to the
    one `QApplication` every test shares. conftest takes it off again after
    each test; without that, the next test to quit the application ran the
    real unbind -- which on a Hyprland desk rewrote the developer's own
    bindings.

    Counted, not emitted: Qt's web engine closes down on this signal, and a
    test that used it in the same process would take the run down.
    """

    def test_a_later_quit_does_not_run_it(self, make_controller, monkeypatch):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(QApplication, "installNativeEventFilter", lambda self, f: None)
        monkeypatch.setattr(platform.current, "bind_shortcut", lambda shortcut=None: "")
        monkeypatch.setattr(
            type(platform.current), "registered_shortcut", "Control+Alt+S", raising=False
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        def waiting():
            return QApplication.instance().receivers(SIGNAL("aboutToQuit()"))

        disconnect_quit_time_unbind()
        controller.install_hotkey_listener()
        listening = waiting()

        disconnect_quit_time_unbind()   # what conftest does after every test
        undone = waiting()
        disconnect_quit_time_unbind()

        assert undone < listening, "the listener connects it; that is what must be undone"
        assert waiting() == undone, "nothing of it may be left"


class TestWindowsHotkeyIntegration:
    """SNX-91: the resident app registers a global hotkey on Windows and
    starts a capture when it fires, even while another application has
    focus, and Settings' Save button re-registers it without a restart.

    Exercised through `AppController.install_hotkey_listener()` (what
    `app`'s `_become_resident()` calls once the process is actually
    resident, not `AppController.__init__` -- see that method's own
    docstring) with `platform.current`'s real `RegisterHotKey` calls
    mocked out, the same way `TestWindowsPlatform` (test_platform.py) keeps
    the suite from grabbing a real system-wide hotkey on whatever machine
    runs it. `HotkeyEventFilter.is_available()` is forced rather than relied
    on, so this coverage holds regardless of which OS actually runs pytest.
    """

    def test_is_a_no_op_when_unavailable(self, make_controller, monkeypatch):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: False))
        install_calls = []
        monkeypatch.setattr(
            QApplication, "installNativeEventFilter", lambda self, f: install_calls.append(f)
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.install_hotkey_listener()

        assert controller.shortcut.hotkey_filter is None
        assert install_calls == []

    def test_installs_a_filter_and_registers_the_default_shortcut(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        install_calls = []
        monkeypatch.setattr(
            QApplication, "installNativeEventFilter", lambda self, f: install_calls.append(f)
        )
        bind_calls = []
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: bind_calls.append(shortcut)
            or "Bound Control+Alt+S to start a snip.",
        )
        monkeypatch.setattr(
            type(platform.current), "registered_shortcut", "Control+Alt+S", raising=False
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.install_hotkey_listener()

        assert isinstance(controller.shortcut.hotkey_filter, HotkeyEventFilter)
        assert install_calls == [controller.shortcut.hotkey_filter]
        # No shortcut passed explicitly -- bind_shortcut()'s own default
        # (fall back to setup_desktop.load_shortcut(), Control+Alt+S the
        # first time) must reach it untouched, the same contract
        # LinuxPlatform.bind_shortcut() already has.
        assert bind_calls == [None]

    def test_a_clash_at_startup_is_reported_through_the_tray_by_name(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        monkeypatch.setattr(QApplication, "installNativeEventFilter", lambda self, f: None)
        clash_message = (
            "Control+Alt+S is already in use by another application — "
            "snipux cannot use it too."
        )
        monkeypatch.setattr(
            platform.current, "bind_shortcut", lambda shortcut=None: clash_message
        )
        monkeypatch.setattr(type(platform.current), "registered_shortcut", None, raising=False)
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.install_hotkey_listener()

        assert calls == [clash_message]

    def test_a_successful_bind_at_startup_is_not_reported(
        self, make_controller, monkeypatch
    ):
        # A clash is the failure this AC is about; a routine successful
        # bind at every startup is not worth a balloon every time -- see
        # TestSnipFlag's own tray-message assertions, which this would
        # otherwise silently inflate.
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
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.install_hotkey_listener()

        assert calls == []

    def test_pressing_the_hotkey_starts_a_capture(self, make_controller, monkeypatch):
        # AC: the hotkey works while another application has focus -- there
        # is no window/focus concept anywhere in reaching start_capture()
        # this way, which is the whole point of a WM_HOTKEY thread message
        # rather than a window event.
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
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        controller.install_hotkey_listener()
        msg = windows_hotkey._MSG(message=windows_hotkey._WM_HOTKEY)

        controller.shortcut.hotkey_filter.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg))

        assert isinstance(controller.overlay.window, OverlayWindow)

    def test_settings_saved_rebinds_through_the_platform_seam_on_windows(
        self, make_controller, monkeypatch
    ):
        # AC: changing the shortcut re-registers it without restarting the
        # app -- via platform.current.bind_shortcut(), not the Linux-only
        # setup_desktop.bind_gnome_shortcut() path _on_settings_saved()
        # otherwise takes.
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: True))
        bind_calls = []
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: bind_calls.append(shortcut)
            or "Bound Control+Alt+X to start a snip.",
        )
        gnome_calls = []
        monkeypatch.setattr(
            setup_desktop,
            "bind_gnome_shortcut",
            lambda *a, **k: gnome_calls.append(a) or "unused",
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller._on_settings_saved()

        assert bind_calls == [None]
        assert gnome_calls == []

    def test_settings_saved_rebinds_through_the_platform_seam_on_linux(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: False))
        bind_calls = []
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: bind_calls.append(shortcut)
            or "Bound Control+Alt+S in Hyprland.",
        )
        monkeypatch.setattr(
            setup_desktop,
            "bind_gnome_shortcut",
            lambda *a, **k: pytest.fail("Settings bypassed the platform seam"),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller._on_settings_saved()

        assert bind_calls == [None]


    @pytest.mark.parametrize("reports", ["Bound Control+Alt+S.", "Note: could not bind."])
    def test_settings_saved_leaves_an_unchanged_shortcut_alone(
        self, make_controller, monkeypatch, reports
    ):
        # Rebinding on every Save put back a shortcut changed since in
        # GNOME's own settings. One that failed to take is tried again.
        monkeypatch.setattr(HotkeyEventFilter, "is_available", staticmethod(lambda: False))
        bound = []
        monkeypatch.setattr(
            platform.current, "bind_shortcut", lambda shortcut=None: bound.append(1) or reports
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        controller.open_settings()

        controller._on_settings_saved()
        assert bound == []

        setup_desktop.save_shortcut("Control+Alt+K")
        controller._on_settings_saved()
        controller._on_settings_saved()
        controller.settings.dialog.close()
        controller.open_settings()
        controller._on_settings_saved()

        assert len(bound) == (1 if reports.startswith("Bound") else 3)
        controller.settings.dialog.close()


class TestRunFirstLaunchSetup:
    """SNX-95: `AppController.run_first_launch_setup()` is what lets a bare
    `snipux` launch install desktop integration and bind the shortcut
    without anyone having to know to run `--setup` first. Exercised
    directly on a constructed controller here -- `_become_resident()`'s own
    call to it is covered separately, in TestRunResidentApp, the same split
    `install_hotkey_listener()` already has between this file's
    TestWindowsHotkeyIntegration and TestRunResidentApp.
    """

    def test_skips_and_touches_nothing_once_already_recorded_complete(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)

        def install_must_not_be_called(**kwargs):
            raise AssertionError(
                "install_desktop_integration() must not run once already recorded complete"
            )

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", install_must_not_be_called
        )

        def save_must_not_be_called(enabled, cd=None):
            raise AssertionError(
                "save_setup_complete() must not rewrite an already-complete record"
            )

        monkeypatch.setattr(setup_desktop, "save_setup_complete", save_must_not_be_called)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        report_calls = []
        monkeypatch.setattr(controller.notices, "say", lambda message: report_calls.append(message))

        controller.run_first_launch_setup()  # must not raise

        assert report_calls == []

    def test_a_shortcut_that_was_not_bound_is_not_announced(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)

        monkeypatch.setattr(platform.current, "shortcut_problem", None)

        def install(**kwargs):
            platform.current.shortcut_problem = "it is already taken"
            return 0

        monkeypatch.setattr(platform.current, "install_desktop_integration", install)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))

        controller.run_first_launch_setup()

        assert len(said) == 1
        assert "it is already taken" in said[0] and "starts a snip" not in said[0]

    def test_a_setup_that_failed_is_not_announced_as_done(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)
        monkeypatch.setattr(platform.current, "shortcut_problem", None)
        monkeypatch.setattr(
            platform.current, "install_desktop_integration", lambda **kwargs: 1
        )
        targets = []
        monkeypatch.setattr(setup_desktop, "save_integration_target", targets.append)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))

        controller.run_first_launch_setup()

        assert len(said) == 1 and "could not" in said[0] and "starts a snip" not in said[0]
        assert targets == []

    def test_an_upgrade_that_cannot_rebind_the_shortcut_says_so(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            first_launch, "integration_target", lambda: "/new/snipux"
        )
        monkeypatch.setattr(setup_desktop, "load_integration_target", lambda cd=None: "/old")
        monkeypatch.setattr(platform.current, "shortcut_problem", None)

        def install(**kwargs):
            platform.current.shortcut_problem = "gsettings not found"
            return 0

        monkeypatch.setattr(platform.current, "install_desktop_integration", install)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))

        controller.run_first_launch_setup()

        assert len(said) == 1 and "gsettings not found" in said[0]

        # Said already, as Windows does before this runs: not twice.
        controller.run_first_launch_setup()
        assert len(said) == 1

    def test_installs_desktop_integration_and_records_completion_on_first_run(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)
        install_calls = []
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: install_calls.append(kwargs) or 0,
        )
        save_calls = []
        monkeypatch.setattr(
            setup_desktop,
            "save_setup_complete",
            lambda enabled, cd=None: save_calls.append(enabled) or True,
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        recorded = []
        monkeypatch.setattr(
            setup_desktop,
            "save_integration_target",
            lambda target, cd=None: recorded.append(target) or True,
        )
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/opt/snipux")
        )

        controller.run_first_launch_setup()

        assert install_calls == [{}]
        assert save_calls == [True]
        # Recorded alongside "setup ran", so a later launch of a *different*
        # build can tell that the entries are no longer its own.
        assert recorded == [str(Path("/opt/snipux"))]

    def test_reports_what_it_set_up_and_how_to_change_it(self, make_controller, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)
        monkeypatch.setattr(platform.current, "install_desktop_integration", lambda **kwargs: 0)
        monkeypatch.setattr(setup_desktop, "save_setup_complete", lambda enabled, cd=None: True)
        monkeypatch.setattr(setup_desktop, "load_shortcut", lambda cd=None: "Control+Alt+S")
        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()

        # Reported exactly once, and names both halves of the AC: what got
        # set up (the shortcut) and how to change it (Settings).
        assert len(calls) == 1
        assert "Control+Alt+S" in calls[0]
        assert "Settings" in calls[0]

    def test_an_unimplemented_platform_is_reported_and_does_not_stop_the_app(
        self, make_controller, monkeypatch
    ):
        # AC: "a step that cannot run reports why and does not stop the app
        # from starting" -- macOS (SNX-85) has nothing behind the seam yet,
        # and any future platform in the same state must behave the same
        # way: reported, not fatal.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: False)

        def raise_unimplemented(**kwargs):
            raise platform.UnimplementedPlatformError("macOS", "install_desktop_integration")

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", raise_unimplemented
        )
        save_calls = []
        monkeypatch.setattr(
            setup_desktop,
            "save_setup_complete",
            lambda enabled, cd=None: save_calls.append(enabled) or True,
        )
        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append(message),
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()  # must not raise

        assert len(calls) == 1
        assert "macOS" in calls[0]
        # Recorded anyway, so a future launch doesn't re-attempt (and
        # re-report) this on every single startup -- see
        # run_first_launch_setup()'s own docstring.
        assert save_calls == [True]

    def test_repoints_the_entries_when_they_name_a_different_build(
        self, make_controller, monkeypatch
    ):
        # The bug: installing the Windows installer over a pip install (or
        # the .deb over a pipx one) leaves the Start Menu and autostart
        # entries naming the *old* binary, which is still on disk and still
        # runs -- so the next login silently brings back the version the
        # user just replaced. Setup has run, so the "already complete"
        # record alone can never notice.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/old/snipux"))
        )
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/new/snipux")
        )
        install_calls = []
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: install_calls.append(kwargs) or 0,
        )
        recorded = []
        monkeypatch.setattr(
            setup_desktop,
            "save_integration_target",
            lambda target, cd=None: recorded.append(target) or True,
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))
        report_calls = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: report_calls.append(text))

        controller.run_first_launch_setup()

        assert install_calls == [{}]
        assert recorded == [str(Path("/new/snipux"))]
        # Silent: the user installed a version and got it. Nothing to say.
        assert report_calls == []

    def test_repoints_entries_written_before_the_target_was_ever_recorded(
        self, make_controller, monkeypatch
    ):
        # Everyone upgrading from a build that predates this record has an
        # empty one, and no way to know whether their entries are stale --
        # so they get the one rewrite that makes them right, once.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(setup_desktop, "load_integration_target", lambda cd=None: "")
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/new/snipux")
        )
        install_calls = []
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: install_calls.append(kwargs) or 0,
        )
        monkeypatch.setattr(
            setup_desktop, "save_integration_target", lambda target, cd=None: True
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()

        assert install_calls == [{}]

    def test_leaves_the_entries_alone_when_they_already_name_this_build(
        self, make_controller, monkeypatch
    ):
        # The overwhelmingly common launch. Rewriting shortcuts and icons on
        # every startup would be work nobody asked for, on the path that
        # decides how fast snipux is there after login.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/here/snipux")
        )
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/here/snipux"))
        )

        def install_must_not_be_called(**kwargs):
            raise AssertionError("install_desktop_integration() must not re-run for the same build")

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", install_must_not_be_called
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()  # must not raise

    def test_adds_only_the_editors_entries_after_an_upgrade(self, make_controller, monkeypatch):
        # An upgrade from a snipux without the editors' launcher entries:
        # same build path, older revision. Those entries arrive once, on
        # the first launch, with nobody having to run --setup again -- and
        # nothing else is rewritten, so a shortcut rebound in GNOME or an
        # autostart entry the user deleted stays the way they left it.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/here/snipux")
        )
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/here/snipux"))
        )
        monkeypatch.setattr(setup_desktop, "load_integration_revision", lambda cd=None: 1)
        def full_setup_must_not_run(**kwargs):
            raise AssertionError("a revision-only upgrade must not redo the shortcut or autostart")

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", full_setup_must_not_run
        )
        editor_calls = []
        monkeypatch.setattr(
            platform.current,
            "install_editor_integration",
            lambda: editor_calls.append(True) or 0,
        )
        revisions = []
        monkeypatch.setattr(
            setup_desktop,
            "save_integration_revision",
            lambda revision, cd=None: revisions.append(revision) or True,
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()

        assert editor_calls == [True]
        assert revisions == [setup_desktop.INTEGRATION_REVISION]

    def test_a_failed_editor_setup_is_tried_again_next_launch(self, make_controller, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/here/snipux")
        )
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/here/snipux"))
        )
        monkeypatch.setattr(setup_desktop, "load_integration_revision", lambda cd=None: 1)
        monkeypatch.setattr(platform.current, "install_editor_integration", lambda: 1)

        def must_not_record(revision, cd=None):
            raise AssertionError("a failed setup must not be recorded as done")

        monkeypatch.setattr(setup_desktop, "save_integration_revision", must_not_record)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()  # must not raise

    def test_a_build_that_cannot_locate_itself_repoints_nothing(
        self, make_controller, monkeypatch
    ):
        # `find_console_script()` returning None means we cannot say where
        # this build lives -- which is not evidence that the entries are
        # wrong, and rewriting them with a guess would be worse than the
        # stale entry it is trying to fix.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(setup_desktop, "find_console_script", lambda name="snipux": None)
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/old/snipux"))
        )

        def install_must_not_be_called(**kwargs):
            raise AssertionError("install_desktop_integration() must not run on a guess")

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", install_must_not_be_called
        )
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()  # must not raise

    def test_an_unimplemented_platform_repoints_nothing_and_does_not_stop_the_app(
        self, make_controller, monkeypatch
    ):
        # macOS (SNX-85) never wrote an entry to re-point, and a stale
        # record must not turn that into a crash on the resident launch --
        # the same "a step that cannot run does not stop the app" rule the
        # first-run branch above already follows.
        monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)
        monkeypatch.setattr(
            setup_desktop, "find_console_script", lambda name="snipux": Path("/new/snipux")
        )
        monkeypatch.setattr(
            setup_desktop, "load_integration_target", lambda cd=None: str(Path("/old/snipux"))
        )

        def raise_unimplemented(**kwargs):
            raise platform.UnimplementedPlatformError("macOS", "install_desktop_integration")

        monkeypatch.setattr(
            platform.current, "install_desktop_integration", raise_unimplemented
        )

        def save_must_not_be_called(target, cd=None):
            raise AssertionError("nothing was re-pointed, so there is nothing to record")

        monkeypatch.setattr(setup_desktop, "save_integration_target", save_must_not_be_called)
        controller = make_controller(BackendRegistry(), FakeTransport(make_transport_state()))

        controller.run_first_launch_setup()  # must not raise


class TestQApplicationLifetime:
    """The QApplication must exist -- and stay alive -- before a transport
    claims its socket.

    QLocalServer's socket notifier binds to the thread's event dispatcher at
    construction. With no live QApplication there is no dispatcher, and
    building one afterwards orphans the notifier rather than adopting it:
    newConnection never fires again, so a resident accepts no forwarded
    requests and `snipux --snip` -- the keyboard shortcut's only caller --
    does nothing at all, silently, for the life of the process.
    """

    def test_the_qapplication_is_held_beyond_the_callers_scope(self):
        # The original bug was subtler than the ordering: _ensure_qapplication
        # built one and returned it, run_resident_app discarded the return
        # value, and PySide6 collected it before try_claim() ran -- the same
        # foot-gun this file documents for parentless widgets.
        returned = ensure_qapplication()

        assert resident._QAPPLICATION is returned
        assert QApplication.instance() is returned

    def test_it_survives_a_garbage_collection_between_use_sites(self):
        import gc

        ensure_qapplication()
        gc.collect()

        assert QApplication.instance() is not None

    def test_it_reuses_an_existing_instance(self):
        first = ensure_qapplication()
        second = ensure_qapplication()

        assert first is second
