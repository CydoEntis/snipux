import re

import pytest
from PySide6.QtCore import QRectF, QSize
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
from snipux import log, platform, report, setup_desktop
from snipux.app import resident
from snipux.app.commands import main
from snipux.app.controller import AppController
from snipux.app.tray import artwork
from snipux.app.tray.artwork import load_app_icon
from snipux.app.tray.clicks import TrayClicks
from snipux.capture import BackendRegistry
from snipux.overlay import OverlayWindow
from snipux.settings import SettingsDialog


class TestLoadAppIcon:
    """SNX-81: `AppController._build_icon`'s old drawn-placeholder `QIcon`
    is now `load_app_icon()`, loading the vendored `design/logo/
    snipux-<size>.png` files instead.
    """

    def test_uses_the_vendored_artwork(self):
        icon = load_app_icon()

        assert not icon.isNull()

    def test_every_vendored_logo_size_is_added(self):
        # Exercises the real, checked-in assets (not a synthetic fixture)
        # so a corrupt or renamed logo size fails a test instead of only
        # surfacing as a blurry tray icon at runtime.
        expected_sizes = set()
        for path in artwork._LOGO_DIR.glob("snipux-*.png"):
            match = re.fullmatch(r"snipux-(\d+)\.png", path.name)
            if match:
                size = int(match.group(1))
                expected_sizes.add(QSize(size, size))
        assert expected_sizes, "expected at least one vendored logo size"

        icon = load_app_icon()

        assert set(icon.availableSizes()) == expected_sizes

    def test_falls_back_to_a_placeholder_when_the_logo_directory_is_missing(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(artwork, "_LOGO_DIR", tmp_path / "no-such-dir")

        icon = load_app_icon()  # must not raise

        assert not icon.isNull()

    def test_falls_back_to_a_placeholder_when_every_vendored_file_is_corrupt(
        self, monkeypatch, tmp_path
    ):
        (tmp_path / "snipux-32.png").write_bytes(b"not a real png")
        monkeypatch.setattr(artwork, "_LOGO_DIR", tmp_path)

        icon = load_app_icon()  # must not raise

        assert not icon.isNull()


class TestClickingTheTrayIcon:
    """Nothing listened to the icon itself before, so clicking it did
    nothing -- and the menu's Settings item is a right-click plus a click
    away. One click opens the history panel; two open Settings."""

    def _clicks(self):
        opened = []
        clicks = TrayClicks()
        clicks.doubleClicked.connect(lambda: opened.append("settings"))
        clicks.clicked.connect(lambda: opened.append("history"))
        return clicks, opened

    def _wait_out_double_click(self):
        QTest.qWait(QGuiApplication.styleHints().mouseDoubleClickInterval() + 50)

    def test_a_click_opens_history_once_it_is_not_a_double_click(self):
        clicks, opened = self._clicks()

        clicks.on_activated(QSystemTrayIcon.ActivationReason.Trigger)
        assert opened == []
        self._wait_out_double_click()

        assert opened == ["history"]

    def test_a_double_click_opens_settings_and_not_history(self):
        # How Windows reports it: Trigger for the first click, then
        # DoubleClick.
        clicks, opened = self._clicks()

        clicks.on_activated(QSystemTrayIcon.ActivationReason.Trigger)
        clicks.on_activated(QSystemTrayIcon.ActivationReason.DoubleClick)
        self._wait_out_double_click()

        assert opened == ["settings"]

    @pytest.mark.parametrize("reason", [
        QSystemTrayIcon.ActivationReason.Context,       # the right-click menu
        QSystemTrayIcon.ActivationReason.MiddleClick,   # paste, on X11
        QSystemTrayIcon.ActivationReason.Unknown,
    ])
    def test_other_gestures_are_left_alone(self, reason):
        clicks, opened = self._clicks()

        clicks.on_activated(reason)

        assert opened == []

    def test_the_real_tray_icon_is_wired_to_it(self, monkeypatch):
        # The connection itself, which testing the handler alone would miss.
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])

        try:
            main(["--settings"], registry=registry, transport=FakeTransport(make_transport_state()))
            controller = created[0]
            controller.settings.dialog.close()
            controller.settings.dialog = None

            controller.tray.qt.activated.emit(QSystemTrayIcon.ActivationReason.DoubleClick)

            assert isinstance(controller.settings.dialog, SettingsDialog)
        finally:
            if created and created[0].settings.dialog is not None:
                created[0].settings.dialog.close()
            if created:
                created[0].tray.qt.hide()


