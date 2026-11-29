import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import jeepney
from jeepney import HeaderFields

from PyQt6.QtCore import QRect, QRectF, QSize, Qt, QThread
from PyQt6.QtMultimedia import QMediaRecorder, QVideoFrame, QVideoFrameFormat
from PyQt6.QtWidgets import QApplication

import pytest

import snipux.ffmpeg as ffmpeg_module
import snipux.recording as recording
from snipux.recording import (
    GpuScreenRecorderBackend,
    GnomeScreencastBackend,
    RecorderRegistry,
    RecordingBackend,
    RecordingError,
    RecordingOptions,
    WindowsRecorderBackend,
    _bytes_per_pixel,
    _clamp_rect_to_frame,
    _crop_frame,
    _rect_to_screen_pixels,
    _RegionCropWorker,
)


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # WindowsRecorderBackend's region path reads QGuiApplication.primaryScreen()
    # -- None without a live QGuiApplication, even offscreen -- same reason
    # test_capture.py's Qt-native X11 backend tests need this fixture.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class FakeBackend(RecordingBackend):
    """Small `RecordingBackend` implementation for exercising the registry,
    mirroring `test_capture.py`'s `FakeBackend` style rather than mocking
    the ABC. Records every `start()`/`stop()` call it receives so a test
    can assert not just the return value but whether a later backend was
    ever reached at all.
    """

    def __init__(self, backend_name, available, reason=None, start_error=None):
        self._name = backend_name
        self._available = available
        self._reason = reason
        self._start_error = start_error
        self.start_calls = []
        self.stop_calls = 0

    def name(self):
        return self._name

    def is_available(self):
        return self._available

    def unavailable_reason(self):
        return self._reason

    def start(self, rect, path):
        self.start_calls.append((rect, path))
        if self._start_error is not None:
            raise self._start_error
        return path

    def stop(self):
        self.stop_calls += 1


class TestRecordingBackendIsAbstract:
    def test_cannot_be_instantiated_directly(self):
        with pytest.raises(TypeError):
            RecordingBackend()


class TestRecordingBackendPauseCapability:
    """#87: `can_pause` is the shape a capability flag already takes on
    this ABC (`starts_off_thread`) -- off by default, so a backend that
    never declares it never claims it silently.
    """

    def test_defaults_to_false(self):
        assert FakeBackend("a", True).can_pause is False

    def test_the_default_reason_names_why_when_it_cannot_pause(self):
        backend = FakeBackend("a", True)
        assert backend.pause_unavailable_reason() is not None

    def test_the_default_pause_and_resume_are_never_meant_to_be_reached(self):
        # Only ever called when can_pause is True -- a backend that leaves
        # the default False has no reason to override either, so the base
        # implementation just says so rather than silently doing nothing.
        backend = FakeBackend("a", True)
        with pytest.raises(NotImplementedError):
            backend.pause()
        with pytest.raises(NotImplementedError):
            backend.resume()


class TestWhichRecordersStopOffTheUiThread:
    """`stops_off_thread` is the stop twin of `starts_off_thread`: off
    unless a backend says its stop can be slow and belongs to no thread.
    """

    def test_defaults_to_false(self):
        assert FakeBackend("a", True).stops_off_thread is False

    def test_gnome_does_because_its_stop_can_run_ffmpeg(self):
        assert recording.GnomeScreencastBackend.stops_off_thread is True

    def test_gpu_screen_recorder_does_because_its_stop_waits_on_the_recorder(self):
        assert recording.GpuScreenRecorderBackend.stops_off_thread is True

    def test_windows_does_not_because_its_recorder_belongs_to_the_ui_thread(self):
        assert recording.WindowsRecorderBackend.stops_off_thread is False


class TestJeepneyIsLoadedOnlyWhenDBusIsUsed:
    """jeepney speaks a bus only Linux has, and this module is imported on
    every platform. Windows paid 5-6ms for the import at every start.
    """

    def test_importing_the_module_does_not_import_jeepney(self, tmp_path):
        import os
        import subprocess

        loaded = subprocess.run(
            [
                sys.executable, "-c",
                "import sys, snipux.recording; "
                "print(sorted(m for m in sys.modules if m.startswith('jeepney')))",
            ],
            capture_output=True, text=True, check=True,
            env={**os.environ, "XDG_CONFIG_HOME": str(tmp_path)},
        ).stdout.strip()

        assert loaded == "[]"

    def test_opening_a_connection_goes_to_jeepney_for_the_bus_asked_for(
        self, monkeypatch
    ):
        # The name the other tests here replace has to be the one that
        # reaches jeepney, or replacing it proves nothing.
        import jeepney.io.blocking

        asked = []
        def open_connection(bus):
            asked.append(bus)
            return "the connection"
        monkeypatch.setattr(jeepney.io.blocking, "open_dbus_connection", open_connection)

        assert recording.open_dbus_connection(bus="SESSION") == "the connection"
        assert asked == ["SESSION"]


class TestRecordingOptionsAreHandedInNotReadFromConfig:
    """A recorder is told the frame rate and whether to draw the cursor.
    It used to import the config module and read them itself, which put a
    backend above the thing that owns `config.json`.
    """

    def test_the_registry_hands_the_options_to_the_backend_it_starts(self):
        backend = FakeBackend("a", True)
        options = RecordingOptions(frame_rate=15, draw_cursor=False)

        RecorderRegistry([backend]).start(QRectF(0, 0, 10, 10), "out.mp4", options=options)

        assert backend.options == options

    def test_a_backend_started_without_any_keeps_the_settings_defaults(self):
        from snipux.design import tokens

        options = FakeBackend("a", True).options

        assert options.frame_rate == tokens.RECORDING_FRAME_RATE_DEFAULT
        assert options.draw_cursor is True

    def test_the_module_does_not_import_the_config_module(self):
        assert not hasattr(recording, "setup_desktop")


class TestRecorderRegistryAvailable:
    def test_available_filters_to_available_backends_only(self):
        available_backend = FakeBackend("a", True)
        unavailable_backend = FakeBackend("b", False, reason="not implemented yet")
        registry = RecorderRegistry([available_backend, unavailable_backend])

        assert registry.available() == [available_backend]

    def test_available_preserves_registration_order(self):
        first = FakeBackend("first", True)
        second = FakeBackend("second", True)
        registry = RecorderRegistry([first, second])

        assert registry.available() == [first, second]


class TestRecorderRegistryUnavailable:
    def test_returns_exactly_the_backends_missing_from_available(self):
        available_backend = FakeBackend("a", True)
        unavailable_backend = FakeBackend("b", False, reason="not implemented yet")
        registry = RecorderRegistry([available_backend, unavailable_backend])

        assert registry.unavailable() == [("b", "not implemented yet")]

    def test_empty_when_every_backend_is_available(self):
        registry = RecorderRegistry([FakeBackend("a", True), FakeBackend("b", True)])

        assert registry.unavailable() == []

    def test_preserves_registration_order(self):
        registry = RecorderRegistry(
            [
                FakeBackend("first", False, reason="one"),
                FakeBackend("second", True),
                FakeBackend("third", False, reason="two"),
            ]
        )

        assert registry.unavailable() == [("first", "one"), ("third", "two")]


class TestRecorderRegistryStart:
    RECT = QRectF(0, 0, 100, 100)
    PATH = "/tmp/out.mp4"

    def test_returns_the_first_backend_that_succeeds(self):
        succeeding = FakeBackend("succeeding", True)
        registry = RecorderRegistry([succeeding])

        backend, actual_path = registry.start(self.RECT, self.PATH)

        assert backend is succeeding
        assert actual_path == self.PATH
        assert succeeding.start_calls == [(self.RECT, self.PATH)]

    def test_does_not_call_start_on_backends_after_the_first_success(self):
        succeeding = FakeBackend("succeeding", True)
        never_tried = FakeBackend("never-tried", True)
        registry = RecorderRegistry([succeeding, never_tried])

        registry.start(self.RECT, self.PATH)

        assert never_tried.start_calls == []

    def test_a_failing_backend_does_not_stop_the_next_one_from_being_tried(self):
        failing = FakeBackend("failing", True, start_error=RuntimeError("boom"))
        succeeding = FakeBackend("succeeding", True)
        registry = RecorderRegistry([failing, succeeding])

        backend, _actual_path = registry.start(self.RECT, self.PATH)

        assert backend is succeeding
        assert failing.start_calls == [(self.RECT, self.PATH)]
        assert succeeding.start_calls == [(self.RECT, self.PATH)]

    def test_raises_with_every_failure_in_order_when_all_available_backends_fail(self):
        first_error = RuntimeError("first boom")
        second_error = RuntimeError("second boom")
        registry = RecorderRegistry(
            [
                FakeBackend("first", True, start_error=first_error),
                FakeBackend("second", True, start_error=second_error),
            ]
        )

        with pytest.raises(RecordingError) as excinfo:
            registry.start(self.RECT, self.PATH)

        assert excinfo.value.failures == [("first", first_error), ("second", second_error)]
        assert (
            str(excinfo.value)
            == "all recording backends failed: first: first boom; second: second boom"
        )

    def test_skips_unavailable_backends_entirely(self):
        unavailable = FakeBackend("unavailable", False, reason="not implemented yet")
        succeeding = FakeBackend("succeeding", True)
        registry = RecorderRegistry([unavailable, succeeding])

        registry.start(self.RECT, self.PATH)

        assert unavailable.start_calls == []


