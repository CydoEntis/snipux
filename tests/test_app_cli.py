import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from app_support import (
    FailingCaptureBackend,
    FakeBackend,
    FakeCaptureBackend,
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    close_editor,
    make_capture_frame,
    make_controller,
    make_transport_state,
    qapp,
)
from snipux import platform
from snipux.app import commands, resident
from snipux.app.commands import main
from snipux.app.controller import AppController
from snipux.app.transport import Delivery
from snipux.capture import BackendRegistry
from snipux.editor import EditorWindow
from snipux.overlay import OverlayWindow
from snipux.player import PlayerWindow
from snipux.recording import RecorderRegistry
from snipux.settings import SettingsDialog


def test_list_backends_reports_name_availability_and_reason(capsys):
    registry = BackendRegistry(
        [
            FakeBackend("qt-native", True),
            FakeBackend("grim", False, reason="not on Wayland"),
        ]
    )

    exit_code = main(["--list-backends"], registry=registry, recorder_registry=RecorderRegistry())

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "qt-native" in out
    assert "available" in out
    assert "grim" in out
    assert "not on Wayland" in out


def test_list_backends_reports_recording_backends_too(capsys):
    # --list-backends used to answer only for capture, so there was no way
    # to ask the tool whether it could record at all on this machine --
    # the one question worth asking on a platform where exactly one
    # recording backend exists and it is the whole feature.
    registry = BackendRegistry([FakeBackend("win32-gdi", True)])
    recorder_registry = RecorderRegistry(
        [
            FakeBackend("qt-native", True),
            FakeBackend("gnome-screencast", False, reason="not on GNOME"),
        ]
    )

    exit_code = main(
        ["--list-backends"], registry=registry, recorder_registry=recorder_registry
    )

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "capture backends:" in out
    assert "win32-gdi" in out
    assert "recording backends:" in out
    assert "gnome-screencast" in out
    assert "not on GNOME" in out


def test_list_backends_says_so_when_nothing_can_record(capsys):
    # The empty-recording-registry case is the one a user on non-GNOME
    # Linux actually hits, and it must not print a bare heading with
    # nothing under it.
    exit_code = main(
        ["--list-backends"],
        registry=BackendRegistry([FakeBackend("grim", True)]),
        recorder_registry=RecorderRegistry(),
    )

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "recording backends:" in out
    assert "no backends registered" in out


def test_list_backends_on_empty_registry_reports_none_registered(capsys):
    registry = BackendRegistry()

    # An empty recorder registry too: left out, `main` builds the real one,
    # and on a GNOME desk that probes the live session bus's screencast.
    exit_code = main(["--list-backends"], registry=registry, recorder_registry=RecorderRegistry())

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "no backends registered" in out


def test_no_arguments_prints_usage_mentioning_list_backends(capsys):
    registry = BackendRegistry()

    exit_code = main([], registry=registry)

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "--list-backends" in out


def test_main_does_not_require_a_display():
    # Guards against snipux.app accidentally importing something that
    # needs a live QApplication at import time; run under
    # QT_QPA_PLATFORM=offscreen like the rest of the suite.
    exit_code = main(
        ["--list-backends"], registry=BackendRegistry(), recorder_registry=RecorderRegistry()
    )
    assert exit_code == 0


