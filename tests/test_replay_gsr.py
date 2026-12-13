"""gpu-screen-recorder's replay mode: the command, and saving by signal. No
real recorder is run: the process is a fake that writes what one would."""

import signal
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF

from snipux.recording import RecordingOptions
from snipux.recording.gpu_screen_recorder import GpuScreenRecorderBackend
from snipux.replay import ReplayError, ReplaySettings, ReplayTarget
from snipux.replay import gsr
from snipux.replay.gsr import GsrReplayBuffer

_SAVE = getattr(signal, "SIGUSR1", None)
_needs_the_save_signal = pytest.mark.skipif(
    _SAVE is None, reason="gpu-screen-recorder is saved by SIGUSR1, which Windows has not"
)

_TARGET = ReplayTarget(QRectF(1920, 0, 2560, 1440), (2560, 1440))


class _Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class _Process:
    def __init__(self, folder: Path, *, dies=False):
        self.folder = folder
        self.dies = dies
        self.signals = []

    def poll(self):
        return 1 if self.dies else None

    def send_signal(self, sent):
        self.signals.append(sent)
        if sent == _SAVE:
            (self.folder / "Replay_2026-12-12_10-00-00.mp4").write_bytes(b"x")

    def wait(self, timeout=None):
        return 0


def _buffer(tmp_path, monkeypatch, *, dies=False):
    clock = _Clock()
    started = []

    def popen(command, **_kw):
        started.append(command)
        return _Process(tmp_path, dies=dies)

    monkeypatch.setattr(gsr, "mp4_is_finalised", lambda path: True)
    buffer = GsrReplayBuffer(
        popen=popen, which=lambda name: f"/usr/bin/{name}", clock=clock, sleep=clock.sleep
    )
    return buffer, started, clock


class TestTheCommand:
    def _command(self, **settings):
        return GsrReplayBuffer(which=lambda n: None).command(
            ["gsr"], ReplaySettings(**settings), _TARGET, Path("/buffer")
        )

    def test_replay_mode_on_disk_in_the_buffer_folder(self):
        command = self._command(keep_seconds=1800)

        assert command[command.index("-r") + 1] == "1800"
        assert command[command.index("-replay-storage") + 1] == "disk"
        assert command[command.index("-c") + 1] == "mp4"
        assert command[-2:] == ["-o", str(Path("/buffer"))]

    def test_the_monitor_as_a_region(self):
        command = self._command()

        assert command[command.index("-w") + 1] == "2560x1440+1920+0"

    def test_size_rate_and_a_constant_bitrate(self):
        command = self._command(resolution="1080", frame_rate=60, quality="high")

        assert command[command.index("-s") + 1] == "1920x1080"
        assert command[command.index("-f") + 1] == "60"
        assert command[command.index("-bm") + 1] == "cbr"
        assert command[command.index("-q") + 1] == "18000"

    def test_hardware_encoding_as_for_a_recording(self):
        command = self._command()

        assert command[command.index("-k") + 1] == "auto"

    def test_both_sounds_are_three_tracks(self):
        command = self._command(sound="both", microphone="usb-mic")
        tracks = [command[i + 1] for i, part in enumerate(command) if part == "-a"]

        assert tracks == ["default_output|usb-mic", "default_output", "usb-mic"]

    def test_no_sound_is_no_track(self):
        assert "-a" not in self._command(sound="off")


@_needs_the_save_signal
class TestSaving:
    def test_the_save_signal_and_the_file_it_writes(self, tmp_path, monkeypatch):
        buffer, _started, clock = _buffer(tmp_path, monkeypatch)
        buffer.start(ReplaySettings(keep_seconds=300), _TARGET, tmp_path)
        clock.now += 120

        snapshot = buffer.snapshot()

        assert buffer._process.signals == [_SAVE]
        assert snapshot.files[0].parent == snapshot.folder
        assert snapshot.files[0].is_file()
        assert snapshot.total_seconds == pytest.approx(121, abs=1)

    def test_never_more_than_it_keeps(self, tmp_path, monkeypatch):
        buffer, _started, clock = _buffer(tmp_path, monkeypatch)
        buffer.start(ReplaySettings(keep_seconds=60), _TARGET, tmp_path)
        clock.now += 600

        assert buffer.buffered_seconds() == 60

    def test_the_join_leaves_the_excess_to_the_export(self, tmp_path, monkeypatch):
        buffer, _started, clock = _buffer(tmp_path, monkeypatch)
        buffer.start(ReplaySettings(keep_seconds=600), _TARGET, tmp_path)
        clock.now += 600
        snapshot = buffer.snapshot()

        joined = buffer.join(snapshot, 60)

        assert joined.path == snapshot.files[0]
        assert joined.excess_seconds == pytest.approx(540, abs=1)

    def test_one_that_dies_at_once_says_so(self, tmp_path, monkeypatch):
        buffer, _started, _clock = _buffer(tmp_path, monkeypatch, dies=True)

        with pytest.raises(ReplayError):
            buffer.start(ReplaySettings(), _TARGET, tmp_path)
        assert not buffer.is_running()

    def test_stop_is_sigint_which_writes_nothing(self, tmp_path, monkeypatch):
        buffer, _started, _clock = _buffer(tmp_path, monkeypatch)
        buffer.start(ReplaySettings(), _TARGET, tmp_path)
        process = buffer._process

        buffer.stop()

        assert process.signals == [signal.SIGINT]
        assert not buffer.is_running()


class TestANormalRecordingIsUnchanged:
    def test_no_size_or_bitrate_reaches_its_command(self):
        backend = GpuScreenRecorderBackend(which=lambda n: "/usr/bin/gsr")
        backend.set_options(RecordingOptions())

        command = backend._command(["gsr"], QRectF(0, 0, 100, 100), "/out.mp4")

        assert "-s" not in command and "-bm" not in command and "-r" not in command

    def test_options_default_to_nothing_new(self):
        options = RecordingOptions()

        assert options.video_size is None and options.video_bitrate_kbps == 0
