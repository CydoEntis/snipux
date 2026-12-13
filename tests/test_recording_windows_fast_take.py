"""The fast Windows recorder recording: ffmpeg started, stopped with `q`,
paused in pieces, its sound lined up and put in -- and the Qt recorder
taking over wherever it cannot. Every ffmpeg here is a fake."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QRectF

from ffmpeg_fakes import FakeClock, FakeFfmpeg, FakeRun, FakeSystemSound
from snipux import platform
from snipux.recording import AUDIO_BOTH, AUDIO_MIC, AUDIO_SYSTEM, RecorderRegistry
from snipux.recording.backend import RecordingBackend
from snipux.recording.builders import build_windows_registry
from snipux.recording.options import RecordingOptions
from snipux.recording.windows import WindowsRecorderBackend
from snipux.recording.windows.fast import FastWindowsRecorder, mux, probe, take
from snipux.recording.windows.fast.area import Area
from snipux.recording.windows.fast.encoders import AMF, NVENC, QSV
from snipux.recording.windows.fast.process import FfmpegRun, out_seconds

AREA = Area(output=0, x=10, y=20, width=640, height=480)


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(platform, "is_windows", lambda: True)


def _found(*encoders):
    probe.start(lambda: probe.Found("ffmpeg", tuple(encoders)))
    probe.result(5)


def _recorder(ffmpeg, run=None, clock=None, **kwargs):
    FakeSystemSound.made.clear()
    return FastWindowsRecorder(
        popen=ffmpeg, run=run or FakeRun(), find_area=lambda rect: AREA,
        clock=clock or FakeClock(), system_sound=FakeSystemSound, **kwargs,
    )


class TestProgress:
    def test_the_last_out_time_is_how_far_it_has_written(self):
        text = "out_time_us=N/A\nprogress=continue\nout_time_us=1500000\nout_time_us=2250000\n"

        assert out_seconds(text) == 2.25
        assert out_seconds("out_time_us=N/A\n") is None


class TestFfmpegRun:
    def _run(self, ffmpeg, tmp_path):
        command = ["ffmpeg", "-progress", str(tmp_path / "p.txt"), "-c:v", "h264_nvenc",
                   str(tmp_path / "o.mp4")]
        return FfmpegRun(command, tmp_path / "p.txt", tmp_path / "log.txt", popen=ffmpeg)

    def test_stopping_sends_q_and_waits_for_the_file(self, tmp_path):
        ffmpeg = FakeFfmpeg(video_seconds=[3.0])
        run = self._run(ffmpeg, tmp_path)
        run.start()
        run.wait_until_writing(1)

        assert run.stop(1) is True
        assert ffmpeg.launched[0].stdin.written == b"q"
        assert run.seconds_written() == 3.0
        assert (tmp_path / "o.mp4").read_bytes() == b"video"

    def test_one_that_will_not_stop_is_killed(self, tmp_path):
        ffmpeg = FakeFfmpeg(hangs=True)
        run = self._run(ffmpeg, tmp_path)
        run.start()

        assert run.stop(0.01) is False
        assert ffmpeg.launched[0].killed

    def test_one_that_ends_at_once_says_why(self, tmp_path):
        run = self._run(FakeFfmpeg(failing={"h264_nvenc"}), tmp_path)
        run.start()

        with pytest.raises(RuntimeError, match="no capable device"):
            run.wait_until_writing(1)

    def test_one_that_never_writes_is_given_up_on(self, tmp_path):
        ffmpeg = FakeFfmpeg(silent={"h264_nvenc"})
        run = self._run(ffmpeg, tmp_path)
        run.start()

        with pytest.raises(RuntimeError, match="wrote nothing"):
            run.wait_until_writing(0.05)
        assert ffmpeg.launched[0].killed

    def test_it_is_started_without_a_console_window_on_windows(self, tmp_path, windows):
        ffmpeg = FakeFfmpeg()
        self._run(ffmpeg, tmp_path).start()

        assert ffmpeg.launched[0].kwargs["creationflags"] == 0x08000000


class TestAvailability:
    def test_only_on_windows(self, monkeypatch):
        monkeypatch.setattr(platform, "is_windows", lambda: False)

        assert not _recorder(FakeFfmpeg()).is_available()

    def test_before_the_probe_answers_an_ffmpeg_on_the_path_is_enough(self, windows, monkeypatch):
        monkeypatch.setattr(probe, "start", lambda finder=None: None)

        assert _recorder(FakeFfmpeg(), which=lambda name: "C:/ffmpeg.exe").is_available()
        assert not _recorder(FakeFfmpeg(), which=lambda name: None).is_available()

    def test_after_it_the_answer_decides(self, windows):
        _found()
        assert not _recorder(FakeFfmpeg()).is_available()

        probe.reset()
        _found(NVENC)
        assert _recorder(FakeFfmpeg()).is_available()

    def test_the_registry_tries_it_before_the_qt_recorder(self):
        names = [backend.name() for backend in build_windows_registry()]

        assert names == ["ffmpeg-ddagrab", "qt-native"]


class _Standin(RecordingBackend):
    """The Qt recorder, as far as the registry is concerned."""

    def __init__(self):
        self.started = []

    def name(self):
        return "qt-native"

    def is_available(self):
        return True

    def start(self, rect, path):
        self.started.append(path)
        return path

    def stop(self):
        pass


class TestStarting:
    def test_the_options_reach_the_grab(self, tmp_path, windows):
        _found(NVENC)
        ffmpeg = FakeFfmpeg()
        recorder = _recorder(ffmpeg)
        recorder.set_options(RecordingOptions(frame_rate=60, draw_cursor=False))

        recorder.start(QRectF(10, 20, 640, 480), str(tmp_path / "r.mp4"))

        graph = ffmpeg.launched[0].command[ffmpeg.launched[0].command.index("-filter_complex") + 1]
        assert graph == (
            "ddagrab=output_idx=0:framerate=60:draw_mouse=0"
            ":video_size=640x480:offset_x=10:offset_y=20"
        )

    def test_a_card_that_fails_gives_way_to_the_next(self, tmp_path, windows):
        _found(NVENC, AMF, QSV)
        ffmpeg = FakeFfmpeg(failing={"h264_nvenc"})
        recorder = _recorder(ffmpeg)

        recorder.start(None, str(tmp_path / "r.mp4"))

        assert [p.codec for p in ffmpeg.launched] == ["h264_nvenc", "h264_amf"]
        assert recorder.is_running()
        recorder.pause()
        recorder.resume()
        # The card that failed is not tried again for the next piece.
        assert ffmpeg.launched[-1].codec == "h264_amf"

    def test_with_none_working_the_qt_recorder_records(self, tmp_path, windows):
        _found(NVENC, QSV)
        ffmpeg = FakeFfmpeg(failing={"h264_nvenc", "h264_qsv"})
        qt = _Standin()
        registry = RecorderRegistry([_recorder(ffmpeg), qt])

        backend, _path = registry.start(None, str(tmp_path / "r.mp4"), AUDIO_SYSTEM)

        assert backend is qt and qt.started
        assert FakeSystemSound.made[0].calls[-1] == ("finish",)
        assert not list(tmp_path.glob("*.wav"))

    def test_with_no_usable_ffmpeg_it_is_never_started(self, tmp_path, windows):
        _found()
        ffmpeg = FakeFfmpeg()

        with pytest.raises(RuntimeError, match="no ffmpeg with a working"):
            _recorder(ffmpeg).start(None, str(tmp_path / "r.mp4"))
        assert ffmpeg.launched == []

    def test_a_card_that_never_writes_is_given_up_on(self, tmp_path, windows, monkeypatch):
        monkeypatch.setattr(take, "START_SECONDS", 0.05)
        _found(NVENC, AMF)
        ffmpeg = FakeFfmpeg(silent={"h264_nvenc"})

        _recorder(ffmpeg).start(None, str(tmp_path / "r.mp4"))

        assert ffmpeg.launched[0].killed
        assert ffmpeg.launched[1].codec == "h264_amf"

    def test_qt_recorder_is_left_as_it_was(self):
        qt = WindowsRecorderBackend()

        assert qt.name() == "qt-native"
        assert qt.can_pause and qt.mixes_sound and not qt.records_whole_desktop


class TestStopping:
    def test_one_piece_without_sound_becomes_the_recording(self, tmp_path, windows):
        _found(NVENC)
        run = FakeRun()
        recorder = _recorder(FakeFfmpeg(video_seconds=[4.0]), run)
        path = tmp_path / "r.mp4"
        recorder.start(None, str(path))

        recorder.stop()

        assert path.read_bytes() == b"video"
        assert run.commands == []
        assert sorted(p.name for p in tmp_path.iterdir()) == ["r.mp4"]

    def test_a_pause_makes_pieces_joined_on_stop(self, tmp_path, windows):
        _found(NVENC)
        run = FakeRun()
        ffmpeg = FakeFfmpeg(video_seconds=[2.0, 3.0])
        recorder = _recorder(ffmpeg, run)
        path = tmp_path / "r.mp4"
        recorder.start(None, str(path))

        assert recorder.pause() is True
        assert not ffmpeg.launched[0].poll()  # finished, exit code 0
        recorder.resume()
        recorder.stop()

        assert len(ffmpeg.launched) == 2
        listing = next(text for name, text in run.lists[0].items() if "video" in name)
        assert "r.mp4.piece1.mp4" in listing and "r.mp4.piece2.mp4" in listing
        assert path.read_bytes() == b"joined"
        assert sorted(p.name for p in tmp_path.iterdir()) == ["r.mp4"]

    def test_the_sound_is_lined_up_by_the_end_of_each_piece(self, tmp_path, windows):
        _found(NVENC)
        clock = FakeClock(100.0)
        run = FakeRun()
        # 5.0s heard, 4.0s of video (out_time 3.9 + one frame at 10fps).
        recorder = _recorder(FakeFfmpeg(video_seconds=[3.9]), run, clock)
        recorder.set_options(RecordingOptions(frame_rate=10))
        recorder.set_audio_source(AUDIO_SYSTEM)
        recorder.start(None, str(tmp_path / "r.mp4"))
        clock.now = 105.0

        recorder.stop()

        sound = FakeSystemSound.made[0]
        assert sound.calls[:2] == [("start",), ("begin", 100.0)]
        listing = next(text for name, text in run.lists[0].items() if "sound0" in name)
        assert "inpoint 1.000000\noutpoint 5.000000" in listing

    def test_both_sounds_are_three_tracks(self, tmp_path, windows):
        _found(NVENC)
        run = FakeRun()
        recorder = _recorder(FakeFfmpeg(), run)
        recorder.set_audio_source(AUDIO_BOTH)
        recorder.start(None, str(tmp_path / "r.mp4"))

        recorder.stop()

        command = run.commands[0]
        assert command[command.index("-map"):command.index("-c:v")] == [
            "-map", "0:v:0", "-map", "1:a:0", "-map", "2:a:0", "-map", "3:a:0",
        ]
        assert "-c:a" in command and "aac" in command

    def test_the_microphone_alone_is_heard_as_the_microphone(self, tmp_path, windows):
        _found(NVENC)
        recorder = _recorder(FakeFfmpeg())
        recorder.set_audio_source(AUDIO_MIC)
        recorder.start(None, str(tmp_path / "r.mp4"))

        assert FakeSystemSound.made[0].source == AUDIO_MIC
        recorder.discard()

    def test_sound_that_will_not_go_in_leaves_the_video_and_says_so(self, tmp_path, windows):
        _found(NVENC)
        run = FakeRun(fail=1)
        recorder = _recorder(FakeFfmpeg(), run)
        recorder.set_audio_source(AUDIO_SYSTEM)
        path = tmp_path / "r.mp4"
        recorder.start(None, str(path))

        recorder.stop()

        assert len(run.commands) == 2 and "-c:a" not in run.commands[1]
        assert path.read_bytes() == b"joined"
        assert "could not be put into the recording" in recorder.take_warning()

    def test_pieces_that_will_not_join_are_kept(self, tmp_path, windows):
        from snipux.recording import RecordingPartsError

        _found(NVENC)
        recorder = _recorder(FakeFfmpeg(), FakeRun(fail=5))
        recorder.start(None, str(tmp_path / "r.mp4"))
        recorder.pause()
        recorder.resume()

        with pytest.raises(RecordingPartsError) as raised:
            recorder.stop()
        assert all(Path(part).is_file() for part in raised.value.parts)

    def test_discarding_leaves_nothing(self, tmp_path, windows):
        _found(NVENC)
        ffmpeg = FakeFfmpeg()
        recorder = _recorder(ffmpeg)
        recorder.set_audio_source(AUDIO_BOTH)
        recorder.start(None, str(tmp_path / "r.mp4"))

        recorder.discard()

        assert ffmpeg.launched[0].killed
        assert list(tmp_path.iterdir()) == []

    def test_an_ffmpeg_that_dies_is_noticed(self, tmp_path, windows):
        _found(NVENC)
        ffmpeg = FakeFfmpeg()
        recorder = _recorder(ffmpeg)
        recorder.start(None, str(tmp_path / "r.mp4"))
        assert recorder.is_running()

        ffmpeg.launched[0].returncode = 1

        assert not recorder.is_running()


class TestLiningUp:
    def test_each_piece_loses_what_was_heard_before_its_first_frame(self):
        pieces = [mux.Piece(Path("a"), 5.0, 4.5), mux.Piece(Path("b"), 3.0, 2.0)]

        assert mux.kept_sound(pieces) == [(0.5, 5.0), (6.0, 8.0)]

    def test_video_longer_than_the_sound_keeps_all_of_it(self):
        assert mux.kept_sound([mux.Piece(Path("a"), 2.0, 2.1)]) == [(0.0, 2.0)]

    def test_the_join_copies_the_picture_and_encodes_the_sound(self, tmp_path):
        command = mux.mux_command(
            "ffmpeg", tmp_path / "v.txt", [tmp_path / "s.txt"], tmp_path / "o.mp4"
        )

        assert command == [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-f", "concat", "-safe", "0", "-i", str(tmp_path / "v.txt"),
            "-f", "concat", "-safe", "0", "-i", str(tmp_path / "s.txt"),
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
            str(tmp_path / "o.mp4"),
        ]

    def test_the_concat_list_quotes_and_cuts(self, tmp_path):
        text = mux.concat_text([tmp_path / "it's.mp4", (tmp_path / "s.wav", 1.5, 4.25)])

        quoted = str((tmp_path / "it's.mp4").resolve()).replace("'", "'\\''")
        assert f"file '{quoted}'" in text and "'\\''" in quoted
        assert "inpoint 1.500000\noutpoint 4.250000" in text