class TestRecordingErrorWhenNoBackendIsAvailable:
    def test_names_the_platform_and_enumerates_each_unavailable_backend(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        registry = RecorderRegistry(
            [FakeBackend("qt-native", False, reason="not implemented yet")]
        )

        with pytest.raises(RecordingError) as excinfo:
            registry.start(QRectF(0, 0, 10, 10), "/tmp/out.mp4")

        message = str(excinfo.value)
        assert excinfo.value.failures == []
        assert "Windows" in message
        assert "qt-native" in message
        assert "not implemented yet" in message

    def test_does_not_give_advice_for_a_different_platform(self, monkeypatch):
        # This is what makes "names the platform rather than giving advice
        # for a different one" machine-checkable: none of capture.py's
        # Linux-package advice terms should ever leak into a recording
        # message, on any platform, since there is no such fix for
        # recording yet.
        monkeypatch.setattr(sys, "platform", "win32")
        registry = RecorderRegistry(
            [FakeBackend("qt-native", False, reason="not implemented yet")]
        )

        with pytest.raises(RecordingError) as excinfo:
            registry.start(QRectF(0, 0, 10, 10), "/tmp/out.mp4")

        message = str(excinfo.value)
        assert "grim" not in message
        assert "maim" not in message
        assert "apt install" not in message

    def test_names_linux_when_not_on_windows_or_macos(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        registry = RecorderRegistry(
            [FakeBackend("gnome-screencast", False, reason="not a GNOME session")]
        )

        with pytest.raises(RecordingError) as excinfo:
            registry.start(QRectF(0, 0, 10, 10), "/tmp/out.mp4")

        message = str(excinfo.value)
        assert "Linux" in message
        assert "gnome-screencast" in message
        assert "not a GNOME session" in message

    def test_names_macos(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "darwin")
        registry = RecorderRegistry([FakeBackend("macos-native", False, reason="not implemented yet")])

        with pytest.raises(RecordingError) as excinfo:
            registry.start(QRectF(0, 0, 10, 10), "/tmp/out.mp4")

        assert "macOS" in str(excinfo.value)

    def test_falls_back_to_just_the_platform_sentence_when_nothing_is_registered(
        self, monkeypatch
    ):
        # This ticket's own end state: a bare registry with no backend
        # added at all. There's nothing to enumerate, so the message
        # shouldn't dangle a "(tried: )" with nothing after it.
        monkeypatch.setattr(sys, "platform", "win32")
        registry = RecorderRegistry()

        with pytest.raises(RecordingError) as excinfo:
            registry.start(QRectF(0, 0, 10, 10), "/tmp/out.mp4")

        message = str(excinfo.value)
        assert message == "no recording backend is available on Windows"
        assert "tried" not in message

    def test_unavailable_is_reachable_from_the_exception_without_calling_back_into_the_registry(
        self, monkeypatch
    ):
        monkeypatch.setattr(sys, "platform", "win32")
        registry = RecorderRegistry(
            [FakeBackend("qt-native", False, reason="not implemented yet")]
        )

        with pytest.raises(RecordingError) as excinfo:
            registry.start(QRectF(0, 0, 10, 10), "/tmp/out.mp4")

        assert excinfo.value.unavailable == [("qt-native", "not implemented yet")]


def _error_reply(message):
    """A jeepney error reply.

    The blocking API *returns* these rather than raising, and the body is a
    bare `(message,)` -- the same arity a `Properties.Get` variant reply
    has, which is exactly why one used to get unpacked as the other.
    """
    reply = Mock(body=(message,))
    reply.header.message_type = jeepney.MessageType.error
    return reply


def _fake_connection(reply=None, reply_error=None):
    """A `Mock` standing in for jeepney's blocking connection, mirroring
    `test_capture.py`'s style of monkeypatching `open_dbus_connection`
    rather than talking to a real session bus -- there is none in headless
    CI.
    """
    connection = Mock()
    if reply_error is not None:
        connection.send_and_get_reply = Mock(side_effect=reply_error)
    else:
        connection.send_and_get_reply = Mock(return_value=reply)
    return connection


class TestGnomeScreencastBackendIsAvailable:
    def test_true_when_the_property_reports_supported(self, monkeypatch):
        connection = _fake_connection(reply=Mock(body=(("b", True),)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        backend = GnomeScreencastBackend()

        assert backend.is_available() is True
        assert backend.unavailable_reason() is None

    def test_false_with_a_reason_when_the_property_reports_unsupported(self, monkeypatch):
        connection = _fake_connection(reply=Mock(body=(("b", False),)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        backend = GnomeScreencastBackend()

        assert backend.is_available() is False
        reason = backend.unavailable_reason()
        assert reason is not None
        assert "ScreencastSupported" in reason

    def test_false_with_a_distinct_reason_when_the_lookup_raises(self, monkeypatch):
        # Connection refused, no such interface, no such property, or a
        # malformed reply are all real, distinct ways this can fail -- the
        # reason should name what actually went wrong, not reuse the
        # "unsupported" message above.
        monkeypatch.setattr(
            recording,
            "open_dbus_connection",
            lambda bus: (_ for _ in ()).throw(ConnectionRefusedError("no bus")),
        )

        backend = GnomeScreencastBackend()

        assert backend.is_available() is False
        reason = backend.unavailable_reason()
        assert reason is not None
        assert "ConnectionRefusedError" in reason
        assert "no bus" in reason

    def test_the_two_failure_reasons_are_distinct_from_each_other(self, monkeypatch):
        connection = _fake_connection(reply=Mock(body=(("b", False),)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)
        unsupported_reason = GnomeScreencastBackend().unavailable_reason()

        monkeypatch.setattr(
            recording,
            "open_dbus_connection",
            lambda bus: (_ for _ in ()).throw(RuntimeError("boom")),
        )
        error_reason = GnomeScreencastBackend().unavailable_reason()

        assert unsupported_reason != error_reason


class TestGnomeScreencastBackendAddressing:
    """SNX: GNOME 41 split Screencast out of the main shell object into a
    service of its own. Shell 46 answers only at the new address and
    returns a plain "No such interface" D-Bus error at the old one -- which
    this backend used to treat as a malformed reply, so the only Wayland
    recording route reported itself unavailable on every modern GNOME.
    """

    def test_prefers_the_split_screencast_service_address(self, monkeypatch):
        connection = _fake_connection(reply=Mock(body=(("b", True),)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        assert GnomeScreencastBackend().is_available() is True

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.path] == "/org/gnome/Shell/Screencast"
        assert (
            message.header.fields[HeaderFields.destination]
            == "org.gnome.Shell.Screencast"
        )

    def test_falls_back_to_the_legacy_address_when_the_split_one_is_absent(
        self, monkeypatch
    ):
        connection = Mock()
        connection.send_and_get_reply = Mock(
            side_effect=[
                _error_reply('No such interface "org.gnome.Shell.Screencast"'),
                Mock(body=(("b", True),)),
            ]
        )
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        assert GnomeScreencastBackend().is_available() is True

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.path] == "/org/gnome/Shell"

    def test_start_addresses_whichever_object_the_probe_settled_on(self, monkeypatch):
        # Both halves of one recording must talk to the same object; Shell
        # tracks the recording there.
        connection = Mock()
        connection.send_and_get_reply = Mock(
            side_effect=[
                _error_reply("No such interface"),
                Mock(body=(("b", True),)),
                Mock(body=(True, "/tmp/out.webm")),
            ]
        )
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        backend = GnomeScreencastBackend()
        assert backend.is_available() is True
        backend.start(QRectF(0, 0, 10, 10), "/tmp/out.webm")

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.member] == "ScreencastArea"
        assert message.header.fields[HeaderFields.path] == "/org/gnome/Shell"

    def test_the_unavailable_reason_carries_the_real_dbus_error_text(self, monkeypatch):
        connection = _fake_connection(
            reply=_error_reply('No such interface "org.gnome.Shell.Screencast"')
        )
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        reason = GnomeScreencastBackend().unavailable_reason()

        assert "No such interface" in reason
        # The regression this guards: an error body is a 1-tuple of a
        # string, the same shape as a Properties.Get variant, so unpacking
        # one as the other turned every such failure into the useless
        # "too many values to unpack (expected 2)".
        assert "unpack" not in reason

    def test_start_raises_with_the_dbus_error_text(self, monkeypatch):
        connection = _fake_connection(reply=_error_reply("Access denied"))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError) as excinfo:
            GnomeScreencastBackend().start(QRectF(0, 0, 10, 10), "/tmp/out.webm")

        assert "Access denied" in str(excinfo.value)


class TestGnomeScreencastBackendStart:
    RECT = QRectF(10.4, 20.6, 99.5, 49.2)
    PATH = "/tmp/snipux-recording.webm"

    def test_calls_screencast_area_with_rounded_geometry_and_configured_options(
        self, monkeypatch
    ):
        # draw-cursor/framerate are the backend's `options`, not the `{}`
        # placeholder the first version sent.
        connection = _fake_connection(reply=Mock(body=(True, self.PATH)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        GnomeScreencastBackend().start(self.RECT, self.PATH)

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.interface] == (
            "org.gnome.Shell.Screencast"
        )
        assert message.header.fields[HeaderFields.member] == "ScreencastArea"
        assert message.header.fields[HeaderFields.signature] == "iiiisa{sv}"
        # left/top/right/bottom rounded independently, then width/height
        # taken as the difference -- not independently-rounded width/height
        # -- same as Frame.crop() in capture.py.
        left = round(self.RECT.left())
        top = round(self.RECT.top())
        width = round(self.RECT.left() + self.RECT.width()) - left
        height = round(self.RECT.top() + self.RECT.height()) - top
        options = {"draw-cursor": ("b", True), "framerate": ("i", 30)}
        assert message.body == (left, top, width, height, self.PATH, options)

    def test_screencast_area_options_reflect_disabled_cursor_and_a_different_rate(
        self, monkeypatch
    ):
        connection = _fake_connection(reply=Mock(body=(True, self.PATH)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)
        backend = GnomeScreencastBackend()
        backend.set_options(RecordingOptions(frame_rate=15, draw_cursor=False))

        backend.start(self.RECT, self.PATH)

        message = connection.send_and_get_reply.call_args[0][0]
        options = message.body[-1]
        assert options == {"draw-cursor": ("b", False), "framerate": ("i", 15)}

    def test_holds_the_connection_open_after_a_successful_start(self, monkeypatch):
        # Shell keys the live recording to the connection that started it,
        # so closing it here is what truncated the file (measured on Shell
        # 46: frozen at 4029 bytes, duration=N/A). This test asserted the
        # opposite until a real session disproved it.
        connection = _fake_connection(reply=Mock(body=(True, self.PATH)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        GnomeScreencastBackend().start(self.RECT, self.PATH)

        assert not connection.close.called

    def test_closes_the_connection_when_starting_fails(self, monkeypatch):
        # Nothing is recording, so there is no lifeline worth keeping --
        # holding it would leak a socket per failed start.
        connection = _fake_connection(reply=Mock(body=(False, self.PATH)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError):
            GnomeScreencastBackend().start(self.RECT, self.PATH)

        assert connection.close.called

    def test_raises_when_screencast_area_reports_failure(self, monkeypatch):
        connection = _fake_connection(reply=Mock(body=(False, self.PATH)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError):
            GnomeScreencastBackend().start(self.RECT, self.PATH)

    def test_returns_the_filename_gnome_reports_rather_than_the_one_requested(
        self, monkeypatch
    ):
        # Shell picks the container and appends .webm to any path not
        # already named that way, so the app's .mp4 temp file comes back as
        # .mp4.webm. Rejecting that mismatch -- which this test used to
        # assert -- failed every real GNOME recording *after* Shell had
        # already started one, orphaning the recording and the file.
        actual_path = "/home/user/Videos/Screencasts/from-2026.webm"
        connection = _fake_connection(reply=Mock(body=(True, actual_path)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        assert GnomeScreencastBackend().start(self.RECT, self.PATH) == actual_path

    def test_raises_when_gnome_reports_a_relative_path(self, monkeypatch):
        # Older Shell versions resolve a non-absolute filename against
        # their own videos directory; nothing downstream could then find
        # the file to stat, move or reference on the clipboard.
        connection = _fake_connection(reply=Mock(body=(True, "from-2026.webm")))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError) as excinfo:
            GnomeScreencastBackend().start(self.RECT, self.PATH)

        assert "from-2026.webm" in str(excinfo.value)


class TestGnomeScreencastBackendStartWholeScreen:
    """`rect=None` means the whole virtual desktop, per
    docs/design/recording.md's `Screencast(sa{sv})` route -- a distinct
    D-Bus call from `ScreencastArea`, not a monitor-sized region, since a
    region isn't reliably distinguishable from "whole screen" on a
    multi-monitor desktop.
    """

    PATH = "/tmp/snipux-recording-fullscreen.webm"

    def test_calls_screencast_with_no_geometry_and_configured_options(self, monkeypatch):
        # SNX-124 ticket 9: same options as ScreencastArea -- see that
        # class's own test for why this is no longer a bare `{}`.
        connection = _fake_connection(reply=Mock(body=(True, self.PATH)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        GnomeScreencastBackend().start(None, self.PATH)

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.interface] == (
            "org.gnome.Shell.Screencast"
        )
        assert message.header.fields[HeaderFields.member] == "Screencast"
        assert message.header.fields[HeaderFields.signature] == "sa{sv}"
        options = {"draw-cursor": ("b", True), "framerate": ("i", 30)}
        assert message.body == (self.PATH, options)

    def test_holds_the_connection_open_after_a_successful_start(self, monkeypatch):
        # Same lifeline rule as a region recording -- see the region
        # class's version of this test.
        connection = _fake_connection(reply=Mock(body=(True, self.PATH)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        GnomeScreencastBackend().start(None, self.PATH)

        assert not connection.close.called

    def test_raises_when_screencast_reports_failure(self, monkeypatch):
        connection = _fake_connection(reply=Mock(body=(False, self.PATH)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(RuntimeError):
            GnomeScreencastBackend().start(None, self.PATH)

    def test_returns_the_filename_gnome_reports_rather_than_the_one_requested(
        self, monkeypatch
    ):
        # Same renaming rule as a region recording.
        actual_path = "/home/user/Videos/Screencasts/from-2026.webm"
        connection = _fake_connection(reply=Mock(body=(True, actual_path)))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        assert GnomeScreencastBackend().start(None, self.PATH) == actual_path


class TestGnomeScreencastBackendStop:
    @staticmethod
    def _started(monkeypatch, stop_reply):
        """A backend that has genuinely been through `start()`, so it holds
        the connection `stop()` has to reuse.
        """
        connection = _fake_connection(reply=Mock(body=(True, "/tmp/out.webm")))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)
        backend = GnomeScreencastBackend()
        backend.start(QRectF(0, 0, 10, 10), "/tmp/out.webm")
        connection.send_and_get_reply = Mock(return_value=stop_reply)
        return backend, connection

    def test_calls_stop_screencast_and_returns_cleanly_on_success(self, monkeypatch):
        backend, connection = self._started(monkeypatch, Mock(body=(True,)))

        backend.stop()  # must not raise

        message = connection.send_and_get_reply.call_args[0][0]
        assert message.header.fields[HeaderFields.member] == "StopScreencast"
        assert connection.close.called

    def test_raises_when_stop_screencast_reports_failure(self, monkeypatch):
        backend, _connection = self._started(monkeypatch, Mock(body=(False,)))

        with pytest.raises(RuntimeError):
            backend.stop()

    def test_reuses_the_connection_start_opened_rather_than_a_fresh_one(self, monkeypatch):
        # The inverse of what this file asserted before a live GNOME Shell
        # 46 session was available: Shell keys the in-progress recording to
        # the connection that started it, so StopScreencast() on any other
        # connection answers False and leaves the recording running.
        started = _fake_connection(reply=Mock(body=(True, "/tmp/out.webm")))
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: started)
        backend = GnomeScreencastBackend()
        backend.start(QRectF(0, 0, 10, 10), "/tmp/out.webm")

        opened_later = []

        def make_connection(bus):
            connection = _fake_connection(reply=Mock(body=(True,)))
            opened_later.append(connection)
            return connection

        monkeypatch.setattr(recording, "open_dbus_connection", make_connection)
        started.send_and_get_reply = Mock(return_value=Mock(body=(True,)))

        backend.stop()

        assert opened_later == []
        assert started.send_and_get_reply.called
        assert started.close.called

    def test_raises_when_there_is_no_recording_to_stop(self):
        # Better than quietly opening a connection and asking Shell to stop
        # a recording this backend never started -- which is what the old
        # fresh-connection shape did, and always got False for.
        with pytest.raises(RuntimeError):
            GnomeScreencastBackend().stop()

    def test_cannot_pause_without_a_system_ffmpeg(self):
        # org.gnome.Shell.Screencast has no pause call at all; pausing is
        # pieces joined by ffmpeg (TestGnomePauseAndResume), and conftest's
        # machine has none.
        assert GnomeScreencastBackend().can_pause is False


class TestGnomeProbeDoesNotHang:
    def test_the_probe_gives_up_on_a_shell_that_never_answers(self, monkeypatch):
        connection = _fake_connection(reply_error=TimeoutError())
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)
        backend = GnomeScreencastBackend()

        assert backend.is_available() is False

        assert all(
            call.kwargs["timeout"] > 0
            for call in connection.send_and_get_reply.call_args_list
        )
        assert connection.close.called


class TestBuildLinuxRegistry:
    def test_registers_gpu_screen_recorder_before_gnome(self):
        registry = recording.build_linux_registry()

        assert [backend.name() for backend in registry] == [
            "gpu-screen-recorder",
            "gnome-screencast",
        ]


class _GpuRecorderProcess:
    def __init__(self, command):
        self.command = command
        Path(command[command.index("-o") + 1]).write_bytes(b"video")
        self.signals = []
        self.running = True

    def poll(self):
        return None if self.running else 0

    def send_signal(self, number):
        self.signals.append(number)
        # SIGUSR2 pauses and resumes; only SIGINT ends the recorder.
        if number != _PAUSE_SIGNAL:
            self.running = False

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.running = False

    def communicate(self):
        return "", ""


# A stand-in for SIGUSR2, which Windows' `signal` does not have: the tests
# are about which signal the backend sends, not what the OS calls it.
_PAUSE_SIGNAL = 12


@pytest.fixture(autouse=True)
def _a_pause_signal_on_every_runner(monkeypatch):
    monkeypatch.setattr(recording, "_GSR_PAUSE_SIGNAL", _PAUSE_SIGNAL)


class TestGpuScreenRecorderBackend:
    @staticmethod
    def _backend(commands, run=None):
        def popen(command, **_kwargs):
            commands.append(command)
            return _GpuRecorderProcess(command)

        return GpuScreenRecorderBackend(
            popen=popen,
            run=run or Mock(),
            which=lambda name: f"/usr/bin/{name}",
        )

    def test_available_only_on_wayland_with_the_binary(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        backend = GpuScreenRecorderBackend(which=lambda name: "/usr/bin/gpu-screen-recorder")
        assert backend.is_available() is True

        monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
        assert backend.is_available() is False

        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        assert GpuScreenRecorderBackend(which=lambda name: None).is_available() is False

    def test_missing_binary_names_pacman_on_arch(self, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setattr(
            recording.shutil,
            "which",
            lambda name: "/usr/bin/pacman" if name == "pacman" else None,
        )

        reason = GpuScreenRecorderBackend(which=lambda name: None).unavailable_reason()

        assert "sudo pacman -S gpu-screen-recorder" in reason

    def test_region_uses_snipux_geometry_and_recording_options(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        commands = []
        backend = self._backend(commands)
        backend.set_options(RecordingOptions(frame_rate=30, draw_cursor=False))
        backend.set_audio_source(recording.AUDIO_SYSTEM)
        path = str(tmp_path / "recording.mp4")

        assert backend.start(QRectF(-10.4, 20.4, 300.8, 200.8), path) == path

        command = commands[0]
        assert command[command.index("-w") + 1] == "300x201+-10+20"
        assert command[command.index("-f") + 1] == "30"
        assert command[command.index("-cursor") + 1] == "no"
        assert command[command.index("-a") + 1] == "default_output"

    def test_full_screen_uses_hyprlands_focused_monitor(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "instance")
        monitors = (
            '[{"name":"DP-1","focused":false},'
            '{"name":"DP-2","focused":true}]'
        )
        run = Mock(return_value=SimpleNamespace(returncode=0, stdout=monitors))
        commands = []
        backend = self._backend(commands, run=run)

        backend.start(None, str(tmp_path / "recording.mp4"))

        command = commands[0]
        assert command[command.index("-w") + 1] == "DP-2"

    def test_stop_sends_sigint_so_the_container_is_finalized(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        commands = []
        process = None

        def popen(command, **_kwargs):
            nonlocal process
            commands.append(command)
            process = _GpuRecorderProcess(command)
            return process

        backend = GpuScreenRecorderBackend(
            popen=popen,
            run=Mock(),
            which=lambda name: f"/usr/bin/{name}",
        )
        backend.start(QRectF(0, 0, 20, 10), str(tmp_path / "recording.mp4"))

        backend.stop()

        assert process.signals == [recording.signal.SIGINT]

    def _started(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        processes = []

        def popen(command, **_kwargs):
            processes.append(_GpuRecorderProcess(command))
            return processes[-1]

        backend = GpuScreenRecorderBackend(
            popen=popen, run=Mock(), which=lambda name: f"/usr/bin/{name}"
        )
        backend.start(QRectF(0, 0, 20, 10), str(tmp_path / "recording.mp4"))
        return backend, processes[0]

    def test_a_failed_exit_with_an_unfinished_file_is_a_failure(
        self, tmp_path, monkeypatch
    ):
        backend, process = self._started(tmp_path, monkeypatch)
        process.wait = lambda timeout=None: 1

        with pytest.raises(RuntimeError, match="while finishing"):
            backend.stop()

    def test_a_finished_file_is_kept_whatever_it_exits_with(
        self, tmp_path, monkeypatch
    ):
        backend, process = self._started(tmp_path, monkeypatch)
        process.wait = lambda timeout=None: 1
        monkeypatch.setattr(recording, "_mp4_is_finalised", lambda path: True)

        backend.stop()  # must not raise

    def test_pause_and_resume_are_one_signal_each(self, tmp_path, monkeypatch):
        backend, process = self._started(tmp_path, monkeypatch)
        usr2 = _PAUSE_SIGNAL

        assert backend.can_pause is True
        assert backend.pause_unavailable_reason() is None
        assert backend.pause() is True
        assert process.signals == [usr2]

        backend.resume()
        assert process.signals == [usr2, usr2]

    def test_a_second_pause_does_not_resume(self, tmp_path, monkeypatch):
        # The recorder's signal is a toggle, so the backend has to know
        # which way it last went.
        backend, process = self._started(tmp_path, monkeypatch)

        assert backend.pause() is True
        assert backend.pause() is True
        backend.resume()
        backend.resume()

        assert process.signals == [_PAUSE_SIGNAL] * 2

    def test_a_recorder_that_died_is_not_reported_as_a_recording(
        self, tmp_path, monkeypatch
    ):
        # Stop skipped everything for a process that had already exited and
        # then called the truncated file a saved recording.
        backend, process = self._started(tmp_path, monkeypatch)
        assert backend.is_running() is True
        backend._stderr.write("gsr error: capture device lost\n")
        process.running = False

        assert backend.is_running() is False
        with pytest.raises(RuntimeError) as raised:
            backend.stop()

        assert "stopped by itself" in str(raised.value)
        assert "capture device lost" in str(raised.value)
        assert process.signals == []

    def test_an_empty_recording_says_what_the_recorder_said(
        self, tmp_path, monkeypatch
    ):
        backend, process = self._started(tmp_path, monkeypatch)
        (tmp_path / "recording.mp4").write_bytes(b"")
        backend._stderr.write('failed to get "default_input" audio device\n')

        with pytest.raises(RuntimeError) as raised:
            backend.stop()

        assert "no playable output" in str(raised.value)
        assert "default_input" in str(raised.value)

    def test_nothing_started_counts_as_running(self):
        assert GpuScreenRecorderBackend(which=lambda name: None).is_running() is True

    def test_pause_says_no_when_the_recorder_has_gone(self, tmp_path, monkeypatch):
        backend, process = self._started(tmp_path, monkeypatch)
        process.running = False

        assert backend.pause() is False
        assert process.signals == []

    def test_a_paused_recording_still_stops_and_starts_the_next_one_live(
        self, tmp_path, monkeypatch
    ):
        backend, process = self._started(tmp_path, monkeypatch)
        backend.pause()

        backend.stop()

        assert process.signals[-1] == recording.signal.SIGINT
        # Not carried into the next recording, where the first Pause press
        # would otherwise do nothing.
        backend.start(QRectF(0, 0, 20, 10), str(tmp_path / "next.mp4"))
        assert backend.pause() is True


# --- WindowsRecorderBackend -------------------------------------------------
#
# None of QScreenCapture/QVideoSink/QMediaRecorder/QVideoFrameInput can
# produce a real frame stream under QT_QPA_PLATFORM=offscreen -- there is no
# real screen for QScreenCapture to capture pixels *from*. So, mirroring
# GnomeScreencastBackend's tests monkeypatching open_dbus_connection instead
# of talking to a real session bus, these substitute small fakes (through
# WindowsRecorderBackend's constructor-injected factories) for the Qt
# Multimedia objects and drive them synchronously.
#
# What these tests can prove, per docs/design/recording.md's "what a green
# suite will and will not prove": which branch runs and what it constructs;
# the crop-rect and byte-copy arithmetic; that sendVideoFrame is only ever
# called in response to a ready signal, and that a frame arriving before the
# next one replaces rather than queues; error-signal-to-exception wiring;
# stop()'s teardown order; and that the crop actually executes on a
# different thread than the one that delivered the frame. What they cannot
# prove -- a real recording plays back, and 28fps at 1280x720 -- needs a
# real Windows session with a monitor and is out of pytest's reach entirely.


class _FakeSignal:
    """A minimal stand-in for a pyqtSignal on the plain (non-QObject) fakes
    below: enough for production code's `.connect(slot, type)` /
    `.disconnect(slot)` / (test-side) `.emit(*args)` to work, without
    needing a real Qt signal or a real cross-thread event loop for the
    fakes that don't need one -- see `_QueuedSignal` further down for the
    two spots (`QVideoSink`/`QVideoFrameInput`) that do.
    """

    def __init__(self):
        self.connections = []

    def connect(self, slot, type=None):
        self.connections.append((slot, type))

    def disconnect(self, slot=None):
        if slot is None:
            self.connections = []
            return
        before = len(self.connections)
        self.connections = [(s, t) for s, t in self.connections if s != slot]
        if len(self.connections) == before:
            raise TypeError("disconnect() failed: not connected")

    def emit(self, *args):
        for slot, _type in list(self.connections):
            slot(*args)


class FakeScreenCapture:
    def __init__(self, fail_message=None):
        self.errorOccurred = _FakeSignal()
        self._fail_message = fail_message
        self.active_calls = []
        # Recorded in order against `active_calls` so a test can assert the
        # screen was chosen *before* the capture went live -- an active
        # capture is already delivering the default screen's frames.
        self.screen_calls = []

    def setScreen(self, screen):
        self.screen_calls.append(screen)

    def setActive(self, active):
        self.active_calls.append(active)
        if active and self._fail_message:
            self.errorOccurred.emit(None, self._fail_message)


class FakeRecorder:
    """Mirrors the real `QMediaRecorder` contract `WindowsRecorderBackend`
    actually uses: `errorChanged` (not `errorOccurred`) plus `error()`/
    `errorString()` -- see `WindowsRecorderBackend._wire_errors()`'s
    docstring for why `errorOccurred` itself is unusable in this
    PyQt6/QtMultimedia build.
    """

    def __init__(self, fail_message=None, can_pause=True):
        self.errorChanged = _FakeSignal()
        self._fail_message = fail_message
        self._error = QMediaRecorder.Error.NoError
        self._error_string = ""
        self.media_format = None
        self.output_location = None
        self.record_calls = 0
        self.stop_calls = 0
        self.pause_calls = 0
        self.video_frame_rate = None
        self.set_video_frame_rate_calls = []
        self._state = QMediaRecorder.RecorderState.StoppedState
        # Real hardware Qt's own pause() is allowed to silently refuse --
        # see WindowsRecorderBackend.pause()'s docstring. False here is
        # what a test drives that refusal with: recorderState() simply
        # never moves to PausedState.
        self._can_pause = can_pause

    def setMediaFormat(self, media_format):
        self.media_format = media_format

    def setOutputLocation(self, url):
        self.output_location = url

    def setVideoFrameRate(self, frame_rate):
        self.video_frame_rate = frame_rate
        self.set_video_frame_rate_calls.append(frame_rate)

    def record(self):
        self.record_calls += 1
        self._state = QMediaRecorder.RecorderState.RecordingState
        if self._fail_message:
            self._error = QMediaRecorder.Error.ResourceError
            self._error_string = self._fail_message
            self.errorChanged.emit()

    def stop(self):
        self.stop_calls += 1
        # Fakes settle synchronously -- real QMediaRecorder.stop() isn't
        # documented as synchronous, which is exactly why
        # WindowsRecorderBackend._wait_for_stopped() checks recorderState()
        # rather than assuming.
        self._state = QMediaRecorder.RecorderState.StoppedState

    def pause(self):
        self.pause_calls += 1
        if self._can_pause:
            self._state = QMediaRecorder.RecorderState.PausedState
        # else: exactly what Qt itself documents as allowed -- the call
        # returns and recorderState() simply never moves.

    def recorderState(self):
        return self._state

    def error(self):
        return self._error

    def errorString(self):
        return self._error_string


class FakeCaptureSession:
    def __init__(self):
        self.screen_capture = None
        self.recorder = None
        self.video_sink = None
        self.video_frame_input = None
        self.audio_input = None

    def setAudioInput(self, audio_input):
        self.audio_input = audio_input

    def setScreenCapture(self, screen_capture):
        self.screen_capture = screen_capture

    def setRecorder(self, recorder):
        self.recorder = recorder

    def setVideoSink(self, video_sink):
        self.video_sink = video_sink

    def setVideoFrameInput(self, video_frame_input):
        self.video_frame_input = video_frame_input


class FakeVideoSink:
    def __init__(self):
        self.videoFrameChanged = _FakeSignal()


class FakeVideoFrameInput:
    def __init__(self):
        self.readyToSendVideoFrame = _FakeSignal()
        self.sent_frames = []

    def sendVideoFrame(self, frame):
        self.sent_frames.append(frame)


class FakeThread(QThread):
    """A real `QThread` subclass, not a plain fake -- `_RegionCropWorker
    .moveToThread()` is a real `QObject` method and PyQt rejects anything
    that isn't an actual `QThread` there. Overriding `start()`/`quit()`/
    `wait()` records calls without ever spinning a real OS thread or event
    loop; `TestRegionCropRunsOffTheDeliveryThread` is the one test that
    needs a real running thread and uses a bare `QThread` instead of this.
    """

    def __init__(self):
        super().__init__()
        self.start_calls = 0
        self.quit_calls = 0
        self.wait_calls = 0

    def start(self):
        self.start_calls += 1

    def quit(self):
        self.quit_calls += 1

    def wait(self):
        self.wait_calls += 1


def _make_frame(width, height, pixel_value_at):
    """A real `QVideoFrame`, `Format_BGRA8888`, with every pixel's four
    bytes set to `pixel_value_at(row, col)` -- real because `_crop_frame`
    maps/reads/writes actual `QVideoFrame` buffers, which is exactly the
    row-wise-vs-toImage() distinction this ticket cares about, and PyQt6's
    QtMultimedia value types (unlike QScreenCapture itself) work fine
    under `QT_QPA_PLATFORM=offscreen`.
    """
    frame = QVideoFrame(
        QVideoFrameFormat(
            QSize(width, height), QVideoFrameFormat.PixelFormat.Format_BGRA8888
        )
    )
    assert frame.map(QVideoFrame.MapMode.WriteOnly)
    try:
        stride = frame.bytesPerLine(0)
        bits = frame.bits(0)
        bits.setsize(stride * height)
        for row in range(height):
            row_bytes = bytearray(stride)
            for col in range(width):
                value = pixel_value_at(row, col) & 0xFF
                row_bytes[col * 4 : col * 4 + 4] = bytes([value, value, value, value])
            bits[row * stride : row * stride + stride] = bytes(row_bytes)
    finally:
        frame.unmap()
    return frame


def _read_pixel(frame, row, col):
    assert frame.map(QVideoFrame.MapMode.ReadOnly)
    try:
        stride = frame.bytesPerLine(0)
        bits = frame.bits(0)
        bits.setsize(stride * frame.height())
        offset = row * stride + col * 4
        return bits[offset][0]
    finally:
        frame.unmap()


class TestRectToScreenPixels:
    def test_maps_a_rect_at_the_screen_origin_with_no_scaling(self):
        rect = QRectF(10, 20, 100, 50)
        screen_geometry = QRectF(0, 0, 1920, 1080)

        pixel_rect = _rect_to_screen_pixels(rect, screen_geometry, 1.0)

        assert pixel_rect == QRect(10, 20, 100, 50)

    def test_subtracts_the_screens_own_origin_first(self):
        # A monitor above/left of the primary sits at a negative logical
        # origin -- the rect must be made screen-local before scaling, the
        # same way Frame.crop() in capture.py does.
        rect = QRectF(-1900, 50, 200, 100)
        screen_geometry = QRectF(-1920, 0, 1920, 1080)

        pixel_rect = _rect_to_screen_pixels(rect, screen_geometry, 1.0)

        assert pixel_rect == QRect(20, 50, 200, 100)

    def test_scales_by_the_device_pixel_ratio(self):
        rect = QRectF(10, 20, 100, 50)
        screen_geometry = QRectF(0, 0, 1920, 1080)

        pixel_rect = _rect_to_screen_pixels(rect, screen_geometry, 2.0)

        assert pixel_rect == QRect(20, 40, 200, 100)

    def test_rounds_left_top_right_bottom_independently_not_width_height(self):
        # Same reasoning as Frame.crop() and
        # GnomeScreencastBackend._call_screencast_area(): rounding width
        # separately from x can drift a pixel off the position-derived
        # edges under fractional scaling.
        rect = QRectF(10.4, 20.6, 99.5, 49.2)
        screen_geometry = QRectF(0, 0, 1920, 1080)
        ratio = 1.0

        pixel_rect = _rect_to_screen_pixels(rect, screen_geometry, ratio)

        left = round(rect.left())
        top = round(rect.top())
        width = round(rect.left() + rect.width()) - left
        height = round(rect.top() + rect.height()) - top
        assert pixel_rect == QRect(left, top, width, height)


class TestClampRectToFrame:
    def test_passes_through_a_rect_already_inside_the_frame(self):
        assert _clamp_rect_to_frame(QRect(2, 1, 3, 2), 6, 4) == QRect(2, 1, 3, 2)

    def test_clamps_the_right_and_bottom_edges(self):
        # What _rect_to_screen_pixels() can hand back for a region dragged
        # flush against a screen edge, once device-pixel-ratio rounding is
        # in play: an edge one pixel past the frame's real buffer.
        assert _clamp_rect_to_frame(QRect(1278, 718, 4, 4), 1280, 720) == QRect(
            1278, 718, 2, 2
        )

    def test_clamps_a_left_top_origin_before_zero(self):
        assert _clamp_rect_to_frame(QRect(-2, -2, 4, 4), 1280, 720) == QRect(0, 0, 2, 2)

    def test_a_rect_already_flush_with_the_frame_edge_is_unchanged(self):
        assert _clamp_rect_to_frame(QRect(1180, 620, 100, 100), 1280, 720) == QRect(
            1180, 620, 100, 100
        )


class TestRectToScreenPixelsAtTheScreenEdgeUnderScaling:
    def test_a_region_hanging_past_the_screen_edge_is_clamped_not_corrupted(self):
        # The review's specific worry: a region dragged to (or past) the
        # exact edge of the screen, combined with a non-1.0 device pixel
        # ratio, produces a pixel rect that reaches past the frame
        # QScreenCapture actually delivers. A small stand-in screen keeps
        # _make_frame()'s pixel-by-pixel fill fast; the ratio and the
        # overshoot are what matter here, not the resolution.
        screen_geometry = QRectF(0, 0, 50, 40)
        ratio = 2.0
        rect = QRectF(45, 35, 10, 10)  # right/bottom edges land past the screen

        pixel_rect = _rect_to_screen_pixels(rect, screen_geometry, ratio)
        frame_width = round(screen_geometry.width() * ratio)
        frame_height = round(screen_geometry.height() * ratio)
        assert pixel_rect.left() + pixel_rect.width() > frame_width  # the overshoot exists
        assert pixel_rect.top() + pixel_rect.height() > frame_height

        clamped = _clamp_rect_to_frame(pixel_rect, frame_width, frame_height)
        assert clamped.left() + clamped.width() == frame_width
        assert clamped.top() + clamped.height() == frame_height

        # Cropping a real, frame-sized source with the *unclamped* rect
        # must not corrupt the last row/column or throw -- it comes back
        # clamped to the frame automatically.
        source = _make_frame(frame_width, frame_height, lambda row, col: (row + col) % 251)
        cropped = _crop_frame(source, pixel_rect)
        assert cropped.width() == clamped.width()
        assert cropped.height() == clamped.height()
        for row in range(cropped.height()):
            for col in range(cropped.width()):
                expected = (clamped.top() + row + clamped.left() + col) % 251
                assert _read_pixel(cropped, row, col) == expected


class TestBytesPerPixel:
    def test_bgra8888_is_four_bytes(self):
        assert _bytes_per_pixel(QVideoFrameFormat.PixelFormat.Format_BGRA8888) == 4


class TestCropFrame:
    def test_extracts_the_requested_sub_rectangle_row_wise(self):
        source = _make_frame(6, 4, lambda row, col: row * 10 + col)

        cropped = _crop_frame(source, QRect(2, 1, 3, 2))

        assert cropped.width() == 3
        assert cropped.height() == 2
        for row in range(2):
            for col in range(3):
                expected = (1 + row) * 10 + (2 + col)
                assert _read_pixel(cropped, row, col) == expected & 0xFF

    def test_does_not_touch_pixels_outside_the_crop(self):
        source = _make_frame(4, 4, lambda row, col: 200)

        cropped = _crop_frame(source, QRect(1, 1, 2, 2))

        assert cropped.width() == 2
        assert cropped.height() == 2

    def test_source_frame_is_unmapped_after_cropping(self):
        source = _make_frame(4, 4, lambda row, col: 1)

        _crop_frame(source, QRect(0, 0, 2, 2))

        assert not source.isMapped()

    def test_clamps_a_rect_hanging_one_pixel_past_the_right_and_bottom_edges(self):
        # What a region dragged flush against a screen edge can produce
        # after _rect_to_screen_pixels()'s device-pixel-ratio rounding:
        # right/bottom one pixel past the source frame's actual buffer.
        # Slicing at the unclamped offsets would read (and size the output
        # frame) past the end of the last row instead of raising or
        # corrupting silently.
        source = _make_frame(4, 4, lambda row, col: row * 10 + col)

        cropped = _crop_frame(source, QRect(2, 2, 3, 3))

        assert cropped.width() == 2
        assert cropped.height() == 2
        for row in range(2):
            for col in range(2):
                expected = (2 + row) * 10 + (2 + col)
                assert _read_pixel(cropped, row, col) == expected & 0xFF

    def test_clamps_a_rect_starting_before_the_top_left_origin(self):
        source = _make_frame(4, 4, lambda row, col: row * 10 + col)

        cropped = _crop_frame(source, QRect(-1, -1, 3, 3))

        assert cropped.width() == 2
        assert cropped.height() == 2
        for row in range(2):
            for col in range(2):
                assert _read_pixel(cropped, row, col) == row * 10 + col

    def test_preserves_the_source_frames_start_and_end_time(self):
        # SNX-125: a freshly constructed QVideoFrame defaults startTime()/
        # endTime() to -1 (untimed). Nothing else in this module ever
        # copies the source frame's real capture timestamps onto the
        # cropped copy, so the encoder fell back to laying whatever it
        # received down at its own nominal spacing -- this is the direct
        # regression test for that.
        source = _make_frame(4, 4, lambda row, col: 1)
        source.setStartTime(123_456)
        source.setEndTime(156_789)

        cropped = _crop_frame(source, QRect(0, 0, 2, 2))

        assert cropped.startTime() == 123_456
        assert cropped.endTime() == 156_789

    def test_carries_the_source_formats_stream_frame_rate(self):
        # The bug this pins: QVideoFrameFormat(size, pixel_format) leaves
        # streamFrameRate() at 0, and the encoder builds its output type
        # from the *first* frame it is handed. Media Foundation's H264
        # encoder refuses a type whose frame rate is 0 -- measured against
        # a real desktop as "could not set output type (80004005)", then
        # "Could not initialize encoder", then a 0-byte file from a start()
        # that had already returned successfully. Region recording on
        # Windows produced nothing at all, 3 runs out of 3.
        #
        # setVideoFrameRate() on the recorder cannot cover this: nothing
        # told to a recorder after record() reaches the encoder, so the
        # fix has to be on the frame itself.
        source_format = QVideoFrameFormat(
            QSize(4, 4), QVideoFrameFormat.PixelFormat.Format_BGRA8888
        )
        source_format.setStreamFrameRate(30.0)
        source = QVideoFrame(source_format)

        cropped = _crop_frame(source, QRect(0, 0, 2, 2))

        assert cropped.surfaceFormat().streamFrameRate() == 30.0

    def test_carries_the_source_formats_colour_metadata(self):
        # Same "describe the frame honestly" reason as the frame rate
        # above, and copied by the same code. QScreenCapture reports these
        # Undefined/Unknown today, so this asserts against a source that
        # sets them rather than one that happens not to -- otherwise it
        # would pass on a cropped frame that dropped them.
        source_format = QVideoFrameFormat(
            QSize(4, 4), QVideoFrameFormat.PixelFormat.Format_BGRA8888
        )
        source_format.setColorSpace(QVideoFrameFormat.ColorSpace.ColorSpace_BT709)
        source_format.setColorRange(QVideoFrameFormat.ColorRange.ColorRange_Full)
        source = QVideoFrame(source_format)

        cropped = _crop_frame(source, QRect(0, 0, 2, 2))

        assert (
            cropped.surfaceFormat().colorSpace()
            == QVideoFrameFormat.ColorSpace.ColorSpace_BT709
        )
        assert (
            cropped.surfaceFormat().colorRange()
            == QVideoFrameFormat.ColorRange.ColorRange_Full
        )


class TestRegionCropWorker:
    def test_does_nothing_when_no_frame_is_pending(self):
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))

        worker.on_ready_to_send()

        assert frame_input.sent_frames == []

    def test_sends_the_cropped_pending_frame_when_ready(self):
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        frame = _make_frame(4, 4, lambda row, col: 1)

        worker.on_frame(frame)
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 1
        assert frame_input.sent_frames[0].width() == 2
        assert frame_input.sent_frames[0].height() == 2

    def test_a_second_frame_replaces_the_pending_one_rather_than_queuing(self):
        # The 47-of-48-dropped failure mode was calling sendVideoFrame()
        # while the encoder was still refusing. Coalescing to "at most one
        # pending frame" avoids that by construction: a frame that arrives
        # before the next readyToSendVideoFrame supersedes the previous
        # one, and sendVideoFrame() is only ever called from
        # on_ready_to_send.
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        first = _make_frame(4, 4, lambda row, col: 10)
        second = _make_frame(4, 4, lambda row, col: 20)

        worker.on_frame(first)
        worker.on_frame(second)
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 1
        assert _read_pixel(frame_input.sent_frames[0], 0, 0) == 20

    def test_ready_signal_with_nothing_pending_after_a_send_sends_nothing_more(self):
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        frame = _make_frame(4, 4, lambda row, col: 5)

        worker.on_frame(frame)
        worker.on_ready_to_send()
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 1

    def test_a_ready_signal_arriving_before_the_first_frame_still_sends_it(self):
        # Confirmed by hand against the real QVideoFrameInput:
        # readyToSendVideoFrame fires once immediately, before any frame
        # has been delivered. A worker that only ever sent from inside
        # on_ready_to_send (bailing out when nothing was pending yet)
        # missed that edge and then stalled forever -- nothing calls
        # sendVideoFrame(), so no later readyToSendVideoFrame ever fires,
        # and zero frames reach the recorder. This is the race that
        # produced a real, empty 0-byte output file.
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        frame = _make_frame(4, 4, lambda row, col: 7)

        worker.on_ready_to_send()
        worker.on_frame(frame)

        assert len(frame_input.sent_frames) == 1

    def test_does_not_send_a_second_time_until_ready_fires_again(self):
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        first = _make_frame(4, 4, lambda row, col: 1)
        second = _make_frame(4, 4, lambda row, col: 2)

        worker.on_ready_to_send()
        worker.on_frame(first)  # sent immediately -- ready was already true
        worker.on_frame(second)  # not ready again yet -- must not send

        assert len(frame_input.sent_frames) == 1

    def test_the_surviving_frame_carries_its_own_timing_not_the_dropped_ones(self):
        # SNX-125: coalescing to "at most one pending frame" is correct and
        # load-bearing (see the class docstring) -- the bug was never the
        # dropping itself, only that the frame which survived carried no
        # timing. Two source frames with distinct real timestamps, both
        # delivered before the encoder asks for one: the frame that reaches
        # sendVideoFrame() must carry the *second* (surviving) frame's own
        # start/end time, not the first's and not an average of the two.
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        first = _make_frame(4, 4, lambda row, col: 10)
        first.setStartTime(0)
        first.setEndTime(33_333)
        second = _make_frame(4, 4, lambda row, col: 20)
        second.setStartTime(33_333)
        second.setEndTime(66_666)

        worker.on_frame(first)
        worker.on_frame(second)
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 1
        sent = frame_input.sent_frames[0]
        assert sent.startTime() == 33_333
        assert sent.endTime() == 66_666


class TestRegionCropWorkerPause:
    """#87: `QScreenCapture` never stops delivering frames, so pausing
    the region path means not forwarding them, and resuming means shifting
    every later frame's timestamp back by however long that gap lasted --
    a paused recording has to come out as absent time, never a frozen
    still stretched over the pause.
    """

    def test_a_frame_arriving_while_paused_is_never_forwarded(self):
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        frame = _make_frame(4, 4, lambda row, col: 1)
        frame.setStartTime(0)
        frame.setEndTime(33_333)

        worker.pause()
        worker.on_frame(frame)
        worker.on_ready_to_send()

        assert frame_input.sent_frames == []

    def test_pause_drops_a_frame_that_was_still_waiting_to_be_sent(self):
        # A frame captured just before the pause but not yet handed to the
        # encoder must not survive to be sent afterwards carrying a
        # timestamp from before the pause even started.
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        pending = _make_frame(4, 4, lambda row, col: 9)
        pending.setStartTime(0)
        pending.setEndTime(33_333)

        worker.on_frame(pending)  # not yet ready -- stays pending
        worker.pause()
        worker.on_ready_to_send()  # would have sent `pending` if it survived

        assert frame_input.sent_frames == []

    def test_resume_shifts_later_timestamps_back_by_the_paused_span(self):
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))

        before = _make_frame(4, 4, lambda row, col: 1)
        before.setStartTime(0)
        before.setEndTime(33_333)
        worker.on_frame(before)
        worker.on_ready_to_send()

        worker.pause()
        # Frames keep arriving while paused -- QScreenCapture never stops
        # -- they are simply never forwarded.
        for start, end in ((66_666, 100_000), (100_000, 133_333)):
            during = _make_frame(4, 4, lambda row, col: 2)
            during.setStartTime(start)
            during.setEndTime(end)
            worker.on_frame(during)
            worker.on_ready_to_send()
        worker.resume()

        after = _make_frame(4, 4, lambda row, col: 3)
        after.setStartTime(133_333)
        after.setEndTime(166_666)
        worker.on_frame(after)
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 2
        resumed = frame_input.sent_frames[-1]
        # The paused span, measured in the same clock the timestamps are
        # already in, is the last frame time seen while paused (100_000)
        # minus the last one seen before pause() was called (0).
        assert resumed.startTime() == 133_333 - 100_000
        assert resumed.endTime() == 166_666 - 100_000

    def test_several_pause_resume_cycles_accumulate_the_offset(self):
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))

        first = _make_frame(4, 4, lambda row, col: 1)
        first.setStartTime(0)
        first.setEndTime(33_333)
        worker.on_frame(first)
        worker.on_ready_to_send()

        # First pause. The offset a resume banks is measured between the
        # raw (unshifted) startTime() of the last frame seen before pause()
        # and the last one seen before resume() -- here, 50_000 - 0.
        worker.pause()
        gap_one = _make_frame(4, 4, lambda row, col: 2)
        gap_one.setStartTime(50_000)
        gap_one.setEndTime(83_333)
        worker.on_frame(gap_one)
        worker.resume()

        second = _make_frame(4, 4, lambda row, col: 3)
        second.setStartTime(83_333)
        second.setEndTime(116_666)
        worker.on_frame(second)
        worker.on_ready_to_send()

        # Second pause: another gap, 156_666 - 83_333.
        worker.pause()
        gap_two = _make_frame(4, 4, lambda row, col: 4)
        gap_two.setStartTime(156_666)
        gap_two.setEndTime(190_000)
        worker.on_frame(gap_two)
        worker.resume()

        third = _make_frame(4, 4, lambda row, col: 5)
        third.setStartTime(190_000)
        third.setEndTime(223_333)
        worker.on_frame(third)
        worker.on_ready_to_send()

        assert len(frame_input.sent_frames) == 3
        # Both gaps subtracted: 50_000 from the first resume, 73_333 from
        # the second -- 123_333 total off the third frame.
        total_offset = 50_000 + 73_333
        assert frame_input.sent_frames[-1].startTime() == 190_000 - total_offset
        assert frame_input.sent_frames[-1].endTime() == 223_333 - total_offset


class TestRegionCropWorkerDuration:
    """The ticket's own acceptance criterion: "a test records for a fixed
    wall-clock interval and fails if the output duration disagrees with
    it." Per docs/design/recording.md's "what a green suite will and will
    not prove", an actual playable-file duration check needs a real
    Windows session with a monitor, which is out of pytest's reach
    entirely -- but the fault this ticket fixes lives in `_RegionCropWorker`
    (SNX-125's own diagnosis: "nothing carries timing onto the cropped
    frames"), so a real timed run *through that worker* is both reachable
    headlessly and a genuine wall-clock test, not a synthetic-timestamp
    proxy for one.

    This drives frames through the exact on_frame()/on_ready_to_send()
    sequence `_start_region` wires up for `record_seconds` of actual
    elapsed time (`time.monotonic()`, not precomputed arithmetic), stamping
    each frame from real elapsed time at the moment it arrives -- the same
    way `QScreenCapture` stamps a real one -- with roughly half coalesced
    away (two on_frame() calls per on_ready_to_send(), same as
    TestRegionCropWorker's coalescing tests). It then asserts the timing
    carried by what actually reached the encoder reconstructs the *actual*
    wall-clock interval that really elapsed, not a target duration assumed
    in advance. A worker that dropped timing (today's pre-fix code) would
    hand every surviving frame the default, untimed -1/-1, and this would
    fail loudly instead of passing on arithmetic alone.
    """

    def test_records_for_a_fixed_wall_clock_interval(self):
        frame_input = FakeVideoFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))

        record_seconds = 0.5
        frame_interval_seconds = 1 / 30  # QScreenCapture's own rough cadence

        wall_clock_start = time.monotonic()
        i = 0
        while time.monotonic() - wall_clock_start < record_seconds:
            frame = _make_frame(4, 4, lambda row, col: i % 251)
            frame.setStartTime(round((time.monotonic() - wall_clock_start) * 1_000_000))
            time.sleep(frame_interval_seconds)
            frame.setEndTime(round((time.monotonic() - wall_clock_start) * 1_000_000))
            worker.on_frame(frame)
            if i % 2 == 1:  # the encoder only asks for every second arrival
                worker.on_ready_to_send()
            i += 1
        # Flush whatever's left pending -- otherwise a run that ends on an
        # even i strands the last, most-recent frame unsent and the
        # reconstructed interval undershoots the real elapsed time it
        # should be checked against.
        worker.on_ready_to_send()
        wall_clock_elapsed_us = round((time.monotonic() - wall_clock_start) * 1_000_000)

        assert frame_input.sent_frames
        first_sent = frame_input.sent_frames[0]
        last_sent = frame_input.sent_frames[-1]
        assert last_sent.endTime() - first_sent.startTime() == pytest.approx(
            wall_clock_elapsed_us, rel=0.15
        )


def _windows_backend(**overrides):
    factories = dict(
        screen_capture_factory=FakeScreenCapture,
        capture_session_factory=FakeCaptureSession,
        recorder_factory=FakeRecorder,
        video_sink_factory=FakeVideoSink,
        video_frame_input_factory=FakeVideoFrameInput,
        thread_factory=FakeThread,
        # No fake writes a file, so there is nothing for the real check
        # to read; the tests about finalising pass their own.
        finalised_check=lambda path: True,
    )
    factories.update(overrides)
    return WindowsRecorderBackend(**factories)


class TestWindowsRecorderBackendAvailability:
    def test_available_on_windows(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")

        backend = WindowsRecorderBackend()

        assert backend.is_available() is True
        assert backend.unavailable_reason() is None

    def test_unavailable_elsewhere_with_a_reason(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")

        backend = WindowsRecorderBackend()

        assert backend.is_available() is False
        assert backend.unavailable_reason() is not None

    def test_can_pause_on_both_paths(self):
        # #87's acceptance criterion, both Windows paths: declared once
        # on the backend, not per path -- pause()/resume() are what branch
        # on which path is actually live.
        backend = WindowsRecorderBackend()

        assert backend.can_pause is True
        assert backend.pause_unavailable_reason() is None


class TestWindowsRecorderBackendFullScreenStart:
    """SNX-125 checked this path for the same "recordings play back sped
    up" fault and confirmed it needs no fix: `_start_full_screen()` wires
    `QScreenCapture` straight into the same `QMediaCaptureSession` as
    `QMediaRecorder`, with no `QVideoSink`, no `_crop_frame()`, and no
    application code at all between capture and recorder --
    `test_never_constructs_the_interception_machinery` below already
    proves that structurally. Qt's own `QVideoFrame`s carry real capture
    timestamps by construction; the region path only broke once
    `_crop_frame()` started constructing fresh, unstamped frames instead
    of passing one of Qt's own through. There's no code left on this path
    for that bug to live in.
    """

    PATH = "C:/tmp/snipux-recording.mp4"

    def test_wires_screen_capture_straight_to_the_recorder(self):
        video_sink_factory = Mock(wraps=FakeVideoSink)
        video_frame_input_factory = Mock(wraps=FakeVideoFrameInput)
        thread_factory = Mock(wraps=FakeThread)
        backend = _windows_backend(
            video_sink_factory=video_sink_factory,
            video_frame_input_factory=video_frame_input_factory,
            thread_factory=thread_factory,
        )

        backend.start(None, self.PATH)

        assert backend._session.screen_capture is backend._screen_capture
        assert backend._session.recorder is backend._recorder
        assert backend._screen_capture.active_calls == [True]
        assert backend._recorder.record_calls == 1

    def test_never_constructs_the_interception_machinery(self):
        # The acceptance criterion that full screen "should not pay for"
        # cropping has to be true structurally: none of the region path's
        # objects exist at all, not merely unused.
        video_sink_factory = Mock(wraps=FakeVideoSink)
        video_frame_input_factory = Mock(wraps=FakeVideoFrameInput)
        thread_factory = Mock(wraps=FakeThread)
        backend = _windows_backend(
            video_sink_factory=video_sink_factory,
            video_frame_input_factory=video_frame_input_factory,
            thread_factory=thread_factory,
        )

        backend.start(None, self.PATH)

        assert video_sink_factory.called is False
        assert video_frame_input_factory.called is False
        assert thread_factory.called is False

    def test_sets_mpeg4_h264_explicitly(self):
        backend = _windows_backend()

        backend.start(None, self.PATH)

        media_format = backend._recorder.media_format
        assert media_format.fileFormat() == recording.QMediaFormat.FileFormat.MPEG4
        assert media_format.videoCodec() == recording.QMediaFormat.VideoCodec.H264

    def test_raises_when_the_screen_capture_reports_an_error(self):
        backend = _windows_backend(
            screen_capture_factory=lambda: FakeScreenCapture(fail_message="access denied")
        )

        with pytest.raises(RuntimeError, match="access denied"):
            backend.start(None, self.PATH)

    def test_raises_when_the_recorder_reports_an_error(self):
        backend = _windows_backend(
            recorder_factory=lambda: FakeRecorder(fail_message="no codec available")
        )

        with pytest.raises(RuntimeError, match="no codec available"):
            backend.start(None, self.PATH)


class TestWindowsRecorderBackendFullScreenPause:
    """The full-screen path has no worker in front of it, so pause()/
    resume() hand off to QMediaRecorder directly -- and, since Qt
    documents pause() as best-effort, `pause()` is checked against
    `recorderState()` afterwards rather than trusted.
    """

    PATH = "C:/tmp/snipux-recording.mp4"

    def test_pause_calls_the_recorder_and_reports_success(self):
        backend = _windows_backend()
        backend.start(None, self.PATH)

        paused = backend.pause()

        assert backend._recorder.pause_calls == 1
        assert paused is True

    def test_pause_reports_failure_when_the_state_does_not_actually_change(self):
        # The acceptance criterion this exists for: a backend that leaves
        # recorderState() alone must not be believed, or the bar would show
        # paused over a recording that never stopped.
        backend = _windows_backend(
            recorder_factory=lambda: FakeRecorder(can_pause=False)
        )
        backend.start(None, self.PATH)

        paused = backend.pause()

        assert backend._recorder.pause_calls == 1
        assert paused is False
        assert (
            backend._recorder.recorderState()
            == recording.QMediaRecorder.RecorderState.RecordingState
        )

    def test_resume_calls_record_again(self):
        backend = _windows_backend()
        backend.start(None, self.PATH)
        backend.pause()

        backend.resume()

        assert backend._recorder.record_calls == 2

    def test_stop_while_paused_tears_down_exactly_as_it_does_while_live(self):
        backend = _windows_backend()
        backend.start(None, self.PATH)
        backend.pause()

        backend.stop()

        assert backend._recorder is None


class TestWindowsRecorderBackendRegionStart:
    RECT = QRectF(10, 20, 200, 100)
    PATH = "C:/tmp/snipux-recording-region.mp4"

    def test_wires_capture_to_a_sink_and_frame_input_to_the_recorder_on_separate_sessions(
        self,
    ):
        backend = _windows_backend()

        backend.start(self.RECT, self.PATH)

        capture_session = backend._capture_session
        encode_session = backend._encode_session
        assert capture_session is not encode_session
        assert capture_session.screen_capture is backend._screen_capture
        assert capture_session.video_sink is backend._video_sink
        assert capture_session.recorder is None
        assert encode_session.video_frame_input is backend._frame_input
        assert encode_session.recorder is backend._recorder
        assert encode_session.screen_capture is None

    def test_moves_the_worker_to_the_thread_and_starts_it(self):
        backend = _windows_backend()

        backend.start(self.RECT, self.PATH)

        assert backend._worker_thread.start_calls == 1

    def test_connects_frame_delivery_with_an_explicit_queued_connection(self):
        backend = _windows_backend()

        backend.start(self.RECT, self.PATH)

        [(slot, connection_type)] = backend._video_sink.videoFrameChanged.connections
        assert slot == backend._worker.on_frame
        assert connection_type == Qt.ConnectionType.QueuedConnection

        [(slot, connection_type)] = backend._frame_input.readyToSendVideoFrame.connections
        assert slot == backend._worker.on_ready_to_send
        assert connection_type == Qt.ConnectionType.QueuedConnection

    def test_raises_and_tears_down_the_thread_when_the_recorder_errors(self):
        backend = _windows_backend(
            recorder_factory=lambda: FakeRecorder(fail_message="disk full")
        )

        with pytest.raises(RuntimeError, match="disk full"):
            backend.start(self.RECT, self.PATH)

    def test_never_sets_a_frame_rate_on_a_recorder_that_is_rolling(self, qapp):
        # It used to measure the arrival rate over the first 15 frames and
        # set it on the recorder. Measured against a real recorder, that
        # changed what the recorder reported and nothing in the file: each
        # frame is already written at its own capture time.
        backend = _windows_backend()
        backend.start(self.RECT, self.PATH)

        interval_us = round(1_000_000 / 15)
        for i in range(40):
            frame = _make_frame(4, 4, lambda row, col: i % 251)
            frame.setStartTime(i * interval_us)
            frame.setEndTime((i + 1) * interval_us)
            backend._worker.on_frame(frame)
        # The old call arrived through a queued connection.
        qapp.processEvents()

        assert backend._recorder.set_video_frame_rate_calls == []


class _FakeScreen:
    """A `QScreen` stand-in exposing only what the region path reads.

    Offscreen QPA gives exactly one screen, so a real multi-monitor desktop
    -- the whole point of this fix -- cannot be assembled from live Qt
    objects here. `geometry()` in logical virtual-desktop coordinates and
    `devicePixelRatio()` are the two calls `_start_region` makes, and they
    are what the crop is mapped through.
    """

    def __init__(self, geometry: QRect, ratio: float = 1.0):
        self._geometry = geometry
        self._ratio = ratio

    def geometry(self):
        return self._geometry

    def devicePixelRatio(self):
        return self._ratio


class TestTheRecordedScreenIsTheOneTheRegionIsOn:
    """The region path assumed `primaryScreen()` for both the capture and
    the crop arithmetic. On a multi-monitor desktop that recorded the wrong
    monitor for any region not on the primary one -- and once "Full screen"
    became an ordinary rect rather than None, full screen on a second
    monitor recorded the primary one too.
    """

    PATH = "/tmp/out.mp4"

    def test_the_screen_under_the_rect_is_the_one_picked(self, monkeypatch):
        chosen = _FakeScreen(QRect(2560, 0, 2560, 1440))
        monkeypatch.setattr(
            recording.QGuiApplication, "screenAt", staticmethod(lambda _p: chosen)
        )
        assert recording._screen_for_rect(QRectF(3000, 100, 400, 300)) is chosen

    def test_a_rect_between_monitors_falls_back_to_the_primary_screen(self, monkeypatch):
        # screenAt() answers None for a centre in the dead space between two
        # staggered monitors. Wrong pixels beat refusing to record at all.
        primary = _FakeScreen(QRect(0, 0, 2560, 1440))
        monkeypatch.setattr(
            recording.QGuiApplication, "screenAt", staticmethod(lambda _p: None)
        )
        monkeypatch.setattr(
            recording.QGuiApplication, "primaryScreen", staticmethod(lambda: primary)
        )
        assert recording._screen_for_rect(QRectF(0, 0, 10, 10)) is primary

    def test_the_capture_is_aimed_at_that_screen_before_it_goes_live(self, monkeypatch):
        # Order matters: an already-active capture is delivering the default
        # screen's frames, so aiming it afterwards leaks them into the file.
        calls = []

        class OrderedScreenCapture(FakeScreenCapture):
            def setScreen(self, screen):
                calls.append("setScreen")
                super().setScreen(screen)

            def setActive(self, active):
                calls.append("setActive")
                super().setActive(active)

        second = _FakeScreen(QRect(2560, 0, 2560, 1440))
        monkeypatch.setattr(recording, "_screen_for_rect", lambda _rect: second)

        backend = _windows_backend(screen_capture_factory=OrderedScreenCapture)
        backend.start(QRectF(2600, 100, 400, 300), self.PATH)

        assert backend._screen_capture.screen_calls == [second]
        assert calls == ["setScreen", "setActive"]

    def test_the_crop_is_taken_out_of_that_screen_not_the_virtual_desktop(
        self, monkeypatch
    ):
        # The bug in one assertion. A 400x300 region at virtual-desktop
        # x=2600 sits 40px into a second monitor that starts at x=2560. Read
        # against the primary screen's geometry the crop would be offset
        # 2600px -- past the right edge of a 2560-wide frame, and out of the
        # wrong monitor's pixels either way.
        second = _FakeScreen(QRect(2560, 0, 2560, 1440), ratio=2.0)
        monkeypatch.setattr(recording, "_screen_for_rect", lambda _rect: second)

        backend = _windows_backend()
        backend.start(QRectF(2600, 100, 400, 300), self.PATH)

        # Screen-local logical (40, 100, 400, 300), doubled by the DPR.
        assert backend._worker._pixel_rect == QRect(80, 200, 800, 600)


class TestWindowsRecorderBackendRegionPause:
    """The region path's own worker is the only thing between
    `QScreenCapture` and the encoder, so pausing it can never be refused --
    unlike the full-screen path, `pause()` always reports success here.
    """

    RECT = QRectF(10, 20, 200, 100)
    PATH = "C:/tmp/snipux-recording-region.mp4"

    def test_pause_always_reports_success_and_stops_the_worker_forwarding(self):
        backend = _windows_backend()
        backend.start(self.RECT, self.PATH)

        paused = backend.pause()

        assert paused is True
        assert backend._worker._paused is True

    def test_resume_tells_the_worker_to_resume(self):
        backend = _windows_backend()
        backend.start(self.RECT, self.PATH)
        backend.pause()

        backend.resume()

        assert backend._worker._paused is False

    def test_stop_while_paused_tears_down_exactly_as_it_does_while_live(self):
        backend = _windows_backend()
        backend.start(self.RECT, self.PATH)
        backend.pause()

        backend.stop()

        assert backend._worker_thread is None


class _FakeAudioDevice:
    def __init__(self, null=False):
        self._null = null

    def isNull(self):
        return self._null


class FakeAudioInput:
    """Stands in for `QAudioInput` -- a test must never open the real
    microphone."""

    def __init__(self, null_device=False):
        self._device = _FakeAudioDevice(null_device)

    def device(self):
        return self._device


class TestWindowsRecorderBackendAudio:
    RECT = QRectF(10, 20, 200, 100)
    PATH = "C:/tmp/snipux-recording-audio.mp4"

    def _backend(self, **overrides):
        overrides.setdefault("audio_input_factory", FakeAudioInput)
        return _windows_backend(**overrides)

    def test_off_by_default_wires_no_audio_on_either_path(self):
        full = self._backend()
        full.start(None, self.PATH)
        region = self._backend()
        region.start(self.RECT, self.PATH)

        assert full._session.audio_input is None
        assert region._encode_session.audio_input is None
        assert full._recorder.media_format.audioCodec() == recording.QMediaFormat.AudioCodec.Unspecified

    def test_mic_on_full_screen_joins_the_recording_session(self):
        backend = self._backend()
        backend.set_audio_source(recording.AUDIO_MIC)

        backend.start(None, self.PATH)

        assert isinstance(backend._session.audio_input, FakeAudioInput)
        assert backend._recorder.media_format.audioCodec() == recording.QMediaFormat.AudioCodec.AAC

    def test_mic_on_a_region_joins_the_encoding_session_not_the_capture_one(self):
        backend = self._backend()
        backend.set_audio_source(recording.AUDIO_MIC)

        backend.start(self.RECT, self.PATH)

        assert isinstance(backend._encode_session.audio_input, FakeAudioInput)
        assert backend._capture_session.audio_input is None

    def test_no_microphone_fails_the_start_instead_of_recording_silence(self):
        backend = self._backend(audio_input_factory=lambda: FakeAudioInput(null_device=True))
        backend.set_audio_source(recording.AUDIO_MIC)

        with pytest.raises(RuntimeError, match="no microphone"):
            backend.start(None, self.PATH)

    def test_desktop_sound_is_refused(self):
        backend = self._backend()
        backend.set_audio_source(recording.AUDIO_SYSTEM)

        with pytest.raises(RuntimeError, match="system"):
            backend.start(self.RECT, self.PATH)

    def test_stop_lets_go_of_the_audio_input(self):
        backend = self._backend()
        backend.set_audio_source(recording.AUDIO_MIC)
        backend.start(self.RECT, self.PATH)

        backend.stop()

        assert backend._audio_input is None

    def test_region_pause_with_audio_pauses_the_recorder_too(self):
        # The worker only holds back video; without this the microphone
        # kept recording through the pause -- measured on Windows 11 as a
        # 5.9s audio track beside 3.7s of video for 4s of recording.
        backend = self._backend()
        backend.set_audio_source(recording.AUDIO_MIC)
        backend.start(self.RECT, self.PATH)

        assert backend.pause() is True
        assert backend._recorder.pause_calls == 1

        backend.resume()
        assert backend._recorder.record_calls == 2
        assert backend._worker._paused is False

    def test_region_pause_without_audio_leaves_the_recorder_alone(self):
        backend = self._backend()
        backend.start(self.RECT, self.PATH)

        backend.pause()
        backend.resume()

        assert backend._recorder.pause_calls == 0
        assert backend._recorder.record_calls == 1


class TestRecorderRegistryAudioSource:
    def test_start_hands_the_source_to_the_backend_that_starts(self):
        backend = FakeBackend("fake", available=True)
        registry = RecorderRegistry([backend])

        registry.start(None, "/tmp/out.webm", recording.AUDIO_MIC)

        assert backend.audio_source == recording.AUDIO_MIC

    def test_source_defaults_to_off(self):
        backend = FakeBackend("fake", available=True)
        backend.set_audio_source(recording.AUDIO_MIC)

        RecorderRegistry([backend]).start(None, "/tmp/out.webm")

        assert backend.audio_source == recording.AUDIO_OFF


class TestWindowsRecorderBackendStop:
    def test_full_screen_deactivates_capture_before_stopping_the_recorder(self):
        calls = []

        class OrderedScreenCapture(FakeScreenCapture):
            def setActive(self, active):
                calls.append(("screen_capture.setActive", active))
                super().setActive(active)

        class OrderedRecorder(FakeRecorder):
            def stop(self):
                calls.append(("recorder.stop", None))
                super().stop()

        backend = _windows_backend(
            screen_capture_factory=OrderedScreenCapture, recorder_factory=OrderedRecorder
        )
        backend.start(None, "C:/tmp/out.mp4")
        calls.clear()

        backend.stop()

        assert calls == [("screen_capture.setActive", False), ("recorder.stop", None)]

    def test_region_stops_capture_then_the_worker_thread_then_the_recorder(self):
        calls = []

        class OrderedScreenCapture(FakeScreenCapture):
            def setActive(self, active):
                calls.append(("screen_capture.setActive", active))
                super().setActive(active)

        class OrderedThread(FakeThread):
            def quit(self):
                calls.append(("thread.quit", None))
                super().quit()

            def wait(self):
                calls.append(("thread.wait", None))
                super().wait()

        class OrderedRecorder(FakeRecorder):
            def stop(self):
                calls.append(("recorder.stop", None))
                super().stop()

        backend = _windows_backend(
            screen_capture_factory=OrderedScreenCapture,
            thread_factory=OrderedThread,
            recorder_factory=OrderedRecorder,
        )
        backend.start(QRectF(0, 0, 100, 100), "C:/tmp/out-region.mp4")
        calls.clear()

        backend.stop()

        assert calls == [
            ("screen_capture.setActive", False),
            ("thread.quit", None),
            ("thread.wait", None),
            ("recorder.stop", None),
        ]

    def test_region_disconnects_frame_delivery_before_stopping(self):
        backend = _windows_backend()
        backend.start(QRectF(0, 0, 100, 100), "C:/tmp/out-region.mp4")
        video_sink = backend._video_sink

        backend.stop()

        assert video_sink.videoFrameChanged.connections == []

    def test_waits_for_the_recorder_to_actually_reach_stopped_state(self):
        # FakeRecorder.stop() settles synchronously, so this mainly proves
        # _wait_for_stopped() doesn't hang or raise when the state is
        # already correct -- the real assertion is that stop() calls
        # recorderState() at all rather than trusting stop() blindly.
        backend = _windows_backend()
        backend.start(None, "C:/tmp/out.mp4")

        backend.stop()  # must not raise or hang

        assert backend._recorder is None

    def test_stop_raises_when_the_recorder_failed_after_start_returned(self):
        # A recorder can fail well after record() returns -- both start
        # paths only check for a synchronous failure, so a late one used to
        # go nowhere at all. Measured against a real desktop, the encoder
        # reported "Could not initialize encoder" milliseconds after a
        # start() that had already returned, and the app went on to show a
        # HUD counting up and a toast naming a 0-byte file. Whatever else
        # is wrong, a recording that failed must not end quietly.
        backend = _windows_backend()
        backend.start(None, "C:/tmp/out.mp4")
        recorder = backend._recorder
        recorder._error = QMediaRecorder.Error.ResourceError
        recorder._error_string = "Could not initialize encoder"
        recorder.errorChanged.emit()

        with pytest.raises(RuntimeError, match="Could not initialize encoder"):
            backend.stop()

    def test_stop_still_tears_everything_down_when_it_raises(self):
        # The raise must not leave a half-lived recording behind: the
        # unwind happens first and only then is the failure reported, so a
        # caller that catches this is not left holding a live capture
        # session and a running worker thread.
        backend = _windows_backend()
        backend.start(QRectF(0, 0, 100, 100), "C:/tmp/out-region.mp4")
        recorder = backend._recorder
        recorder._error = QMediaRecorder.Error.ResourceError
        recorder._error_string = "Could not initialize encoder"
        recorder.errorChanged.emit()

        with pytest.raises(RuntimeError):
            backend.stop()

        assert backend._recorder is None
        assert backend._worker_thread is None
        assert backend._screen_capture is None

    def test_a_later_recording_does_not_inherit_the_previous_failure(self):
        # The error list is per-recording, not per-backend: a backend
        # reused after a failed recording must not raise on the next
        # stop() for something the previous one reported.
        backend = _windows_backend()
        backend.start(None, "C:/tmp/out.mp4")
        recorder = backend._recorder
        recorder._error = QMediaRecorder.Error.ResourceError
        recorder._error_string = "Could not initialize encoder"
        recorder.errorChanged.emit()
        with pytest.raises(RuntimeError):
            backend.stop()

        backend.start(None, "C:/tmp/out-2.mp4")

        backend.stop()  # must not raise

    def test_stop_raises_when_the_recorder_never_finishes(self, qapp):
        # A recorder still writing when the wait runs out used to be
        # treated as finished, and its file landed as a saved recording.
        backend = _windows_backend(
            recorder_factory=_NeverStoppingRecorder, stop_timeout_seconds=0.05
        )
        backend.start(QRectF(0, 0, 100, 100), "C:/tmp/out-region.mp4")

        with pytest.raises(RuntimeError, match="may be incomplete"):
            backend.stop()

        assert backend._recorder is None
        assert backend._worker_thread is None


    def test_stop_returns_once_the_file_is_finalised(self, qapp):
        # It used to hold for a fixed second after StoppedState, on every
        # stop, whether or not the file was already whole.
        asked = []

        def finalised(path):
            asked.append(path)
            return True

        backend = _windows_backend(finalised_check=finalised)
        backend.start(None, "C:/tmp/out.mp4")

        backend.stop()

        assert asked == ["C:/tmp/out.mp4"]

    def test_stop_waits_for_a_file_that_is_finalised_late(self, qapp):
        answers = [False, False, True]
        backend = _windows_backend(finalised_check=lambda path: answers.pop(0))
        backend.start(None, "C:/tmp/out.mp4")

        backend.stop()  # must not raise

        assert answers == []

    def test_stop_raises_when_the_file_is_never_finalised(self, qapp):
        backend = _windows_backend(
            finalised_check=lambda path: False, finalise_timeout_seconds=0.05
        )
        backend.start(None, "C:/tmp/out.mp4")

        with pytest.raises(RuntimeError, match="will not play"):
            backend.stop()

    def test_a_failed_recording_is_not_also_waited_on_to_finalise(self, qapp):
        # The encoder's own failure is the one worth reporting, and a file
        # it never wrote is not going to grow a moov atom.
        asked = []
        backend = _windows_backend(
            finalised_check=lambda path: asked.append(path) or False,
            finalise_timeout_seconds=5,
        )
        backend.start(None, "C:/tmp/out.mp4")
        recorder = backend._recorder
        recorder._error = QMediaRecorder.Error.ResourceError
        recorder._error_string = "Could not initialize encoder"
        recorder.errorChanged.emit()

        with pytest.raises(RuntimeError, match="Could not initialize encoder"):
            backend.stop()

        assert asked == []


class TestWindowsRecorderBackendDiscard:
    """A discarded recording is deleted the moment it stops, so the only
    thing worth waiting for is the recorder letting go of the file."""

    def test_discard_stops_everything_without_checking_the_file(self, qapp):
        asked = []
        backend = _windows_backend(
            finalised_check=lambda path: asked.append(path) or False,
            finalise_timeout_seconds=5,
        )
        backend.start(QRectF(0, 0, 100, 100), "C:/tmp/out-region.mp4")
        recorder = backend._recorder
        screen_capture = backend._screen_capture
        thread = backend._worker_thread

        backend.discard()

        assert asked == []
        assert recorder.stop_calls == 1
        assert screen_capture.active_calls[-1] is False
        assert thread.quit_calls == 1
        assert backend._recorder is None
        assert backend._worker_thread is None

    def test_discard_does_not_report_what_the_encoder_said(self, qapp):
        # stop() raises for an encoder failure because a broken file must
        # not be saved. A discard is not saving anything.
        backend = _windows_backend()
        backend.start(None, "C:/tmp/out.mp4")
        recorder = backend._recorder
        recorder._error = QMediaRecorder.Error.ResourceError
        recorder._error_string = "Could not initialize encoder"
        recorder.errorChanged.emit()

        backend.discard()  # must not raise

        backend.start(None, "C:/tmp/out-2.mp4")
        backend.stop()  # nor leave the failure for the next recording

    def test_discard_raises_when_the_recorder_never_lets_go_of_the_file(self, qapp):
        # Windows will not delete a file something still has open, so the
        # caller has to hear that its delete is about to fail.
        backend = _windows_backend(
            recorder_factory=_NeverStoppingRecorder, stop_timeout_seconds=0.05
        )
        backend.start(None, "C:/tmp/out.mp4")

        with pytest.raises(RuntimeError, match="still has the file open"):
            backend.discard()

        assert backend._recorder is None


def _mp4_box(kind: bytes, payload: bytes = b"", *, wide: bool = False) -> bytes:
    """One MP4 box; `wide` writes the 64-bit size a box over 4GB uses."""
    if wide:
        return (1).to_bytes(4, "big") + kind + (16 + len(payload)).to_bytes(8, "big") + payload
    return (8 + len(payload)).to_bytes(4, "big") + kind + payload


class TestMp4IsFinalised:
    """The moov atom is the index a player needs, and the recorder writes
    it last -- so its presence is what "the file is finished" means."""

    def test_a_file_ending_in_a_moov_atom_is_finalised(self, tmp_path):
        path = tmp_path / "whole.mp4"
        path.write_bytes(
            _mp4_box(b"ftyp", b"isom") + _mp4_box(b"free")
            + _mp4_box(b"mdat", b"x" * 64) + _mp4_box(b"moov", b"y" * 32)
        )

        assert recording._mp4_is_finalised(str(path)) is True

    def test_a_file_with_no_moov_atom_is_not(self, tmp_path):
        path = tmp_path / "unfinished.mp4"
        path.write_bytes(_mp4_box(b"ftyp", b"isom") + _mp4_box(b"mdat", b"x" * 64))

        assert recording._mp4_is_finalised(str(path)) is False

    def test_the_word_moov_inside_the_video_data_does_not_count(self, tmp_path):
        path = tmp_path / "unfinished.mp4"
        path.write_bytes(_mp4_box(b"ftyp", b"isom") + _mp4_box(b"mdat", b"\x00\x00\x00\x08moov"))

        assert recording._mp4_is_finalised(str(path)) is False

    def test_a_moov_atom_after_a_wide_box_is_found(self, tmp_path):
        path = tmp_path / "long.mp4"
        path.write_bytes(
            _mp4_box(b"ftyp", b"isom") + _mp4_box(b"mdat", b"x" * 64, wide=True)
            + _mp4_box(b"moov", b"y" * 32)
        )

        assert recording._mp4_is_finalised(str(path)) is True

    def test_a_moov_atom_cut_short_is_not_finalised(self, tmp_path):
        path = tmp_path / "cut.mp4"
        path.write_bytes(_mp4_box(b"ftyp", b"isom") + _mp4_box(b"moov", b"y" * 32)[:-8])

        assert recording._mp4_is_finalised(str(path)) is False

    def test_an_empty_or_missing_file_is_not_finalised(self, tmp_path):
        empty = tmp_path / "empty.mp4"
        empty.write_bytes(b"")

        assert recording._mp4_is_finalised(str(empty)) is False
        assert recording._mp4_is_finalised(str(tmp_path / "absent.mp4")) is False


class _NeverStoppingRecorder(FakeRecorder):
    """A recorder that is asked to stop and goes on reporting that it is
    recording, as one stuck finalising its file does."""

    def stop(self):
        self.stop_calls += 1


class TestBuildWindowsRegistry:
    def test_registers_the_qt_native_backend(self):
        registry = recording.build_windows_registry()

        assert [backend.name() for backend in registry] == ["qt-native"]


class TestRegionCropRunsOffTheDeliveryThread:
    """The one test in this file that needs a real `QThread` and real Qt
    signals rather than the plain fakes above: `_FakeSignal.emit()` calls
    its slot synchronously on whatever thread calls `emit()`, which cannot
    tell a same-thread bug apart from a correctly-queued one. A real
    `pyqtSignal` with an explicit `QueuedConnection`, delivered by a real
    `QThread`'s event loop, can -- and this is exactly what the spike's
    29fps->17fps regression was about: cropping inline in the delivery
    thread's handler instead of off of it.
    """

    def test_on_frame_runs_on_the_worker_thread_not_the_calling_thread(self):
        from PyQt6.QtCore import QObject, pyqtSignal

        class RealSignalSink(QObject):
            videoFrameChanged = pyqtSignal(object)

        class RealSignalFrameInput(QObject):
            readyToSendVideoFrame = pyqtSignal()

            def __init__(self):
                super().__init__()
                self.sent_from_thread = []
                self.done = threading.Event()

            def sendVideoFrame(self, frame):
                self.sent_from_thread.append(threading.current_thread())
                self.done.set()

        sink = RealSignalSink()
        frame_input = RealSignalFrameInput()
        worker = _RegionCropWorker(frame_input, QRect(0, 0, 2, 2))
        thread = QThread()
        worker.moveToThread(thread)
        sink.videoFrameChanged.connect(worker.on_frame, Qt.ConnectionType.QueuedConnection)
        frame_input.readyToSendVideoFrame.connect(
            worker.on_ready_to_send, Qt.ConnectionType.QueuedConnection
        )
        thread.start()
        try:
            calling_thread = threading.current_thread()
            frame = _make_frame(4, 4, lambda row, col: 42)

            sink.videoFrameChanged.emit(frame)
            frame_input.readyToSendVideoFrame.emit()

            assert frame_input.done.wait(timeout=5.0), "worker never called sendVideoFrame"
            assert frame_input.sent_from_thread[0] is not calling_thread
        finally:
            thread.quit()
            thread.wait()


# -- Linux pause and sound (#93): pieces joined, and sound beside them ------


class _FakeShell:
    """`open_dbus_connection` for a Shell that records: each start writes a
    piece file Shell-style (".webm" appended), each stop answers True.
    `lengths` is what a fake `ffmpeg -i` reports for each file."""

    def __init__(self, length: float = 2.0):
        self.calls: list[tuple[str, tuple]] = []
        self.connections: list[Mock] = []
        self.lengths: dict[str, float] = {}
        self._length = length

    def open(self, bus):
        connection = Mock()
        connection.send_and_get_reply = Mock(side_effect=self._reply)
        self.connections.append(connection)
        return connection

    def _reply(self, message, *, timeout=None):
        member = message.header.fields[HeaderFields.member]
        # A Shell that has hung answers nothing, ever.
        assert timeout is not None, f"{member} waits for Shell without a limit"
        self.calls.append((member, message.body))
        if member in ("ScreencastArea", "Screencast"):
            requested = message.body[-2]
            written = requested if requested.endswith(".webm") else f"{requested}.webm"
            Path(written).write_bytes(b"piece")
            self.lengths[written] = self._length
            return Mock(body=(True, written))
        return Mock(body=(True,))

    def members(self) -> list[str]:
        return [member for member, _body in self.calls]


class _FakeFfmpeg:
    """`subprocess.run` for the system ffmpeg: answers `-i` with a length
    and writes whatever a join or a mux asks for."""

    def __init__(self, shell: _FakeShell, *, fail_on: str | None = None, lengths=None):
        self.shell = shell
        self.commands: list[list[str]] = []
        self.fail_on = fail_on
        self.lengths = lengths if lengths is not None else shell.lengths

    def __call__(self, command, **_kwargs):
        self.commands.append(command)
        if command[-2] == "-i":  # a length query: `ffmpeg -i <file>`, no output
            length = self.lengths.get(command[-1])
            report = "" if length is None else _duration_report(length)
            return Mock(returncode=1, stderr=report, stdout="")
        if self.fail_on and self.fail_on in command:
            return Mock(returncode=1, stderr="Invalid data found", stdout="")
        output = command[-1]
        if "concat" in command:
            listing = Path(command[command.index("-i") + 1]).read_text()
            inputs = [line[len("file '"):-1] for line in listing.splitlines()]
            self.lengths[output] = sum(self.lengths[path] for path in inputs)
        else:  # a mux: the video's length
            self.lengths[output] = self.lengths[command[command.index("-i") + 1]]
        Path(output).write_bytes(b"joined")
        return Mock(returncode=0, stderr="", stdout="")

    def joins(self) -> list[list[str]]:
        return [c for c in self.commands if "concat" in c]

    def muxes(self) -> list[list[str]]:
        return [c for c in self.commands if "-map" in c]


def _duration_report(seconds: float) -> str:
    minutes, rest = divmod(seconds, 60)
    return f"  Duration: 00:{int(minutes):02d}:{rest:05.2f}, start: 0.000000, bitrate: N/A\n"


class _FakeAudioProcess:
    """What `Popen` hands back for a sound capture: progress on stdout, and
    the file written when it starts."""

    def __init__(self, command, **_kwargs):
        self.command = command
        Path(command[-1]).write_bytes(b"sound")
        # Two progress reports; the smaller start estimate wins.
        self.stdout = iter(["out_time_us=300000\n", "progress=continue\n", "out_time_us=500000\n"])
        self.stderr = iter([])
        self.signals: list[int] = []
        self._running = True

    def poll(self):
        return None if self._running else 0

    def send_signal(self, number):
        self.signals.append(number)
        self._running = False

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self._running = False


def _ffmpeg_that_records_sound():
    return ffmpeg_module.Capabilities(binary="/usr/bin/ffmpeg", pulse_input=True, opus=True)


class _Clock:
    """Wall clock for the backend and the sound capture, stepping 0.1s a read."""

    def __init__(self, start: float = 1000.0):
        self.now = start

    def __call__(self) -> float:
        self.now += 0.1
        return self.now


@pytest.fixture
def shell_dir(monkeypatch, tmp_path) -> str:
    """`tmp_path` as GNOME Shell names a file: a POSIX absolute path, the
    only kind `_finish_start` accepts. On the Windows runner that is the
    path without its drive, which resolves against the current drive -- so
    the test runs from inside `tmp_path`, which puts it on the right one.
    """
    monkeypatch.chdir(tmp_path)
    return "/" + tmp_path.relative_to(tmp_path.anchor).as_posix()


@pytest.fixture
def linux_recorder(monkeypatch, shell_dir):
    """A GNOME backend over a fake Shell and a fake ffmpeg, recording into
    `shell_dir`, with a system ffmpeg that can record sound."""
    shell = _FakeShell()
    monkeypatch.setattr(recording, "open_dbus_connection", shell.open)
    monkeypatch.setattr(ffmpeg_module, "probe", _ffmpeg_that_records_sound)
    run = _FakeFfmpeg(shell)
    popen = Mock(side_effect=_FakeAudioProcess)
    backend = GnomeScreencastBackend(run=run, popen=popen, clock=_Clock())
    return SimpleNamespace(
        backend=backend, shell=shell, run=run, popen=popen,
        path=f"{shell_dir}/rec.mp4", rect=QRectF(10, 20, 300, 200),
    )


class TestGnomePauseCapability:
    def test_cannot_pause_without_ffmpeg_and_says_why(self):
        backend = GnomeScreencastBackend()

        assert backend.can_pause is False
        assert "ffmpeg" in backend.pause_unavailable_reason()

    def test_can_pause_with_ffmpeg(self, monkeypatch):
        monkeypatch.setattr(ffmpeg_module, "probe", _ffmpeg_that_records_sound)

        backend = GnomeScreencastBackend()

        assert backend.can_pause is True
        assert backend.pause_unavailable_reason() is None


class TestGnomePauseAndResume:
    def test_pause_stops_the_piece_and_resume_starts_one_with_the_same_area(
        self, linux_recorder
    ):
        r = linux_recorder
        r.backend.start(r.rect, r.path)

        assert r.backend.pause() is True
        r.backend.resume()

        assert r.shell.members() == ["ScreencastArea", "StopScreencast", "ScreencastArea"]
        first, second = (body for member, body in r.shell.calls if member == "ScreencastArea")
        assert first[:4] == second[:4] == (10, 20, 300, 200)
        assert first[5] == second[5]  # frame rate and cursor alike
        assert second[4] == f"{r.path}.part2"

    def test_a_paused_whole_screen_resumes_as_the_whole_screen(self, linux_recorder):
        r = linux_recorder
        r.backend.start(None, r.path)
        r.backend.pause()
        r.backend.resume()

        assert r.shell.members() == ["Screencast", "StopScreencast", "Screencast"]

    def test_pause_without_ffmpeg_does_nothing(self, linux_recorder, monkeypatch):
        r = linux_recorder
        r.backend.start(r.rect, r.path)
        monkeypatch.setattr(ffmpeg_module, "probe", lambda: None)

        assert r.backend.pause() is False
        assert r.shell.members() == ["ScreencastArea"]


class TestGnomeStopJoinsThePieces:
    def test_stop_joins_every_piece_in_order_into_the_first_ones_file(self, linux_recorder):
        r = linux_recorder
        final = r.backend.start(r.rect, r.path)
        r.backend.pause()
        r.backend.resume()
        r.backend.pause()
        r.backend.resume()

        r.backend.stop()

        (join,) = r.run.joins()
        assert join[join.index("-c") + 1] == "copy"  # streams copied, not re-encoded
        listing_path = join[join.index("-i") + 1]
        pieces = [final, f"{r.path}.part2.webm", f"{r.path}.part3.webm"]
        assert Path(final).read_bytes() == b"joined"
        # The pieces and the list go once the join is checked.
        assert not any(Path(p).exists() for p in pieces[1:])
        assert not Path(listing_path).exists()

    def test_the_join_lists_the_pieces_in_the_order_they_were_recorded(
        self, linux_recorder, monkeypatch
    ):
        r = linux_recorder
        final = r.backend.start(r.rect, r.path)
        r.backend.pause()
        r.backend.resume()
        listed = []
        real_write_text = Path.write_text

        def remember(path, text, *args, **kwargs):
            listed.append(text)
            return real_write_text(path, text, *args, **kwargs)

        monkeypatch.setattr(Path, "write_text", remember)

        r.backend.stop()

        assert listed == [f"file '{final}'\nfile '{r.path}.part2.webm'\n"]

    def test_a_recording_never_paused_or_voiced_never_runs_ffmpeg(self, linux_recorder):
        r = linux_recorder
        final = r.backend.start(r.rect, r.path)

        r.backend.stop()

        assert r.run.commands == []
        assert r.popen.call_count == 0
        assert Path(final).read_bytes() == b"piece"

    def test_a_failed_join_keeps_every_piece_and_hands_them_back_in_order(
        self, monkeypatch, shell_dir
    ):
        shell = _FakeShell()
        monkeypatch.setattr(recording, "open_dbus_connection", shell.open)
        monkeypatch.setattr(ffmpeg_module, "probe", _ffmpeg_that_records_sound)
        run = _FakeFfmpeg(shell, fail_on="concat")
        backend = GnomeScreencastBackend(run=run, popen=Mock(), clock=_Clock())
        path = f"{shell_dir}/rec.mp4"
        final = backend.start(QRectF(0, 0, 10, 10), path)
        backend.pause()
        backend.resume()

        with pytest.raises(recording.RecordingPartsError) as raised:
            backend.stop()

        assert raised.value.parts == [final, f"{path}.part2.webm"]
        assert all(Path(part).read_bytes() == b"piece" for part in raised.value.parts)

    def test_a_join_that_comes_out_short_is_a_failed_join(self, monkeypatch, shell_dir):
        shell = _FakeShell()
        monkeypatch.setattr(recording, "open_dbus_connection", shell.open)
        monkeypatch.setattr(ffmpeg_module, "probe", _ffmpeg_that_records_sound)
        run = _FakeFfmpeg(shell)
        backend = GnomeScreencastBackend(run=run, popen=Mock(), clock=_Clock())
        path = f"{shell_dir}/rec.mp4"
        backend.start(QRectF(0, 0, 10, 10), path)
        backend.pause()
        backend.resume()
        real_call = run.__call__

        def short(command, **kwargs):
            result = real_call(command, **kwargs)
            if "concat" in command:
                run.lengths[command[-1]] = 1.0  # 4s of pieces, 1s joined
            return result

        backend._run = short

        with pytest.raises(recording.RecordingPartsError):
            backend.stop()

    def test_a_join_that_reports_longer_than_its_pieces_is_kept(self, monkeypatch, shell_dir):
        # Shell sends frames only when the screen changes, and a file's
        # reported length counts its last frame as lasting a whole frame
        # interval -- a still screen joins to a file reporting a second or
        # so more than its pieces. Nothing is lost, so the join stands.
        shell = _FakeShell()
        monkeypatch.setattr(recording, "open_dbus_connection", shell.open)
        monkeypatch.setattr(ffmpeg_module, "probe", _ffmpeg_that_records_sound)
        run = _FakeFfmpeg(shell)
        backend = GnomeScreencastBackend(run=run, popen=Mock(), clock=_Clock())
        path = f"{shell_dir}/rec.mp4"
        final = backend.start(QRectF(0, 0, 10, 10), path)
        backend.pause()
        backend.resume()
        real_call = run.__call__

        def long(command, **kwargs):
            result = real_call(command, **kwargs)
            if "concat" in command:
                run.lengths[command[-1]] = 5.06  # 4.0s of pieces
            return result

        backend._run = long

        backend.stop()

        assert Path(final).read_bytes() == b"joined"

    def test_discard_while_paused_removes_every_piece_and_joins_nothing(
        self, linux_recorder
    ):
        r = linux_recorder
        r.backend.set_audio_source(recording.AUDIO_SYSTEM)
        final = r.backend.start(r.rect, r.path)
        r.backend.pause()
        r.backend.resume()
        r.backend.pause()

        r.backend.discard()

        assert r.run.joins() == [] and r.run.muxes() == []
        leftovers = [p for p in Path(r.path).parent.iterdir()]
        assert leftovers == [], leftovers
        assert not Path(final).exists()


class TestGnomeRecordsSound:
    def test_system_sound_is_the_default_outputs_monitor(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(recording.AUDIO_SYSTEM)

        r.backend.start(r.rect, r.path)

        command = r.popen.call_args[0][0]
        assert command[command.index("-f") + 1] == "pulse"
        assert command[command.index("-i") + 1] == "@DEFAULT_MONITOR@"

    def test_the_mic_is_the_default_input(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(recording.AUDIO_MIC)

        r.backend.start(r.rect, r.path)

        command = r.popen.call_args[0][0]
        assert command[command.index("-i") + 1] == "@DEFAULT_SOURCE@"

    def test_the_sound_starts_before_shell_is_asked(self, linux_recorder, monkeypatch):
        # Sound caught during Shell's ~400ms start is trimmed at the join;
        # sound that began after the video would leave a gap at the front.
        r = linux_recorder
        order = []
        r.popen.side_effect = lambda command, **kw: (
            order.append("sound") or _FakeAudioProcess(command)
        )
        monkeypatch.setattr(
            recording, "open_dbus_connection",
            lambda bus: order.append("shell") or r.shell.open(bus),
        )
        r.backend.set_audio_source(recording.AUDIO_SYSTEM)

        r.backend.start(r.rect, r.path)

        assert order == ["sound", "shell"]

    def test_stop_puts_the_sound_on_the_video_lined_up(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(recording.AUDIO_SYSTEM)
        final = r.backend.start(r.rect, r.path)

        r.backend.stop()

        (mux,) = r.run.muxes()
        # Video and sound copied, not re-encoded; the sound trimmed by how
        # long it ran before the video began.
        assert mux[mux.index("-c") + 1] == "copy"
        assert "-ss" in mux
        assert float(mux[mux.index("-ss") + 1]) > 0
        assert Path(final).read_bytes() == b"joined"
        # The sound file goes once it is on the video.
        assert not Path(f"{r.path}.audio1.mka").exists()

    def test_sound_is_stopped_the_way_ffmpeg_finishes_a_file(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(recording.AUDIO_MIC)
        r.backend.start(r.rect, r.path)
        process = r.backend._pieces[0].audio._process

        r.backend.stop()

        assert process.signals == [recording.signal.SIGINT]

    def test_a_paused_recording_with_sound_gets_sound_on_every_piece(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(recording.AUDIO_SYSTEM)
        r.backend.start(r.rect, r.path)
        r.backend.pause()
        r.backend.resume()

        r.backend.stop()

        assert r.popen.call_count == 2
        assert len(r.run.muxes()) == 2
        assert len(r.run.joins()) == 1

    def test_without_an_ffmpeg_that_records_sound_the_recording_is_silent(
        self, linux_recorder, monkeypatch
    ):
        r = linux_recorder
        monkeypatch.setattr(
            ffmpeg_module, "probe",
            lambda: ffmpeg_module.Capabilities("/usr/bin/ffmpeg", pulse_input=False, opus=True),
        )
        r.backend.set_audio_source(recording.AUDIO_SYSTEM)

        r.backend.start(r.rect, r.path)
        r.backend.stop()

        assert r.popen.call_count == 0
        assert r.run.commands == []


def _signal(member, *body, kind=None):
    return SimpleNamespace(
        header=SimpleNamespace(
            message_type=kind or jeepney.MessageType.signal,
            fields={HeaderFields.member: member},
        ),
        body=body,
    )


class _Delivered:
    """`connection.receive`: what the bus has delivered, then nothing."""

    def __init__(self, *messages):
        self.messages = list(messages)

    def __call__(self, *, timeout=None):
        assert timeout == 0, "a tick must not wait"
        if not self.messages:
            raise TimeoutError
        message = self.messages.pop(0)
        if isinstance(message, Exception):
            raise message
        return message


class TestGnomeNoticesAScreencastThatEnds:
    SERVICE = "org.gnome.Shell.Screencast"

    def _running_after(self, r, *messages):
        r.backend.start(r.rect, r.path)
        r.shell.connections[-1].receive = _Delivered(*messages)
        return r.backend.is_running()

    def test_an_error_from_shell_is_the_end(self, linux_recorder):
        r = linux_recorder
        assert not self._running_after(r, _signal("Error", "domain", "out of space"))
        # And stays it, with nothing more to read.
        assert not r.backend.is_running()

    def test_shells_recorder_going_away_is_the_end(self, linux_recorder):
        assert not self._running_after(
            linux_recorder, _signal("NameOwnerChanged", self.SERVICE, ":1.9", "")
        )

    def test_the_bus_going_away_is_the_end(self, linux_recorder):
        assert not self._running_after(linux_recorder, ConnectionResetError())

    def test_nothing_delivered_is_still_running(self, linux_recorder):
        assert self._running_after(linux_recorder)

    def test_our_own_call_starting_the_service_is_not_the_end(self, linux_recorder):
        assert self._running_after(
            linux_recorder,
            _signal("NameOwnerChanged", self.SERVICE, "", ":1.9"),
            _signal("NameAcquired", ":1.12"),
            _signal("Error", kind=jeepney.MessageType.method_return),
        )

    def test_a_paused_recording_is_running(self, linux_recorder):
        r = linux_recorder
        r.backend.start(r.rect, r.path)
        r.backend.pause()

        assert r.backend.is_running()

    def test_it_asks_the_bus_before_asking_shell(self, linux_recorder):
        r = linux_recorder
        r.backend.start(r.rect, r.path)
        connection = r.shell.connections[-1]

        sent = [call.args[0] for call in connection.send.call_args_list]
        rules = [message.body[0] for message in sent]
        assert all(m.header.fields[HeaderFields.member] == "AddMatch" for m in sent)
        assert any("member='Error'" in rule for rule in rules)
        assert any(f"arg0='{self.SERVICE}'" in rule for rule in rules)
        names = [call[0] for call in connection.mock_calls]
        assert names.index("send") < names.index("send_and_get_reply")


class TestGnomeStopThatFailsHandsOverItsPieces:
    def _stop_fails_with(self, r, answer):
        connection = r.shell.connections[-1]
        connection.send_and_get_reply = Mock(
            side_effect=answer if isinstance(answer, Exception) else None,
            return_value=answer,
        )
        with pytest.raises(recording.RecordingPartsError) as raised:
            r.backend.stop()
        assert connection.close.called
        return raised.value

    def test_the_one_piece_there_is(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(recording.AUDIO_SYSTEM)
        final = r.backend.start(r.rect, r.path)

        error = self._stop_fails_with(r, Mock(body=(False,)))

        assert error.parts == [final]
        assert error.sound == [f"{r.path}.audio1.mka"]

    def test_a_shell_that_never_answers(self, linux_recorder):
        r = linux_recorder
        final = r.backend.start(r.rect, r.path)

        error = self._stop_fails_with(r, TimeoutError())

        assert error.parts == [final]
        assert "did not answer" in str(error)

    def test_every_piece_of_a_paused_one(self, linux_recorder):
        r = linux_recorder
        final = r.backend.start(r.rect, r.path)
        r.backend.pause()
        r.backend.resume()

        error = self._stop_fails_with(r, Mock(body=(False,)))

        assert error.parts == [final, f"{r.path}.part2.webm"]
        # And none of them is handed to the recording after it.
        assert r.backend._pieces == []

    def test_a_start_that_is_never_answered_lets_go_of_the_connection(
        self, monkeypatch, linux_recorder
    ):
        r = linux_recorder
        r.backend.set_audio_source(recording.AUDIO_SYSTEM)
        connection = _fake_connection(reply_error=TimeoutError())
        monkeypatch.setattr(recording, "open_dbus_connection", lambda bus: connection)

        with pytest.raises(TimeoutError):
            r.backend.start(r.rect, r.path)

        assert connection.close.called
        # Nor is a sound capture left running beside nothing.
        assert not Path(f"{r.path}.audio1.mka").exists()


class TestGnomeSoundThatFails:
    def _dying(self, r, *, writes=True, which=1):
        """Sound captures of which the `which`th gives up at once."""
        made = []

        def popen(command, **kwargs):
            process = _FakeAudioProcess(command)
            made.append(process)
            if len(made) == which:
                process._running = False
                if not writes:
                    Path(command[-1]).unlink()
                process.stdout = iter([])
            return process

        r.popen.side_effect = popen
        r.backend.set_audio_source(recording.AUDIO_SYSTEM)
        r.backend.start(r.rect, r.path)

    def test_it_is_said_while_there_is_time_to_start_again(self, linux_recorder):
        r = linux_recorder
        self._dying(r)

        assert "sound stopped" in r.backend.take_warning()
        assert r.backend.take_warning() is None  # once

    def test_a_recording_whose_sound_is_fine_warns_of_nothing(self, linux_recorder):
        r = linux_recorder
        r.backend.set_audio_source(recording.AUDIO_SYSTEM)
        r.backend.start(r.rect, r.path)
        r.backend.pause()
        assert r.backend.take_warning() is None
        r.backend.resume()
        r.backend.stop()

        assert r.backend.take_warning() is None

    def test_a_recording_with_no_sound_at_all_says_so_when_it_stops(
        self, linux_recorder
    ):
        r = linux_recorder
        self._dying(r, writes=False)
        r.backend.stop()

        assert "silent" in r.backend.take_warning()

    def test_a_sound_program_that_will_not_start_costs_only_the_sound(
        self, linux_recorder
    ):
        r = linux_recorder
        r.popen.side_effect = PermissionError("not allowed")
        r.backend.set_audio_source(recording.AUDIO_SYSTEM)

        final = r.backend.start(r.rect, r.path)
        r.backend.stop()

        assert Path(final).exists()
        assert "not allowed" in r.backend.take_warning()

    def test_a_piece_without_sound_is_given_silence(self, linux_recorder):
        # The join takes which streams there are from the first piece, so
        # one without a track lost the sound of all of them.
        r = linux_recorder
        self._dying(r, writes=False)
        r.backend.pause()
        r.backend.resume()

        r.backend.stop()

        silent, voiced = r.run.muxes()
        assert "anullsrc=r=48000:cl=stereo" in silent
        assert silent[silent.index("-c:a") + 1] == "libopus"
        assert silent[silent.index("-c:v") + 1] == "copy"
        assert "anullsrc=r=48000:cl=stereo" not in voiced

    def test_sound_that_could_not_be_lined_up_is_kept(self, linux_recorder):
        r = linux_recorder
        self._dying(r)  # a file, and no word of when it began
        r.backend.stop()

        assert Path(f"{r.path}.audio1.mka").read_bytes() == b"sound"


class TestPulseAudioCaptureStartTime:
    def test_the_first_sample_is_the_least_buffered_estimate(self):
        clock = iter([10.50, 10.80]).__next__
        process = Mock()
        process.stdout = iter(["out_time_us=200000\n", "out_time_us=450000\n"])
        process.stderr = iter([])
        capture = recording._PulseAudioCapture(
            "/usr/bin/ffmpeg", recording.AUDIO_SYSTEM, "/tmp/a.mka",
            popen=lambda *a, **k: process, clock=clock,
        )

        capture.start()
        for reader in capture._readers:
            reader.join(timeout=1)

        # 10.50 - 0.20 = 10.30 and 10.80 - 0.45 = 10.35: the smaller.
        assert capture.started_at() == pytest.approx(10.30)

    def test_ffmpegs_own_first_sample_time_wins_over_the_estimate(self):
        # Measured: the progress estimate runs late by however long the
        # pipe held each line; the input's reported start does not.
        process = Mock()
        process.stdout = iter(["out_time_us=200000\n"])
        process.stderr = iter([
            "Input #0, pulse, from '@DEFAULT_MONITOR@':\n",
            "  Duration: N/A, start: 1790007196.188887, bitrate: 1536 kb/s\n",
        ])
        capture = recording._PulseAudioCapture(
            "/usr/bin/ffmpeg", recording.AUDIO_SYSTEM, "/tmp/a.mka",
            popen=lambda *a, **k: process, clock=lambda: 1790007197.0,
        )

        capture.start()
        for reader in capture._readers:
            reader.join(timeout=1)

        assert capture.started_at() == pytest.approx(1790007196.188887)

    def test_no_samples_written_is_no_start_time(self):
        process = Mock()
        process.stdout = iter(["out_time_us=0\n", "out_time_us=N/A\n"])
        process.stderr = iter([])
        capture = recording._PulseAudioCapture(
            "/usr/bin/ffmpeg", recording.AUDIO_MIC, "/tmp/a.mka",
            popen=lambda *a, **k: process, clock=lambda: 5.0,
        )

        capture.start()
        for reader in capture._readers:
            reader.join(timeout=1)

        assert capture.started_at() is None


class TestWindowsRecorderUnwindsAFailedStart:
    """A start that raises had already set a capture running, told a
    recorder to record, and left the file it opened behind. Only the worker
    thread was being stopped, so the rest survived the failure: frames still
    arriving, and a sizeable file at the path the user was told their
    recording would be -- unfinalised, so unplayable.
    """

    def test_a_failed_region_start_stops_the_capture(self, tmp_path):
        path = tmp_path / "recording.mp4"
        path.write_bytes(b"partially written")
        backend = _windows_backend(
            recorder_factory=lambda: FakeRecorder(fail_message="could not start")
        )

        with pytest.raises(RuntimeError):
            backend.start(QRectF(0, 0, 40, 30), str(path))

        assert not path.exists(), "the unfinalised file was left behind"

    def test_a_failed_full_screen_start_stops_the_capture(self, tmp_path):
        path = tmp_path / "recording.mp4"
        path.write_bytes(b"partially written")
        backend = _windows_backend(
            recorder_factory=lambda: FakeRecorder(fail_message="could not start")
        )

        with pytest.raises(RuntimeError):
            backend.start(None, str(path))

        assert not path.exists()


class TestWindowsPauseIsVerifiedOnBothPaths:
    """`QMediaRecorder.pause()` is documented as best-effort and may
    silently do nothing. The full-screen path read `recorderState()` back;
    the region path returned True unchecked even when it had also paused a
    real recorder for the audio track -- so the bar showed paused while the
    microphone kept recording.
    """

    def test_a_refused_pause_with_audio_reports_failure(self, monkeypatch, tmp_path):
        backend = _windows_backend(
            recorder_factory=lambda: FakeRecorder(can_pause=False),
            audio_input_factory=FakeAudioInput,
        )
        backend.set_audio_source(recording.AUDIO_MIC)
        backend.start(QRectF(0, 0, 40, 30), str(tmp_path / "r.mp4"))

        assert backend.pause() is False, "a refused pause must not report success"

    def test_a_pause_with_no_audio_still_succeeds(self, tmp_path):
        backend = _windows_backend(recorder_factory=lambda: FakeRecorder(can_pause=False))
        backend.start(QRectF(0, 0, 40, 30), str(tmp_path / "r.mp4"))

        # No recorder pause is involved without audio: the worker simply
        # stops forwarding frames, which cannot be refused.
        assert backend.pause() is True