class TestSnipFlag:
    def test_forwards_to_an_already_running_instance(self):
        state = make_transport_state()
        state["claimed"] = True  # simulates a resident instance already running

        exit_code = main(["--snip"], transport=FakeTransport(state))

        assert exit_code == 0
        assert state["forwarded_requests"] == 1

    def test_starts_a_resident_instance_and_shows_the_overlay_when_nothing_is_running(
        self, monkeypatch
    ):
        # Per SNX-53: install.sh binds this flag to a GNOME keybinding, and
        # nothing else ever starts a resident instance (no autostart entry),
        # so refusing here left the key dead on a fresh install and dead
        # again after every reboot -- the flag itself must now become the
        # resident instance instead of just erroring out.
        #
        # QApplication.exec is monkeypatched for the same reason
        # TestRunResidentApp's tests do: this file's qapp fixture shares one
        # real QApplication across the whole module, so actually blocking
        # in .exec() here would hang every test that runs after this one.
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        state = make_transport_state()  # fresh: nothing resident yet

        try:
            exit_code = main(
                ["--snip"], registry=registry, transport=FakeTransport(state)
            )

            assert exit_code == 0
            assert state["forwarded_requests"] == 0
            assert len(created) == 1
            # It stayed resident rather than a one-shot: a listener is now
            # registered, so the *next* press is forwarded to it rather than
            # this whole dance repeating and racing a second instance.
            assert state["primary_on_request"] is not None
            # And the overlay opened immediately -- the whole point of
            # pressing the key -- rather than only reaching an idle tray
            # icon that a Snip request would still have to be forwarded to.
            assert isinstance(created[0].overlay.window, OverlayWindow)
        finally:
            if created and created[0].overlay.window is not None:
                created[0].overlay.window.close()
            if created:
                created[0].tray.qt.hide()

    def test_reports_a_failed_capture_through_the_tray_rather_than_exiting_silently(
        self, monkeypatch
    ):
        # AC: "--snip still reports a real failure to capture rather than
        # exiting silently" -- becoming resident must not turn a genuine
        # capture failure into something indistinguishable from the key
        # doing nothing.
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        # Forces the "tray exists" branch regardless of the machine running
        # the tests (see the equivalent note on
        # test_failed_capture_reports_it_through_the_tray_icon above); the
        # no-tray fallback for this same failure path is covered separately
        # by TestNoSystemTray (test_app_tray.py).
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        # This goes through main() -> _become_resident(), which really
        # calls install_hotkey_listener() -- a genuine RegisterHotKey
        # against the OS on Windows. Left unmocked, that call's own success
        # or failure (e.g. "already in use by another application" if a
        # real Snipux -- or a previous, still-registered test run -- holds
        # the key) shows up as a second, unrelated tray message and makes
        # this test's outcome depend on what else is running on the
        # machine. Stubbing bind_shortcut() to a routine success (see
        # TestInstallHotkeyListener's own tests for this same pattern)
        # keeps this test about the capture-failure message alone.
        monkeypatch.setattr(
            platform.current,
            "bind_shortcut",
            lambda shortcut=None: "Bound Control+Alt+S to start a snip.",
        )
        monkeypatch.setattr(
            type(platform.current), "registered_shortcut", "Control+Alt+S", raising=False
        )
        calls = []
        monkeypatch.setattr(
            QSystemTrayIcon,
            "showMessage",
            lambda self, title, message, *a, **k: calls.append((title, message)),
        )
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FailingCaptureBackend()])
        state = make_transport_state()  # fresh: nothing resident yet

        try:
            exit_code = main(
                ["--snip"], registry=registry, transport=FakeTransport(state)
            )

            assert exit_code == 0
            assert len(calls) == 1
            assert "capture failed" in calls[0][1]
            assert created[0].overlay.window is None
        finally:
            if created:
                created[0].tray.qt.hide()

    def test_mutually_exclusive_with_list_backends(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--snip", "--list-backends"])

        assert excinfo.value.code != 0


class TestSettingsFlag:
    """SNX-78: `--settings` follows the same forward-or-become-resident
    shape `TestSnipFlag` above already covers for `--snip`, and for the
    same reason -- it is the way in on a machine with no tray icon to
    click "Settings..." on (stock GNOME without the AppIndicator
    extension).
    """

    def test_forwards_to_an_already_running_instance(self):
        state = make_transport_state()
        state["claimed"] = True  # simulates a resident instance already running

        exit_code = main(["--settings"], transport=FakeTransport(state))

        assert exit_code == 0
        assert state["forwarded_settings_requests"] == 1
        # The *settings* request forwarded, never a snip -- a machine with
        # no tray asking to configure snipux must not also take a capture.
        assert state["forwarded_requests"] == 0

    def test_starts_a_resident_instance_and_opens_settings_when_nothing_is_running(
        self, monkeypatch
    ):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        state = make_transport_state()  # fresh: nothing resident yet

        try:
            exit_code = main(
                ["--settings"], registry=registry, transport=FakeTransport(state)
            )

            assert exit_code == 0
            assert state["forwarded_settings_requests"] == 0
            assert len(created) == 1
            # Stayed resident, same as --snip's own equivalent test -- the
            # *next* --settings (or --snip) is forwarded to it rather than
            # this whole dance repeating and racing a second instance.
            assert state["primary_on_settings_request"] is not None
            # And Settings opened immediately, the whole point of running
            # the flag, rather than only reaching an idle tray a Settings
            # request would still have to be forwarded to.
            assert isinstance(created[0].settings.dialog, SettingsDialog)
            # No overlay: --settings must not also start a capture.
            assert created[0].overlay.window is None
        finally:
            if created and created[0].settings.dialog is not None:
                created[0].settings.dialog.close()
            if created:
                created[0].tray.qt.hide()

    def test_mutually_exclusive_with_snip(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--settings", "--snip"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_list_backends(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--settings", "--list-backends"])

        assert excinfo.value.code != 0


