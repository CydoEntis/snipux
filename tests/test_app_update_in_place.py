"""A pip or pipx install updating itself from the tray, the way the AppImage
and the Windows builds do. pip, pipx and the network are never reached: the
process that would run them is a fake, and so is the restart."""

from __future__ import annotations

import subprocess
import sys
import time

import pytest
from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, Signal

from app_support import (
    FakeCaptureBackend,
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _windows_land_where_they_are_put,
    make_capture_frame,
    make_controller,
    make_transport_state,
    qapp,
)
from snipux import __version__, platform, updates
from snipux.app.update_command import run_update
from snipux.app.updating import upgrade
from snipux.capture import BackendRegistry
from snipux.platform import package

PIP = [sys.executable, "-m", "pip", "install", "--upgrade", "snipux"]


@pytest.fixture
def installed(monkeypatch, tmp_path):
    """This copy, as pip installed it into a venv."""
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    monkeypatch.setattr(package, "is_source_checkout", lambda: False)
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "venv"))
    monkeypatch.setattr(platform.current, "update_asset_name", lambda version: None)
    # What pip leaves installed once it has upgraded.
    monkeypatch.setattr(package, "installed_version", lambda: "99.0.0")


class FakeUpgrade(QObject):
    """Stands in for the process that runs pip, and records what it was
    asked to run."""

    finished = Signal(object)
    started: list[list[str]] = []

    def __init__(self, command):
        super().__init__()
        self.command = command

    def start(self):
        FakeUpgrade.started.append(self.command)
        FakeUpgrade.last = self

    def by_hand(self):
        return subprocess.list2cmdline(self.command)


@pytest.fixture
def upgrades(monkeypatch):
    FakeUpgrade.started = []
    monkeypatch.setattr(upgrade, "PackageUpgrade", FakeUpgrade)
    return FakeUpgrade.started


@pytest.fixture
def app(make_controller, monkeypatch):
    """A controller whose restart is recorded rather than done."""
    controller = make_controller(
        BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
        FakeTransport(make_transport_state()),
    )
    events = []
    monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: events.append(("said", text)))
    monkeypatch.setattr(controller.update_restart, "_quit", lambda: events.append(("quit",)))
    monkeypatch.setattr(controller._transport, "release", lambda: events.append(("released",)))
    monkeypatch.setattr(package, "relaunch", lambda: events.append(("relaunched",)) or True)
    return controller, events


def _found(controller):
    controller.update_checker.on_checked(updates.Release(version="99.0.0"))


def _said(events):
    return [event[1] for event in events if event[0] == "said"]


class TestItIsOffered:
    def test_a_pip_install_is_offered_the_update(self, installed, app):
        controller, events = app

        _found(controller)

        assert "pick Update in the tray menu" in _said(events)[-1]
        assert controller.menu.update_action.text() == "Update to 99.0.0"

    def test_a_source_folder_is_told_to_pull_instead(self, installed, app, monkeypatch):
        # pip would install a second copy beside it, which nothing runs.
        monkeypatch.setattr(package, "is_source_checkout", lambda: True)
        controller, events = app

        _found(controller)

        assert "git pull" in _said(events)[-1]
        assert controller.menu.update_action.text() == "Check for updates"

    @pytest.mark.parametrize("folder, source", [
        ("lib/python3.12/site-packages", False),
        ("lib/python3/dist-packages", False),
        ("src/snipux-clone", True),
    ])
    def test_a_source_folder_is_told_by_where_the_package_is(
        self, monkeypatch, tmp_path, folder, source
    ):
        monkeypatch.setattr(sys, "frozen", False, raising=False)
        where = tmp_path / folder / "snipux" / "platform" / "package.py"
        monkeypatch.setattr(package, "__file__", str(where))

        assert package.is_source_checkout() is source
        assert (package.upgrade_command() is None) is source