class TestATrayThatArrivesLate:
    """Started at login, Snipux is running before the panel that hosts
    tray icons. It asked once, got no, and stayed without an icon, a menu
    or a notification for the whole session."""

    def _controller(self, make_controller, monkeypatch, available):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: available[0])
        )
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )

    def test_the_icon_appears_once_there_is_somewhere_to_put_it(
        self, make_controller, monkeypatch, capsys
    ):
        available = [False]
        controller = self._controller(make_controller, monkeypatch, available)
        shown = []
        monkeypatch.setattr(controller.tray.qt, "show", lambda: shown.append(True))
        said = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: said.append(args)
        )

        controller.tray._look_for_the_tray()

        assert shown == []
        assert controller.tray._watch.isActive()

        available[0] = True
        controller.tray._look_for_the_tray()

        assert shown == [True]
        assert controller.tray.available is True
        assert not controller.tray._watch.isActive()
        capsys.readouterr()
        controller.notices.say("Copied to clipboard")
        assert [args[1] for args in said] == ["Copied to clipboard"]
        assert "Copied" not in capsys.readouterr().out

    def test_nothing_is_watched_when_the_tray_was_there_from_the_start(
        self, make_controller, monkeypatch
    ):
        controller = self._controller(make_controller, monkeypatch, [True])

        assert not hasattr(controller.tray, "_watch")


class TestAppControllerTrayMenu:
    def test_tray_menu_offers_snip_settings_and_quit(self, make_controller):
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        # The old per-mode items are gone: OverlayWindow's own
        # capture-mode popover is what picks Region/Window/Full screen/
        # Browser once the overlay is open, per the ticket.
        assert controller.menu.snip_action.text() == "Snip"
        assert controller.menu.quit_action.text() == "Quit"
        # Settings sits between them: it is the second thing anyone opens a
        # tray menu for, and it must not be below Quit. Discard recording
        # (recording.md ticket 9) sits after it, disabled until a
        # recording is actually active -- see TestAppControllerDiscard.
        # "Check for updates" sits directly above Quit: it is the least
        # frequent thing in this menu and the only one that is not about
        # the snip in front of you, so it belongs at the bottom -- but
        # above Quit, which stays last. The editor sits under Snip,
        # set off from Settings and below by a separator (the "" row).
        assert [action.text() for action in controller.tray.qt.contextMenu().actions()] == [
            "Snip",
            "Copy text from the screen",
            "Measure the screen",
            "Record steps",
            "Draw on screen",
            "Show recents",
            "Open editor",
            "",
            "Settings...",
            "Discard recording",
            "Check for updates",
            "Show the tour",
            "Report a problem...",
            "Quit",
        ]

    def test_report_a_problem_opens_a_prefilled_issue(self, make_controller, monkeypatch):
        opened = []
        monkeypatch.setattr(
            report.QDesktopServices, "openUrl",
            lambda url: not opened.append(bytes(url.toEncoded()).decode()),
        )
        monkeypatch.setattr(report, "environment", lambda: "ENVIRONMENT")
        # A controller built with no tray has already noted that in
        # snipux.log, so there is a log to be asked about.
        monkeypatch.setattr(report, "ask_to_include_log", lambda: False)
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        controller.menu.report_action.trigger()

        assert opened == [report.issue_url("ENVIRONMENT")]

    def test_settings_report_a_problem_opens_the_same_issue(self, make_controller, monkeypatch):
        opened = []
        monkeypatch.setattr(
            report.QDesktopServices, "openUrl",
            lambda url: not opened.append(bytes(url.toEncoded()).decode()),
        )
        monkeypatch.setattr(report, "environment", lambda: "ENVIRONMENT")
        # A controller built with no tray has already noted that in
        # snipux.log, so there is a log to be asked about.
        monkeypatch.setattr(report, "ask_to_include_log", lambda: False)
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )
        controller.open_settings()

        try:
            controller.settings.dialog.sidebar.report_button.click()
        finally:
            controller.settings.dialog.close()

        assert opened == [report.issue_url("ENVIRONMENT")]

    def test_discard_action_starts_disabled(self, make_controller):
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        assert controller.menu.discard_action.isEnabled() is False

    def test_snip_action_starts_a_capture(self, make_controller):
        # Asserts on the real effect of triggering the action, not on
        # whether start_capture() was called via a monkeypatched instance
        # attribute: the action's `triggered` signal is connected at
        # __init__ time, so replacing `controller.start_capture` afterwards
        # would never be seen by an already-connected slot.
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.menu.snip_action.trigger()

        assert isinstance(controller.overlay.window, OverlayWindow)

    def test_quit_action_does_not_raise_with_no_running_event_loop(self, make_controller):
        # No test in this file ever calls .exec(), so QApplication.quit()
        # here is a harmless no-op rather than a process exit — this needs
        # no mocking to keep pytest alive, per PLAN.md.
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        controller.menu.quit_action.trigger()


