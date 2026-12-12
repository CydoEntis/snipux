"""What the app package's tests share: fakes, frames and fixtures.

The autouse fixtures act on a test file only where it imports them by name,
so every test_app_*.py file imports all of them.
"""
import datetime
import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QSizeF
from PySide6.QtGui import QImage, qRgb
from PySide6.QtWidgets import QApplication

import snipux
from snipux import platform, setup_desktop
from snipux.app.controller import AppController
from snipux.app.first_launch import integration_target
from snipux.app.recorder import takes
from snipux.app.transport import Delivery, Transport
from snipux.capture import CaptureBackend, Frame
from snipux.recording import RecordingBackend


FILL_COLOR = qRgb(10, 20, 30)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # QGuiApplication.clipboard() needs a live application instance even
    # when no widget is ever created, and this file must not depend on
    # test_overlay.py having already created one — module-scoped like
    # that file's own fixture, but independent of it.
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    return instance


@pytest.fixture(autouse=True)
def _assume_setup_already_ran(monkeypatch):
    """Default every test in this file to "a previous launch already ran
    desktop integration" (SNX-95), the same safe state a real second launch
    finds itself in via `setup_desktop.load_setup_complete()`.

    Without this, any test that lets `main(["--snip"])`/`run_resident_app()`
    actually become the resident instance -- TestSnipFlag's `--snip` tests,
    for instance, which build a real (not stubbed) `AppController` -- would
    also reach `AppController.run_first_launch_setup()` for real, which
    writes actual OS state (this developer's own `~/.config/snipux/
    config.json`, `.desktop`/autostart files, a real GNOME/Windows shortcut
    bind). Autouse so that stays true by default everywhere, not just in
    the places already known to need it; `TestRunFirstLaunchSetup` and
    `TestRunResidentApp`'s own first-launch test override this per-test to
    exercise the real "nothing has run yet" branch.
    """
    monkeypatch.setattr(setup_desktop, "load_setup_complete", lambda cd=None: True)


@pytest.fixture(autouse=True)
def _assume_updates_checked_today(monkeypatch):
    """Default every test to "the daily update check already ran today",
    the same way `_assume_setup_already_ran` above defaults desktop
    integration to done.

    `main()`/`run_resident_app()` calls `check_for_updates_daily()` on the
    launch that becomes resident, and any test that lets that happen for
    real would make an HTTPS request to GitHub -- answering a different
    question on every run, failing on a machine with no connection, and
    leaving a daemon thread to deliver its reply into a controller the test
    has already finished with. CLAUDE.md: a test must never call the real
    network, and this is the one thing in snipux that can.

    `TestCheckingForUpdates` overrides it to exercise the check itself,
    with an opener of its own.
    """
    monkeypatch.setattr(
        setup_desktop, "load_update_checked_on",
        lambda cd=None: datetime.date.today().isoformat(),
    )


@pytest.fixture(autouse=True)
def _assume_integration_points_here(monkeypatch):
    """Default every test to "the desktop entries already name this build",
    the third of the same family as the two fixtures above.

    `run_first_launch_setup()` re-runs `install_desktop_integration()` when
    the recorded target disagrees with the running one, and
    `_isolated_config` gives every test an empty config -- so without this,
    every test that reaches a resident launch would disagree, and write
    this developer's real Start Menu/autostart entries for whatever
    interpreter pytest happens to be running under. The stale-target tests
    below override it with a target of their own.
    """
    monkeypatch.setattr(
        setup_desktop,
        "load_integration_target",
        lambda cd=None: integration_target(),
    )
    monkeypatch.setattr(
        setup_desktop,
        "load_integration_revision",
        lambda cd=None: setup_desktop.INTEGRATION_REVISION,
    )


@pytest.fixture(autouse=True)
def _windows_land_where_they_are_put(monkeypatch):
    """Default every test here to a desktop that places snipux's own windows
    where it asks -- X11 and Windows -- rather than whatever this machine's
    session type happens to be: a CI runner has none, and would read as
    Wayland-like. The Wayland path is its own tests, which say so
    (`TestRecordingWhereWindowsCannotBePlaced`)."""
    monkeypatch.setattr(platform.current, "places_windows", lambda: True)


@pytest.fixture(autouse=True)
def _recordings_land_in_a_temp_folder(monkeypatch, tmp_path):
    """A stopped recording now lands somewhere real (recording.md ticket
    9's `_land_recording`) -- default that destination to pytest's own
    `tmp_path` rather than this developer's actual `~/Pictures/snipux`,
    the same isolation `_assume_setup_already_ran` above gives
    `run_first_launch_setup`. Tests that care about the landed path
    override this back with their own explicit folder.
    """
    monkeypatch.setattr(setup_desktop, "load_save_folder", lambda cd=None: tmp_path)
    # Recordings have their own folder now (~/Videos/snipux, not the stills
    # ~/Pictures/snipux they used to borrow), so isolating only the stills
    # one would let a landed recording escape into this developer's real
    # home directory.
    monkeypatch.setattr(
        setup_desktop, "load_recording_folder", lambda cd=None: tmp_path
    )