class TestRunningIt:
    def test_pip_upgrades_the_interpreter_running_snipux(self, installed, upgrades, app):
        controller, events = app
        _found(controller)

        controller.update_installer.on_menu_item()

        window = controller.update_status.window
        try:
            assert upgrades == [PIP]
            assert window.heading.text() == "Updating to Snipux 99.0.0…"
            # Working, with nothing to cancel: pip stopped halfway is worse.
            assert window.bar.isVisible() and not window.offer_button.isVisible()
            assert not window.cancel_button.isVisible()
            assert controller.menu.update_action.text() == "Updating to 99.0.0…"
        finally:
            window.close()

    def test_pipx_upgrades_with_pipx(self, installed, upgrades, app, monkeypatch, tmp_path):
        monkeypatch.setattr(sys, "prefix", str(tmp_path / "pipx" / "venvs" / "snipux"))
        controller, _events = app
        _found(controller)

        controller.update_installer.install_available()

        assert upgrades == [["pipx", "upgrade", "snipux"]]

    def test_a_second_click_does_not_run_it_twice(self, installed, upgrades, app):
        controller, _events = app
        _found(controller)

        controller.update_installer.install_available()
        controller.update_installer.install_available()

        assert len(upgrades) == 1

    def test_success_restarts_into_the_new_version(self, installed, upgrades, app):
        controller, events = app
        _found(controller)
        controller.update_installer.install_available()
        events.clear()

        FakeUpgrade.last.finished.emit(None)

        assert events == [
            ("released",),
            ("relaunched",),
            ("said", "Updated to Snipux 99.0.0, restarting…"),
            ("quit",),
        ]

    def test_a_new_one_that_will_not_start_says_restart_by_hand(
        self, installed, upgrades, app, monkeypatch
    ):
        controller, events = app
        monkeypatch.setattr(package, "relaunch", lambda: False)
        monkeypatch.setattr(controller._transport, "try_claim", lambda: False)
        _found(controller)
        controller.update_installer.install_available()

        FakeUpgrade.last.finished.emit(None)

        assert ("quit",) not in events
        assert "99.0.0 is installed" in _said(events)[-1]
        assert "Quit Snipux" in _said(events)[-1]

    def test_a_failure_keeps_snipux_running_and_says_why(self, installed, upgrades, app):
        controller, events = app
        _found(controller)
        controller.update_installer.install_available()

        FakeUpgrade.last.finished.emit("No matching distribution found for snipux")

        said = _said(events)[-1]
        assert "Nothing was changed. No matching distribution found for snipux" in said
        assert subprocess.list2cmdline(PIP) in said
        assert ("quit",) not in events and ("released",) not in events
        # Still there to try again.
        assert controller.menu.update_action.text() == "Update to 99.0.0"
        assert controller.update_checker.available is not None

    def test_pip_that_found_nothing_newer_does_not_restart(
        self, installed, upgrades, app, monkeypatch
    ):
        # The release is out on GitHub and PyPI does not have it yet.
        monkeypatch.setattr(package, "installed_version", lambda: __version__)
        controller, events = app
        _found(controller)
        controller.update_installer.install_available()

        FakeUpgrade.last.finished.emit(None)

        assert ("quit",) not in events
        assert "not ready to install yet" in _said(events)[-1]


class TestWaitingForARecording:
    def test_it_waits_and_then_runs(self, installed, upgrades, app, monkeypatch):
        controller, events = app
        installer = controller.update_installer
        busy = ["A recording is running."]
        monkeypatch.setattr(installer, "_busy", lambda: busy[0])
        _found(controller)

        installer.install_available()

        assert upgrades == [] and installer._timer.isActive()
        assert "A recording is running." in _said(events)[-1]

        busy[0] = None
        installer._install_waiting()

        assert upgrades == [PIP] and not installer._timer.isActive()

    def test_one_started_while_it_ran_holds_up_the_restart(
        self, installed, upgrades, app, monkeypatch
    ):
        controller, events = app
        installer = controller.update_installer
        _found(controller)
        installer.install_available()
        monkeypatch.setattr(installer, "_busy", lambda: "A recording is running.")

        FakeUpgrade.last.finished.emit(None)

        assert ("quit",) not in events and installer._timer.isActive()

        monkeypatch.setattr(installer, "_busy", lambda: None)
        installer._install_waiting()

        assert events[-1] == ("quit",)