class TestReportingWithNoTray:
    """Stock GNOME shows no tray icon, so nothing hung off one is seen."""

    def _make(self, make_controller, monkeypatch, *, tray, notifies=True):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: tray)
        )
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )
        shown, sent, noted = [], [], []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args: shown.append(args[:2])
        )
        monkeypatch.setattr(
            platform.current,
            "notify",
            lambda title, message: sent.append((title, message)) or notifies,
        )
        monkeypatch.setattr(log, "note", lambda line, **kwargs: noted.append(line))
        return controller, shown, sent, noted

    def test_a_failed_snip_is_a_desktop_notification_and_is_logged(
        self, make_controller, monkeypatch
    ):
        controller, shown, sent, noted = self._make(make_controller, monkeypatch, tray=False)

        controller.start_capture()

        assert shown == []
        assert [title for title, _message in sent] == ["Snip failed"]
        assert noted[-1].startswith("Snip failed: ")

    @pytest.mark.parametrize("say", ["say", "warn"])
    def test_every_other_report_goes_the_same_way(self, make_controller, monkeypatch, say):
        controller, _shown, sent, _noted = self._make(make_controller, monkeypatch, tray=False)

        getattr(controller.notices, say)("something happened")

        assert sent == [("Snipux", "something happened")]

    def test_with_nowhere_to_show_it_it_is_logged(self, make_controller, monkeypatch):
        controller, _shown, _sent, noted = self._make(
            make_controller, monkeypatch, tray=False, notifies=False
        )

        controller.notices.say("something happened")

        assert noted[-1] == "something happened"

    def test_a_tray_icon_keeps_its_own_balloon(self, make_controller, monkeypatch):
        controller, shown, sent, _noted = self._make(make_controller, monkeypatch, tray=True)

        controller.notices.warn("something happened")

        assert shown == [("Snipux", "something happened")]
        assert sent == []


class TestTheTrayToggles:
    def _make(self, make_controller, monkeypatch, *, host=True, **toggles):
        setup_desktop.save_tray_toggles(toggles)
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: host)
        )
        return make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

    def test_the_icon_is_not_shown_when_turned_off(self, make_controller, monkeypatch):
        controller = self._make(make_controller, monkeypatch, tray=False)

        assert not controller.tray.qt.isVisible()

    def test_a_tray_that_turns_up_later_does_not_show_it_either(
        self, make_controller, monkeypatch
    ):
        controller = self._make(make_controller, monkeypatch, host=False, tray=False)
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )

        controller.tray._look_for_the_tray()

        assert not controller.tray.qt.isVisible()

    def test_saving_settings_applies_it_at_once(self, make_controller, monkeypatch):
        controller = self._make(make_controller, monkeypatch)
        controller.shortcut.bound = setup_desktop.load_shortcut()
        assert controller.tray.qt.isVisible()

        setup_desktop.save_tray_toggles({"tray": False})
        controller._on_settings_saved()
        assert not controller.tray.qt.isVisible()

        setup_desktop.save_tray_toggles({"tray": True})
        controller._on_settings_saved()
        assert controller.tray.qt.isVisible()

    def test_a_hidden_icon_shows_no_balloon_where_the_desktop_notifies(
        self, make_controller, monkeypatch
    ):
        controller = self._make(make_controller, monkeypatch, tray=False)
        sent = []
        monkeypatch.setattr(
            platform.current, "notify", lambda *args: sent.append(args) or True
        )

        controller.notices.warn("something happened")

        assert sent == [("Snipux", "something happened")]
        assert not controller.tray.qt.isVisible()

    def test_where_it_does_not_the_icon_is_up_for_the_balloon_only(
        self, make_controller, monkeypatch
    ):
        controller = self._make(make_controller, monkeypatch, tray=False)
        shown = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args: shown.append(args)
        )

        controller.notices.warn("something happened")
        assert shown and controller.tray.qt.isVisible()

        controller.tray._balloon_timer.timeout.emit()
        assert not controller.tray.qt.isVisible()

    def test_recent_saves_can_be_left_out_of_the_menu(
        self, make_controller, monkeypatch, tmp_path
    ):
        path = tmp_path / "snip.png"
        path.write_bytes(b"x")
        setup_desktop.add_recent_capture(path)
        controller = self._make(make_controller, monkeypatch, recent=False)
        rows = lambda: [action.text() for action in controller.menu.qt.actions()]  # noqa: E731
        assert "Recent saves" not in rows()
        # Out of the menu, not forgotten.
        assert setup_desktop.load_recent_captures() == [path]

        setup_desktop.save_tray_toggles({"recent": True})
        controller.shortcut.bound = setup_desktop.load_shortcut()
        controller._on_settings_saved()
        assert "Recent saves" in rows()