def make_image(size=(20, 10), fill_color=FILL_COLOR) -> QImage:
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(fill_color)
    return image


class FakeBackend(CaptureBackend):
    def __init__(self, backend_name, available, reason=None):
        self._name = backend_name
        self._available = available
        self._reason = reason

    def name(self):
        return self._name

    def is_available(self):
        return self._available

    def unavailable_reason(self):
        return self._reason

    def capture(self):
        raise NotImplementedError


class FakeTransport(Transport):
    """In-memory `Transport`: no real sockets. Two instances wrapping the
    same mutable `state` dict model "first launch, then a second launch
    while the first is still resident" without spinning up a second
    process.
    """

    def __init__(self, state: dict):
        self._state = state

    def try_claim(self) -> bool:
        if self._state["claimed"]:
            return False
        self._state["claimed"] = True
        return True

    def send_snip_request(self) -> None:
        self._state["forwarded_requests"] += 1
        primary_on_request = self._state["primary_on_request"]
        if primary_on_request is not None:
            primary_on_request()

    def send_record_request(self) -> None:
        self._state["forwarded_record_requests"] += 1
        self._forward("primary_on_record_request")

    def send_settings_request(self) -> None:
        self._state["forwarded_settings_requests"] += 1
        primary_on_settings_request = self._state["primary_on_settings_request"]
        if primary_on_settings_request is not None:
            primary_on_settings_request()

    def send_open_request(self, path: Path) -> "Delivery":
        self._state["forwarded_open_paths"].append(path)
        primary_on_open_request = self._state["primary_on_open_request"]
        if primary_on_open_request is not None:
            primary_on_open_request(path)
        return self._state["acknowledges"]

    def send_editor_request(self, editor: str) -> "Delivery":
        self._state["forwarded_editor_requests"].append(editor)
        primary_on_editor_request = self._state["primary_on_editor_request"]
        if primary_on_editor_request is not None:
            primary_on_editor_request(editor)
        return self._state["acknowledges"]

    def send_history_request(self) -> "Delivery":
        return self._forward("primary_on_history_request")

    def send_tool_request(self, tool: str) -> "Delivery":
        self._state["forwarded_tools"].append(tool)
        return self._state["acknowledges"]

    def send_quit_request(self) -> "Delivery":
        return self._forward("primary_on_quit_request")

    def ask_version(self):
        if not self._state["claimed"]:
            return Delivery.UNREACHABLE
        return self._state["resident_version"]

    def _forward(self, handler) -> "Delivery":
        if not self._state["claimed"]:
            return Delivery.UNREACHABLE
        if self._state[handler] is not None:
            self._state[handler]()
        return self._state["acknowledges"]

    def listen(
        self, on_request, on_settings_request, on_open_request, on_editor_request,
        on_history_request=None, on_quit_request=None, on_record_request=None,
        on_tool_request=None, on_copy_request=None, on_ask_request=None,
    ) -> None:
        self._state["primary_on_copy_request"] = on_copy_request
        self._state["primary_on_ask_request"] = on_ask_request
        self._state["primary_on_tool_request"] = on_tool_request
        self._state["primary_on_record_request"] = on_record_request
        self._state["primary_on_history_request"] = on_history_request
        self._state["primary_on_quit_request"] = on_quit_request
        self._state["primary_on_request"] = on_request
        self._state["primary_on_settings_request"] = on_settings_request
        self._state["primary_on_open_request"] = on_open_request
        self._state["primary_on_editor_request"] = on_editor_request


def make_transport_state() -> dict:
    return {
        "claimed": False,
        "forwarded_requests": 0,
        "forwarded_tools": [],
        "primary_on_tool_request": None,
        "primary_on_copy_request": None,
        "primary_on_ask_request": None,
        "forwarded_record_requests": 0,
        "forwarded_settings_requests": 0,
        "forwarded_open_paths": [],
        "forwarded_editor_requests": [],
        # Delivery.IGNORED models a resident from before the editors.
        "acknowledges": Delivery.ACKNOWLEDGED,
        # A Delivery instead for one that does not say.
        "resident_version": snipux.__version__,
        "primary_on_request": None,
        "primary_on_record_request": None,
        "primary_on_history_request": None,
        "primary_on_quit_request": None,
        "primary_on_settings_request": None,
        "primary_on_open_request": None,
        "primary_on_editor_request": None,
    }


class FakeCaptureBackend(CaptureBackend):
    """Unlike the module's `FakeBackend` (which always raises), this
    returns a real, small `Frame` — for exercising the actual
    capture -> overlay flow.
    """

    def __init__(self, frame: Frame):
        self._frame = frame

    def name(self):
        return "fake"

    def is_available(self):
        return True

    def capture(self):
        return self._frame