class TestTheUpdateCommand:
    def test_a_source_folder_refuses(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "frozen", False, raising=False)
        monkeypatch.setattr(package, "is_source_checkout", lambda: True)
        calls = []

        assert run_update(runner=lambda command: calls.append(command) or 0) == 1

        assert calls == []
        assert "git pull" in capsys.readouterr().out

    def test_pipx_runs_the_same_command_as_the_tray(self, installed, monkeypatch, tmp_path):
        monkeypatch.setattr(sys, "prefix", str(tmp_path / "pipx" / "venvs" / "snipux"))
        calls = []

        assert run_update(runner=lambda command: calls.append(command) or 0) == 0

        assert calls == [["pipx", "upgrade", "snipux"]]


class TestWhatPipSaid:
    def test_a_system_python_is_said_in_plain_words(self):
        output = (
            "error: externally-managed-environment\n\n"
            "× This environment is externally managed\n"
            "╰─> To install Python packages system-wide, try apt install\n"
            "note: If you believe this is a mistake, please contact your "
            "Python installation or OS distribution provider.\n"
            "hint: See PEP 668 for the detailed specification.\n"
        )

        assert "does not let pip change it" in upgrade.failure_reason(output)

    def test_its_first_error_is_the_reason(self):
        output = (
            "Requirement already satisfied: PySide6 in ./venv\n"
            "ERROR: Could not install packages due to an OSError: [Errno 13] "
            "Permission denied: '/usr/lib/python3/site-packages/snipux'\n"
            "Consider using the `--user` option or check the permissions.\n"
            "[notice] A new release of pip is available\n"
        )

        reason = upgrade.failure_reason(output)

        assert reason.startswith("Could not install packages due to an OSError")
        assert "Permission denied" in reason

    def test_no_network_says_so(self):
        output = (
            "WARNING: Retrying (Retry(total=4)) after connection broken by "
            "'NewConnectionError(': Failed to establish a new connection: "
            "[Errno -3] Temporary failure in name resolution')'\n"
            "ERROR: Could not find a version that satisfies the requirement snipux\n"
        )

        assert upgrade.failure_reason(output) == updates.OFFLINE

    def test_no_pip_is_its_last_line(self):
        output = "/usr/bin/python3: No module named pip\n"

        assert upgrade.failure_reason(output) == "/usr/bin/python3: No module named pip"

    def test_nothing_at_all_still_says_something(self):
        assert upgrade.failure_reason("\n\n")


class TestTheProcess:
    """`PackageUpgrade` itself, running this interpreter on a line of
    Python rather than pip."""

    def _run(self, command):
        job = upgrade.PackageUpgrade(command)
        results = []
        job.finished.connect(results.append)
        job.start()
        # Polled rather than an event loop of its own, which returns at once
        # after an earlier test has quit the application.
        deadline = time.monotonic() + 20
        while not results and time.monotonic() < deadline:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        return results

    def test_success_is_none(self, qapp):
        assert self._run([sys.executable, "-c", "print('Successfully installed')"]) == [None]

    def test_failure_is_what_it_said(self, qapp):
        script = "import sys; print('ERROR: no room on the disk'); sys.exit(1)"

        assert self._run([sys.executable, "-c", script]) == ["no room on the disk"]

    def test_a_program_that_is_not_there_says_so(self, qapp, tmp_path):
        missing = str(tmp_path / "no-such-pipx")

        results = self._run([missing, "upgrade", "snipux"])

        assert len(results) == 1 and missing in results[0]


    def test_quitting_waits_for_it_to_finish(self, qapp, tmp_path):
        done = tmp_path / "done"
        script = f"import time, pathlib; time.sleep(0.5); pathlib.Path({str(done)!r}).touch()"
        job = upgrade.PackageUpgrade([sys.executable, "-c", script])
        job.start()

        job.let_it_finish()

        assert done.exists()


class TestRelaunching:
    def test_it_starts_this_interpreter_on_its_own(self, monkeypatch):
        started = []

        def launcher(command, **options):
            started.append((command, options))

        assert package.relaunch(launcher) is True
        command, options = started[0]
        assert command == [sys.executable, "-m", "snipux"]
        assert options["start_new_session"] is True
        assert options["stdin"] is subprocess.DEVNULL

    def test_one_that_will_not_start_says_so(self):
        def launcher(command, **options):
            raise OSError("gone")

        assert package.relaunch(launcher) is False