class TestAppControllerTrayEditor:
    """Open editor: the window a fresh snip or recording opens in, with
    nothing needing to be taken first."""

    def _make(self, make_controller):
        return make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

    def test_it_opens_the_editor_window(self, make_controller):
        controller = self._make(make_controller)

        controller.menu.editor_action.trigger()

        assert controller.editors.window.isVisible()
        assert controller.editors.window.pages == []

    def test_a_second_click_raises_the_one_already_open(self, make_controller):
        controller = self._make(make_controller)
        controller.menu.editor_action.trigger()
        first = controller.editors.window

        controller.menu.editor_action.trigger()

        assert controller.editors.window is first


class TestAppControllerIcon:
    """SNX-81: the tray icon and the application's window icon are both
    the vendored `design/logo/` artwork now, not a drawn placeholder.
    """

    def test_tray_icon_is_the_vendored_artwork_not_a_drawn_placeholder(
        self, make_controller
    ):
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        # The old placeholder was a single 32x32 solid-colour QPixmap --
        # more than one available size only happens once real multi-size
        # artwork has been loaded.
        assert len(controller.tray.qt.icon().availableSizes()) > 1

    def test_sets_the_applications_window_icon_from_the_same_artwork(
        self, make_controller
    ):
        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        window_icon = QApplication.instance().windowIcon()
        assert not window_icon.isNull()
        assert window_icon.cacheKey() == controller.tray.qt.icon().cacheKey()

    def test_tray_still_starts_when_the_artwork_cannot_be_loaded(
        self, make_controller, monkeypatch, tmp_path
    ):
        # AC: a broken/missing icon must not stop the tray -- and the whole
        # resident process -- from starting.
        monkeypatch.setattr(artwork, "_LOGO_DIR", tmp_path / "no-such-dir")

        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        assert not controller.tray.qt.icon().isNull()
        assert controller.menu.snip_action.text() == "Snip"


class TestNoSystemTray:
    """SNX-54: `QSystemTrayIcon.isSystemTrayAvailable()` is what decides
    whether the tray icon is actually shown -- exercised here by faking
    both outcomes directly (per the ticket's own acceptance criterion),
    rather than depending on whatever the machine running the suite
    happens to report. That matters in practice too: under the offscreen
    platform this whole file runs under, it reports False, which is why
    the tray-reporting tests above force it True instead of relying on the
    ambient value.
    """

    def test_tray_icon_is_shown_when_a_tray_is_available(self, make_controller, monkeypatch):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )

        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        assert controller.tray.qt.isVisible() is True

    def test_tray_icon_is_not_shown_when_no_tray_is_available(self, make_controller, monkeypatch):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )

        controller = make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        assert controller.tray.qt.isVisible() is False

    def test_prints_once_on_stdout_when_no_tray_is_available(
        self, make_controller, monkeypatch, capsys
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )

        make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        out = capsys.readouterr().out
        assert out.count("No system tray") == 1
        # Must actually say how to quit, not just that there's no icon --
        # with the tray's own Quit menu item invisible, this is the only
        # place that answer is ever given to the user.
        assert "quit" in out.lower()

    def test_says_nothing_when_a_tray_is_available(self, make_controller, monkeypatch, capsys):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )

        make_controller(
            BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
        )

        out = capsys.readouterr().out
        assert "No system tray" not in out

    def test_app_still_responds_to_a_snip_request_with_no_tray_available(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )

        controller.start_capture()

        assert isinstance(controller.overlay.window, OverlayWindow)

    def test_capture_failure_is_still_reported_on_stdout_with_no_tray_available(
        self, make_controller, monkeypatch, capsys
    ):
        # AC: "a capture failure is still reported to the user when there
        # is no tray to show a balloon message in" -- showMessage() has
        # nowhere to appear on an icon that was never shown, so this must
        # not silently swallow the failure instead.
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        registry = BackendRegistry([FailingCaptureBackend()])
        controller = make_controller(
            registry,
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 200, 200)],
        )
        capsys.readouterr()  # discard the "no tray available" notice from __init__
        show_message_calls = []
        monkeypatch.setattr(
            controller.tray.qt,
            "showMessage",
            lambda *args, **kwargs: show_message_calls.append(args),
        )

        controller.start_capture()

        out = capsys.readouterr().out
        assert "failing" in out
        assert "capture failed" in out
        assert show_message_calls == []