class TestEditorFlags:
    """`--editor`, and the two flags it replaced: the editor window opened
    on its own, from an app launcher, following the forward-or-become-resident
    shape `--settings` does.
    """

    @pytest.mark.parametrize(
        "flag,editor",
        [("--editor", "image"), ("--image-editor", "image"), ("--video-editor", "video")],
    )
    def test_forwards_to_an_already_running_instance(self, flag, editor):
        state = make_transport_state()
        state["claimed"] = True

        assert main([flag], transport=FakeTransport(state)) == 0
        assert state["forwarded_editor_requests"] == [editor]
        assert state["forwarded_open_paths"] == []

    def test_with_a_file_it_opens_the_file_by_its_type(self, tmp_path):
        state = make_transport_state()
        state["claimed"] = True
        target = tmp_path / "clip.mp4"
        target.write_bytes(b"")

        assert main(["--image-editor", str(target)], transport=FakeTransport(state)) == 0
        assert state["forwarded_open_paths"] == [target]
        assert state["forwarded_editor_requests"] == []

    def test_with_a_missing_file_it_says_so(self, tmp_path, capsys):
        state = make_transport_state()
        state["claimed"] = True

        assert main(["--video-editor", str(tmp_path / "gone.mp4")], transport=FakeTransport(state)) == 1
        assert state["forwarded_open_paths"] == []
        assert "gone.mp4 does not exist" in capsys.readouterr().err

    @pytest.mark.parametrize("flag", ["--editor", "--image-editor", "--video-editor"])
    def test_starts_a_resident_instance_showing_the_empty_editor(self, monkeypatch, flag):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        state = make_transport_state()

        try:
            assert main([flag], registry=registry, transport=FakeTransport(state)) == 0
            assert created[0].editors.window.isVisible()
            assert created[0].editors.window.pages == []
            assert state["primary_on_editor_request"] is not None
            assert created[0].overlay.window is None
        finally:
            if created:
                close_editor(created[0])
                created[0].tray.qt.hide()

    def test_the_two_editors_are_mutually_exclusive(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--image-editor", "--video-editor"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_snip(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--video-editor", "--snip"])

        assert excinfo.value.code != 0


