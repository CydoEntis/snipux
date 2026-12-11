"""Recording with gpu-screen-recorder."""

import shutil
import signal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QRectF

from snipux.recording import AUDIO_SYSTEM, gpu_screen_recorder, RecordingOptions
from snipux.recording.gpu_screen_recorder import GpuScreenRecorderBackend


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
    monkeypatch.setattr(gpu_screen_recorder, "_GSR_PAUSE_SIGNAL", _PAUSE_SIGNAL)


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
            shutil,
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
        backend.set_audio_source(AUDIO_SYSTEM)
        path = str(tmp_path / "recording.mp4")

        assert backend.start(QRectF(-10.4, 20.4, 300.8, 200.8), path) == path

        command = commands[0]
        assert command[command.index("-w") + 1] == "300x201+-10+20"
        assert command[command.index("-f") + 1] == "30"
        assert command[command.index("-cursor") + 1] == "no"
        assert command[command.index("-a") + 1] == "default_output"

    @pytest.mark.parametrize("source, microphone, devices", [
        ("mic", "", "default_input"),
        ("mic", "alsa_input.usb", "alsa_input.usb"),
        ("both", "", "default_output|default_input"),
        ("both", "alsa_input.usb", "default_output|alsa_input.usb"),
    ])
    def test_the_microphone_chosen_and_both_sounds_at_once(
        self, tmp_path, monkeypatch, source, microphone, devices
    ):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        commands = []
        backend = self._backend(commands)
        backend.set_options(RecordingOptions(microphone=microphone))
        backend.set_audio_source(source)

        backend.start(None, str(tmp_path / "recording.mp4"))

        command = commands[0]
        assert command[command.index("-a") + 1] == devices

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

        assert process.signals == [signal.SIGINT]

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
        monkeypatch.setattr(gpu_screen_recorder, "mp4_is_finalised", lambda path: True)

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

        assert process.signals[-1] == signal.SIGINT
        # Not carried into the next recording, where the first Pause press
        # would otherwise do nothing.
        backend.start(QRectF(0, 0, 20, 10), str(tmp_path / "next.mp4"))
        assert backend.pause() is True


class TestBothSoundsAreSeparateTracks:
    def test_the_mix_is_first_then_each_sound_alone(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
        commands = []
        backend = TestGpuScreenRecorderBackend._backend(commands)
        backend.set_options(RecordingOptions(microphone="alsa_input.usb"))
        backend.set_audio_source("both")

        backend.start(None, str(tmp_path / "recording.mp4"))

        command = commands[0]
        tracks = [command[i + 1] for i, word in enumerate(command) if word == "-a"]
        assert tracks == [
            "default_output|alsa_input.usb", "default_output", "alsa_input.usb",
        ]
        assert command.count("-ac") == 1