class FailingCaptureBackend(CaptureBackend):
    def name(self):
        return "failing"

    def is_available(self):
        return True

    def capture(self):
        raise RuntimeError("capture failed")


def make_capture_frame(size=(400, 200)) -> Frame:
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(FILL_COLOR)
    return Frame(image=image, logical_origin=QPointF(0, 0), logical_size=QSizeF(*size))


def close_editor(controller) -> None:
    """Close the controller's editor window, whatever is open in it and
    however unsaved."""
    window = controller.editors.window
    if window is None:
        return
    for page in window.pages:
        page.discard_unsaved_work()
    window.close()


@pytest.fixture(autouse=True)
def _recording_folders_of_their_own(monkeypatch, tmp_path_factory):
    working = tmp_path_factory.mktemp("recording-temp")
    recovered = tmp_path_factory.mktemp("videos") / "Recovered"
    monkeypatch.setattr(takes, "recording_temp_dir", lambda: working)
    monkeypatch.setattr(takes, "recovered_folder", lambda: recovered)


@pytest.fixture
def make_controller():
    """Builds `AppController`s and closes every window each one opened
    (its overlay, its tray icon) at teardown.

    Overlay windows this file shows are otherwise left dangling past their
    test: they're real (if offscreen) top-level windows sharing this
    process's single `QApplication`, and a leftover one has been observed
    to disturb mouse/focus-dependent assertions in unrelated tests (e.g.
    test_overlay.py's hover tests) that happen to run later in the same
    session.
    """
    controllers = []

    def _make(
        registry,
        transport,
        monitor_geometries=None,
        geometry_provider=None,
        recorder_registry=None,
        disk_usage=shutil.disk_usage,
    ):
        controller = AppController(
            registry,
            transport,
            monitor_geometries=monitor_geometries,
            geometry_provider=geometry_provider,
            recorder_registry=recorder_registry,
            disk_usage=disk_usage,
        )
        controllers.append(controller)
        return controller

    yield _make

    for controller in controllers:
        if controller.overlay.window is not None:
            controller.overlay.window.close()
        close_editor(controller)
        # Same leak controllers gives overlays: a test that starts a
        # recording and never explicitly stops it would otherwise leave a
        # real top-level widget (the HUD) and a live QTimer behind for
        # whatever test runs next.
        controller.recording.termination.stop()
        controller.scrolling.cancel()
        controller.drawing.close()
        if controller.update_status.window is not None:
            controller.update_status.window.close()
        if controller.tour.window is not None:
            controller.tour.window.close()
        if controller.recording.bar.widget is not None:
            controller.recording.bar.widget.close()
        controller.recording.camera.close()
        if controller.recording.live.timer is not None:
            controller.recording.live.timer.stop()
        controller.tray.qt.hide()


class FakeRecordingBackend(RecordingBackend):
    """Mirrors test_recording.py's own `FakeBackend` -- a small
    `RecordingBackend` implementation for exercising `AppController`'s
    recording seam without a real recorder, recording every `start()` call
    it receives rather than mocking the ABC.
    """

    def __init__(
        self,
        backend_name="fake",
        available=True,
        start_error=None,
        stop_error=None,
        can_pause=False,
        pause_result=True,
    ):
        self._name = backend_name
        self._available = available
        self._start_error = start_error
        self._stop_error = stop_error
        self.can_pause = can_pause
        # What pause() reports -- False is how a test drives the "Qt's own
        # pause() silently did nothing" case #87's toast exists for.
        self._pause_result = pause_result
        self.start_calls = []
        self.stop_calls = []
        self.pause_calls = []
        self.resume_calls = []

    def name(self):
        return self._name

    def is_available(self):
        return self._available

    def unavailable_reason(self):
        return None

    def start(self, rect, path):
        self.start_calls.append((rect, path))
        if self._start_error is not None:
            raise self._start_error
        # Honours the path it was handed, as WindowsRecorderBackend does;
        # GNOME's renaming is exercised in test_recording.py instead.
        return path

    def stop(self):
        self.stop_calls.append(True)
        if self._stop_error is not None:
            raise self._stop_error

    def pause(self):
        self.pause_calls.append(True)
        return self._pause_result

    def resume(self):
        self.resume_calls.append(True)


def _record(controller, rect, delay="No delay", after=None):
    """Arm a recording and press Start, the way a user does.

    Committing a selection only *arms* a recording (the pill's "Start
    recording" state); these tests are about what happens once one is
    genuinely running, so they go through both halves. The tests that are
    specifically about the gap between the two call the two methods
    directly instead.
    """
    if after is None:
        controller.recording.request(rect, delay)
    else:
        controller.recording.request(rect, delay, after)
    controller.recording.begin()