class TestAResidentFromBeforeTheEditors:
    """An upgrade can leave the old resident running, and it ignores the
    editors' requests. Without an ack, the editor opens in this process
    instead, and the user is told to restart Snipux."""

    @pytest.fixture
    def opened_here(self, monkeypatch):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        monkeypatch.setattr(QApplication, "setQuitOnLastWindowClosed", lambda self, on: None)
        shown = []
        monkeypatch.setattr(EditorWindow, "show", lambda self: shown.append(self))
        yield shown
        for window in shown:
            window.close()

    @pytest.mark.parametrize("flag", ["--editor", "--image-editor", "--video-editor"])
    def test_an_unacknowledged_editor_opens_here(self, opened_here, capsys, flag):
        state = make_transport_state()
        state["claimed"] = True
        state["acknowledges"] = Delivery.IGNORED

        assert main([flag], transport=FakeTransport(state)) == 0
        assert [window.pages for window in opened_here] == [[]]
        assert "Quit Snipux from the tray and start it again" in capsys.readouterr().err

    def test_an_unacknowledged_recording_opens_here_in_the_player(
        self, opened_here, tmp_path
    ):
        state = make_transport_state()
        state["claimed"] = True
        state["acknowledges"] = Delivery.IGNORED
        target = tmp_path / "clip.webm"
        target.write_bytes(b"")

        assert main([str(target)], transport=FakeTransport(state)) == 0
        [window] = opened_here
        [page] = window.pages
        assert isinstance(page, PlayerWindow)
        assert page.path == target

    def test_a_busy_resident_gets_no_second_editor(self, opened_here, capsys):
        # It has the request, and acts on it once its event loop is free.
        state = make_transport_state()
        state["claimed"] = True
        state["acknowledges"] = Delivery.NO_ANSWER

        assert main(["--image-editor"], transport=FakeTransport(state)) == 0
        assert opened_here == []
        assert state["forwarded_editor_requests"] == ["image"]
        assert "busy" in capsys.readouterr().err

    def test_an_unreachable_resident_opens_here_without_blaming_its_version(
        self, opened_here, capsys
    ):
        state = make_transport_state()
        state["claimed"] = True
        state["acknowledges"] = Delivery.UNREACHABLE

        assert main(["--video-editor"], transport=FakeTransport(state)) == 0
        assert len(opened_here) == 1
        err = capsys.readouterr().err
        assert "could not reach" in err
        assert "older version" not in err

    def test_an_acknowledged_request_opens_nothing_here(self, opened_here):
        state = make_transport_state()
        state["claimed"] = True

        assert main(["--image-editor"], transport=FakeTransport(state)) == 0
        assert opened_here == []


class TestHistoryAndQuitFlags:
    """The tray menu's two jobs nothing else could do, for a desktop that
    shows no tray."""

    def test_quit_asks_the_running_one_to_stop(self):
        state = make_transport_state()
        state["claimed"] = True
        asked = []
        state["primary_on_quit_request"] = lambda: asked.append("quit")

        assert main(["--quit"], transport=FakeTransport(state)) == 0
        assert asked == ["quit"]

    def test_quit_with_none_running_starts_none(self, monkeypatch, capsys):
        monkeypatch.setattr(
            commands, "become_resident", lambda *a, **k: pytest.fail("started a resident to quit")
        )
        state = make_transport_state()

        assert main(["--quit"], transport=FakeTransport(state)) == 0
        assert state["claimed"] is False
        assert "not running" in capsys.readouterr().out

    @pytest.mark.parametrize("flag", ["--quit", "--history"])
    def test_an_older_resident_is_named_rather_than_silently_ignored(self, flag, capsys):
        state = make_transport_state()
        state["claimed"] = True
        state["acknowledges"] = Delivery.IGNORED

        assert main([flag], transport=FakeTransport(state)) == 1
        assert "older version" in capsys.readouterr().err

    def test_history_is_shown_by_the_running_one(self):
        state = make_transport_state()
        state["claimed"] = True
        asked = []
        state["primary_on_history_request"] = lambda: asked.append("history")

        assert main(["--history"], transport=FakeTransport(state)) == 0
        assert asked == ["history"]

    def test_history_starts_one_showing_it_when_none_runs(self, monkeypatch):
        started = []
        monkeypatch.setattr(
            commands, "become_resident", lambda *a, **kwargs: started.append(kwargs) or 0
        )

        assert main(
            ["--history"], registry=BackendRegistry(), transport=FakeTransport(make_transport_state())
        ) == 0
        assert started == [{"open_history_immediately": True}]

    def test_the_resident_listens_for_both(self, make_controller):
        state = make_transport_state()
        controller = make_controller(BackendRegistry(), FakeTransport(state))

        assert state["primary_on_history_request"] == controller.toggle_history
        assert state["primary_on_quit_request"] == controller.quit


