"""The microphone and the computer's sound at once on Windows: mixed for the
recorder, and each put in beside the mix as a track of its own."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtMultimedia import QMediaFormat, QMediaRecorder
from PySide6.QtWidgets import QApplication

from snipux import ffmpeg as ffmpeg_module, platform
from snipux.recording import AUDIO_BOTH, RecordingOptions, lost_sound

from recording_fakes import FakeScreenCapture, windows_backend

EITHER_PATH = pytest.mark.parametrize("rect", [None, QRectF(0, 0, 100, 100)])


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


class FakeBothSounds:
    """`SystemSound` given the microphone: writes each sound's file as it
    finishes, as the real one does."""

    def __init__(self, open_microphone=None, apart=()):
        self.open_microphone = open_microphone
        self.buffer_input = object()
        self.apart = [SimpleNamespace(path=path, whole=False) for path in apart]
        self.finished = False

    def start(self):
        pass

    def begin(self, at):
        pass

    def finish(self):
        self.finished = True
        for wave in self.apart:
            Path(wave.path).write_bytes(b"RIFF")
            wave.whole = True

    def take_warning(self):
        return None


class FakeRun:
    """`subprocess.run` for the system ffmpeg: writes the file asked for."""

    def __init__(self, returncode=0):
        self.commands = []
        self.returncode = returncode

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        if self.returncode == 0:
            Path(command[-1]).write_bytes(b"three tracks")
        return SimpleNamespace(returncode=self.returncode, stderr="Invalid data", stdout="")


@pytest.fixture
def made():
    return SimpleNamespace(sounds=[], run=FakeRun())


def _backend(made, **overrides):
    def sounds(**kwargs):
        made.sounds.append(FakeBothSounds(**kwargs))
        return made.sounds[-1]

    overrides.setdefault("ffmpeg_run", made.run)
    backend = windows_backend(system_sound_factory=sounds, **overrides)
    backend.set_audio_source(AUDIO_BOTH)
    return backend


@pytest.fixture
def with_ffmpeg(monkeypatch):
    monkeypatch.setattr(
        ffmpeg_module, "probe",
        lambda: ffmpeg_module.Capabilities("C:/ffmpeg/ffmpeg.exe", pulse_input=False, opus=False),
    )


def _recorded(tmp_path, made, rect=None, **overrides):
    backend = _backend(made, **overrides)
    path = str(tmp_path / "out.mp4")
    backend.start(rect, path)
    Path(path).write_bytes(b"the mix")
    return backend, path


def _waves(tmp_path):
    return sorted(path.name for path in tmp_path.glob("*.wav"))


class TestBothAreOneSound:
    def test_the_recorder_takes_both_at_once(self, made):
        backend = _backend(made)

        assert backend.mixes_sound
        assert backend.audio_source == AUDIO_BOTH

    @EITHER_PATH
    def test_the_microphone_is_mixed_in_not_handed_to_the_recorder(self, made, rect):
        backend = _backend(made)

        backend.start(rect, "C:/tmp/out.mp4")

        pipeline = backend._pipeline
        session = getattr(pipeline, "encode_session", None) or pipeline.session
        (sound,) = made.sounds
        assert session.audio_buffer_input is sound.buffer_input
        assert session.audio_input is None
        assert pipeline.recorder.media_format.audioCodec() == QMediaFormat.AudioCodec.AAC
        assert [wave.path for wave in sound.apart] == [
            "C:/tmp/out.mp4.system.wav", "C:/tmp/out.mp4.mic.wav",
        ]

    def test_the_chosen_microphone_is_the_one_heard(self, made, monkeypatch):
        opened = []
        monkeypatch.setattr(
            platform.current, "open_microphone", lambda device: opened.append(device)
        )
        backend = _backend(made)
        backend.set_options(RecordingOptions(microphone="{0.0.1}.{usb}"))
        backend.start(None, "C:/tmp/out.mp4")

        made.sounds[0].open_microphone()

        assert opened == ["{0.0.1}.{usb}"]


class TestTheTracksAreAdded:
    def test_the_mix_first_then_the_computer_then_the_microphone(
        self, tmp_path, made, with_ffmpeg
    ):
        backend, path = _recorded(tmp_path, made)

        backend.stop()

        (command,) = made.run.commands
        maps = [command[i + 1] for i, word in enumerate(command) if word == "-map"]
        assert maps == ["0:v:0", "0:a:0", "1:a:0", "2:a:0"]
        inputs = [command[i + 1] for i, word in enumerate(command) if word == "-i"]
        assert inputs == [path, f"{path}.system.wav", f"{path}.mic.wav"]
        assert command[command.index("-c") + 1] == "copy"
        assert command[command.index("-c:a:1") + 1] == "aac"
        assert Path(path).read_bytes() == b"three tracks"
        assert _waves(tmp_path) == []
        assert backend.take_warning() is None

    def test_without_ffmpeg_the_mix_is_all_there_is(self, tmp_path, made):
        backend, path = _recorded(tmp_path, made)

        backend.stop()

        assert made.run.commands == []
        assert Path(path).read_bytes() == b"the mix"
        assert _waves(tmp_path) == []
        assert backend.take_warning() is None

    def test_an_ffmpeg_that_fails_leaves_the_mix_and_says_so(
        self, tmp_path, made, with_ffmpeg
    ):
        made.run.returncode = 1
        backend, path = _recorded(tmp_path, made)

        backend.stop()

        assert Path(path).read_bytes() == b"the mix"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["out.mp4"]
        assert backend.take_warning() == lost_sound.not_apart()
        assert backend.take_warning() is None

    def test_an_ffmpeg_that_will_not_run_is_the_same(self, tmp_path, made, with_ffmpeg):
        def refuse(command, **kwargs):
            raise PermissionError("not allowed")

        backend, path = _recorded(tmp_path, made, ffmpeg_run=refuse)

        backend.stop()

        assert Path(path).read_bytes() == b"the mix"
        assert backend.take_warning() == lost_sound.not_apart()

    def test_a_sound_not_written_in_full_is_not_put_in(self, tmp_path, made, with_ffmpeg):
        backend, path = _recorded(tmp_path, made)
        made.sounds[0].finish = lambda: None

        backend.stop()

        assert made.run.commands == []
        assert backend.take_warning() == lost_sound.not_apart()

    def test_a_recording_with_one_sound_runs_no_ffmpeg(self, tmp_path, made, with_ffmpeg):
        backend, path = _recorded(tmp_path, made)
        backend.stop()
        backend.set_audio_source("system")
        backend.start(None, str(tmp_path / "next.mp4"))

        backend.stop()

        assert len(made.run.commands) == 1


class TestNothingIsLeftBehind:
    def test_a_discard_puts_nothing_together(self, tmp_path, made, with_ffmpeg):
        backend, path = _recorded(tmp_path, made)

        backend.discard()

        assert made.run.commands == []
        assert _waves(tmp_path) == []

    def test_a_recording_that_failed_keeps_no_sound(self, tmp_path, made, with_ffmpeg):
        backend, path = _recorded(tmp_path, made)
        recorder = backend._pipeline.recorder
        recorder._error = QMediaRecorder.Error.ResourceError
        recorder._error_string = "Could not initialize encoder"
        recorder.errorChanged.emit()

        with pytest.raises(RuntimeError, match="Could not initialize encoder"):
            backend.stop()

        assert made.run.commands == []
        assert _waves(tmp_path) == []

    @EITHER_PATH
    def test_nor_does_one_that_never_started(self, tmp_path, made, rect):
        backend = _backend(
            made, screen_capture_factory=lambda: FakeScreenCapture(fail_message="no capture")
        )

        with pytest.raises(RuntimeError, match="no capture"):
            backend.start(rect, str(tmp_path / "out.mp4"))

        assert made.sounds[0].finished
        assert _waves(tmp_path) == []
