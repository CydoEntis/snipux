"""The recording registry, its backends' shared shape, and what is handed to them."""

import sys

import jeepney
import pytest
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QApplication

from snipux import dbus, recording
from snipux.recording import (
    AUDIO_MIC,
    AUDIO_OFF,
    build_linux_registry,
    build_windows_registry,
    RecorderRegistry,
    RecordingBackend,
    RecordingError,
    RecordingOptions,
)
from snipux.recording.gnome import GnomeScreencastBackend
from snipux.recording.gpu_screen_recorder import GpuScreenRecorderBackend
from snipux.recording.mp4 import mp4_is_finalised
from snipux.recording.windows import WindowsRecorderBackend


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
        assert GnomeScreencastBackend.stops_off_thread is True

    def test_gpu_screen_recorder_does_because_its_stop_waits_on_the_recorder(self):
        assert GpuScreenRecorderBackend.stops_off_thread is True

    def test_windows_does_not_because_its_recorder_belongs_to_the_ui_thread(self):
        assert WindowsRecorderBackend.stops_off_thread is False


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

        assert dbus.open_dbus_connection(bus="SESSION") == "the connection"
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
        # for a different one" machine-checkable: none of capture's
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


class TestRecorderRegistryAudioSource:
    def test_start_hands_the_source_to_the_backend_that_starts(self):
        backend = FakeBackend("fake", available=True)
        registry = RecorderRegistry([backend])

        registry.start(None, "/tmp/out.webm", AUDIO_MIC)

        assert backend.audio_source == AUDIO_MIC

    def test_source_defaults_to_off(self):
        backend = FakeBackend("fake", available=True)
        backend.set_audio_source(AUDIO_MIC)

        RecorderRegistry([backend]).start(None, "/tmp/out.webm")

        assert backend.audio_source == AUDIO_OFF


class TestBuildLinuxRegistry:
    def test_registers_gpu_screen_recorder_before_gnome(self):
        registry = build_linux_registry()

        assert [backend.name() for backend in registry] == [
            "gpu-screen-recorder",
            "gnome-screencast",
        ]


class TestBuildWindowsRegistry:
    def test_registers_the_fast_recorder_before_qt_native(self):
        registry = build_windows_registry()

        assert [backend.name() for backend in registry] == ["ffmpeg-ddagrab", "qt-native"]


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

        assert mp4_is_finalised(str(path)) is True

    def test_a_file_with_no_moov_atom_is_not(self, tmp_path):
        path = tmp_path / "unfinished.mp4"
        path.write_bytes(_mp4_box(b"ftyp", b"isom") + _mp4_box(b"mdat", b"x" * 64))

        assert mp4_is_finalised(str(path)) is False

    def test_the_word_moov_inside_the_video_data_does_not_count(self, tmp_path):
        path = tmp_path / "unfinished.mp4"
        path.write_bytes(_mp4_box(b"ftyp", b"isom") + _mp4_box(b"mdat", b"\x00\x00\x00\x08moov"))

        assert mp4_is_finalised(str(path)) is False

    def test_a_moov_atom_after_a_wide_box_is_found(self, tmp_path):
        path = tmp_path / "long.mp4"
        path.write_bytes(
            _mp4_box(b"ftyp", b"isom") + _mp4_box(b"mdat", b"x" * 64, wide=True)
            + _mp4_box(b"moov", b"y" * 32)
        )

        assert mp4_is_finalised(str(path)) is True

    def test_a_moov_atom_cut_short_is_not_finalised(self, tmp_path):
        path = tmp_path / "cut.mp4"
        path.write_bytes(_mp4_box(b"ftyp", b"isom") + _mp4_box(b"moov", b"y" * 32)[:-8])

        assert mp4_is_finalised(str(path)) is False

    def test_an_empty_or_missing_file_is_not_finalised(self, tmp_path):
        empty = tmp_path / "empty.mp4"
        empty.write_bytes(b"")

        assert mp4_is_finalised(str(empty)) is False
        assert mp4_is_finalised(str(tmp_path / "absent.mp4")) is False