class TestOpenPathArgument:
    """`snipux PATH` follows the same forward-or-become-resident shape
    `TestSnipFlag`/`TestSettingsFlag` above already cover -- opening an
    image you already have must not start a second, disconnected copy any
    more than a keybound snip or a Settings launch would.
    """

    def test_forwards_to_an_already_running_instance(self, tmp_path):
        state = make_transport_state()
        state["claimed"] = True  # simulates a resident instance already running
        target = tmp_path / "shot.png"
        QImage(8, 8, QImage.Format.Format_RGB32).save(str(target), "PNG")

        exit_code = main([str(target)], transport=FakeTransport(state))

        assert exit_code == 0
        assert state["forwarded_open_paths"] == [target]
        # Neither of the other requests: opening a file is its own thing.
        assert state["forwarded_requests"] == 0
        assert state["forwarded_settings_requests"] == 0

    def test_a_relative_path_arrives_absolute(self, monkeypatch, tmp_path):
        # The resident (or the process that becomes it) does not share this
        # one's working directory, so a relative PATH means nothing to it
        # unless it is made absolute here, before it travels.
        monkeypatch.chdir(tmp_path)
        QImage(8, 8, QImage.Format.Format_RGB32).save("shot.png", "PNG")
        state = make_transport_state()
        state["claimed"] = True

        exit_code = main(["shot.png"], transport=FakeTransport(state))

        assert exit_code == 0
        assert state["forwarded_open_paths"] == [tmp_path / "shot.png"]

    def test_starts_a_resident_instance_and_opens_the_review_window_when_nothing_is_running(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class TrackingAppController(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", TrackingAppController)
        registry = BackendRegistry([FakeCaptureBackend(make_capture_frame())])
        state = make_transport_state()  # fresh: nothing resident yet
        target = tmp_path / "shot.png"
        QImage(64, 48, QImage.Format.Format_RGB32).save(str(target), "PNG")

        try:
            exit_code = main(
                [str(target)], registry=registry, transport=FakeTransport(state)
            )

            assert exit_code == 0
            assert state["forwarded_open_paths"] == []
            assert len(created) == 1
            # Stayed resident, same as --snip/--settings's own equivalent
            # test -- the *next* PATH (or --snip, or --settings) is
            # forwarded to it rather than this whole dance repeating.
            assert state["primary_on_open_request"] is not None
            assert len(created[0].editors.reviews) == 1
            assert created[0].editors.reviews[0].title_label.text() == "shot.png"
            assert created[0].editors.reviews[0].title_detail.text() == "64 × 48"
            # No overlay: opening a file must not also start a capture.
            assert created[0].overlay.window is None
        finally:
            if created:
                close_editor(created[0])
                created[0].tray.qt.hide()

    def test_a_recording_is_forwarded_too(self, tmp_path):
        state = make_transport_state()
        state["claimed"] = True
        target = tmp_path / "clip.mp4"
        target.write_bytes(b"")

        assert main([str(target)], transport=FakeTransport(state)) == 0
        assert state["forwarded_open_paths"] == [target]

    def test_a_missing_file_is_an_error_here_not_a_forward(self, tmp_path, capsys):
        state = make_transport_state()
        state["claimed"] = True

        exit_code = main([str(tmp_path / "typo.png")], transport=FakeTransport(state))

        assert exit_code == 1
        assert state["forwarded_open_paths"] == []
        assert "typo.png does not exist" in capsys.readouterr().err

    def test_a_file_no_editor_opens_is_an_error_here(self, tmp_path, capsys):
        state = make_transport_state()
        state["claimed"] = True
        target = tmp_path / "notes.txt"
        target.write_text("not a picture")

        exit_code = main([str(target)], transport=FakeTransport(state))

        assert exit_code == 1
        assert state["forwarded_open_paths"] == []
        assert "notes.txt is not an image or a recording" in capsys.readouterr().err

    def test_mutually_exclusive_with_snip(self, tmp_path):
        with pytest.raises(SystemExit) as excinfo:
            main(["--snip", str(tmp_path / "shot.png")])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_settings(self, tmp_path):
        with pytest.raises(SystemExit) as excinfo:
            main([str(tmp_path / "shot.png"), "--settings"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_list_backends(self, tmp_path):
        with pytest.raises(SystemExit) as excinfo:
            main(["--list-backends", str(tmp_path / "shot.png")])

        assert excinfo.value.code != 0


class TestSetupFlag:
    """SNX-73/SNX-92: `--setup` dispatches to
    `platform.current.install_desktop_integration()` rather than building a
    registry or touching a display -- the desktop entry, autostart entry,
    and shortcut it installs have nothing to do with capture backends.
    Mocked on `platform.current` itself (whichever `Platform` the host this
    suite runs on resolves to -- `LinuxPlatform`/`WindowsPlatform`, both
    real per CLAUDE.md's "development happens on Windows and in an Ubuntu
    VM"), not on `setup_desktop.run_setup()`, which only `LinuxPlatform`
    calls; `install_desktop_integration()`'s own real behaviour is covered
    directly in test_setup_desktop.py (Linux) and test_platform.py
    (Windows) -- this only proves main() reaches it.
    """

    def test_dispatches_to_install_desktop_integration_and_returns_its_exit_code(
        self, monkeypatch
    ):
        calls = []
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: calls.append("called") or 0,
        )

        exit_code = main(["--setup"])

        assert exit_code == 0
        assert calls == ["called"]

    def test_propagates_a_nonzero_exit_code_from_install_desktop_integration(self, monkeypatch):
        monkeypatch.setattr(
            platform.current, "install_desktop_integration", lambda **kwargs: 1
        )

        assert main(["--setup"]) == 1

    def test_does_not_build_a_registry(self, monkeypatch):
        # A registry built here would mean --setup pays for probing real
        # capture backends it has no use for; build_default_registry raising
        # proves it's never called on this path.
        monkeypatch.setattr(
            platform.current, "install_desktop_integration", lambda **kwargs: 0
        )

        def must_not_be_called():
            raise AssertionError("build_default_registry() must not run for --setup")

        monkeypatch.setattr(commands, "build_default_registry", must_not_be_called)

        main(["--setup"])

    def test_mutually_exclusive_with_snip(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--setup", "--snip"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_list_backends(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--setup", "--list-backends"])

        assert excinfo.value.code != 0


class TestRemoveFlag:
    """SNX-83/SNX-92: `--remove` dispatches to
    `platform.current.remove_desktop_integration()` the same way `--setup`
    dispatches to `install_desktop_integration()` -- undoing the desktop
    entry, autostart entry, installed icons, and shortcut has nothing to do
    with capture backends either. `remove_desktop_integration()`'s own
    behaviour is covered directly in test_setup_desktop.py (Linux) and
    test_platform.py (Windows); this only proves main() reaches it.
    """

    def test_dispatches_to_remove_desktop_integration_and_returns_its_exit_code(
        self, monkeypatch
    ):
        calls = []
        monkeypatch.setattr(
            platform.current,
            "remove_desktop_integration",
            lambda: calls.append("called") or 0,
        )

        exit_code = main(["--remove"])

        assert exit_code == 0
        assert calls == ["called"]

    def test_propagates_a_nonzero_exit_code_from_remove_desktop_integration(self, monkeypatch):
        monkeypatch.setattr(platform.current, "remove_desktop_integration", lambda: 1)

        assert main(["--remove"]) == 1

    def test_does_not_build_a_registry(self, monkeypatch):
        # A registry built here would mean --remove pays for probing real
        # capture backends it has no use for; build_default_registry raising
        # proves it's never called on this path.
        monkeypatch.setattr(platform.current, "remove_desktop_integration", lambda: 0)

        def must_not_be_called():
            raise AssertionError("build_default_registry() must not run for --remove")

        monkeypatch.setattr(commands, "build_default_registry", must_not_be_called)

        main(["--remove"])

    def test_mutually_exclusive_with_setup(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--remove", "--setup"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_snip(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--remove", "--snip"])

        assert excinfo.value.code != 0

    def test_mutually_exclusive_with_list_backends(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["--remove", "--list-backends"])

        assert excinfo.value.code != 0


class TestShortcutFlag:
    """`--shortcut` modifies `--setup` rather than being an action itself."""

    def test_is_passed_through_to_install_desktop_integration(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: seen.update(kwargs) or 0,
        )

        assert main(["--setup", "--shortcut", "<Super><Shift>x"]) == 0
        assert seen["shortcut"] == "<Super><Shift>x"

    def test_setup_alone_passes_none_so_the_stored_value_wins(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(
            platform.current,
            "install_desktop_integration",
            lambda **kwargs: seen.update(kwargs) or 0,
        )

        main(["--setup"])

        assert seen["shortcut"] is None

    def test_is_rejected_without_setup(self, capsys):
        with pytest.raises(SystemExit):
            main(["--shortcut", "<Super><Shift>x"])

        assert "only means anything alongside --setup" in capsys.readouterr().err
