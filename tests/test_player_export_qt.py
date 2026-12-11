"""Exporting where there is no ffmpeg: the recorder, and the GIF."""

from __future__ import annotations

import time

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImageReader
from PySide6.QtMultimedia import QMediaRecorder, QVideoFrame, QVideoFrameFormat
from PySide6.QtWidgets import QApplication

from player_support import (
    _a_current_ffmpeg,  # noqa: F401 - a fixture
    _Input,
    _mark,
    _picture,
    _Recorder,
    qapp,  # noqa: F401 - a fixture
)

from snipux.design import tokens
from snipux.player import TrimState
from snipux.player.export import GifExporter, Mp4Exporter
from snipux.player.export.mp4 import recorder as mp4_recorder
from snipux.shapes import Blackout


class TestAnExportWithoutFfmpeg:
    """`Exporter` past the decoder, with the recorder faked: a real one is
    what no test may run."""

    @pytest.fixture
    def export(self, tmp_path):
        exporter = Mp4Exporter(
            tmp_path / "in.webm", tmp_path / "out.mp4",
            TrimState(duration=10.0, start=2.0, end=6.0), muted=False,
        )
        exporter._recorder.recorder = _Recorder()
        exporter._recorder.video_input = _Input()
        exporter._source.player = type("P", (), {"stop": lambda self: None})()
        exporter.said = []
        exporter.finished.connect(lambda path: exporter.said.append(("finished", path)))
        exporter.failed.connect(lambda why: exporter.said.append(("failed", why)))
        return exporter

    @staticmethod
    def _frame(seconds):
        frame = QVideoFrame(
            QVideoFrameFormat(QSize(4, 4), QVideoFrameFormat.PixelFormat.Format_BGRX8888)
        )
        frame.setStartTime(int(seconds * 1_000_000))
        return frame

    def _feed(self, export, *times):
        for seconds in times:
            export._source.on_frame(self._frame(seconds))
        QApplication.processEvents()

    def test_timestamps_always_increase(self, export):
        # The frames before the in-point were all laid at zero, and the
        # encoder refuses a timestamp that does not increase.
        self._feed(export, 1.96, 1.97, 1.99, 2.0, 2.0333, 2.0333, 2.0667)

        sent = export._recorder.video_input.sent
        assert sent[0] == 0
        assert all(later > earlier for earlier, later in zip(sent, sent[1:]))

    def test_the_recorder_is_stopped_only_once_every_frame_is_in(self, export):
        self._feed(export, 2.0)
        export._recorder.video_input.open = False
        self._feed(export, 2.1, 2.2, 6.5)
        assert not export._recorder.recorder.stopped

        export._recorder.video_input.open = True
        export._recorder.drain()

        assert export._recorder.recorder.stopped
        assert len(export._recorder.video_input.sent) == 3
        export._recorder._finish_timer.stop()

    @pytest.mark.parametrize("accepted", [True, False])
    def test_a_recorder_that_fails_on_a_frame_fails_the_export_only(
        self, export, accepted
    ):
        recorder = export._recorder

        def send(frame):
            recorder.failed.emit("the encoder gave up")
            return accepted

        recorder.video_input.sendVideoFrame = send
        self._feed(export, 2.0, 2.1)

        assert export.said == [("failed", "the encoder gave up")]
        assert recorder.waiting == 0

    def test_it_waits_for_a_finished_file(self, export, tmp_path, monkeypatch):
        whole = []
        monkeypatch.setattr(mp4_recorder, "mp4_is_finalised", lambda path: bool(whole))
        self._feed(export, 2.0, 6.5)
        export._part.write_bytes(b"....")

        export._recorder.check_finished()
        export._recorder.recorder.state = QMediaRecorder.RecorderState.StoppedState
        export._recorder.check_finished()
        assert export.said == []

        whole.append(True)
        export._recorder.check_finished()
        assert export.said == [("finished", str(tmp_path / "out.mp4"))]
        assert [path.name for path in tmp_path.iterdir()] == ["out.mp4"]

    def test_an_error_while_the_file_is_closing_is_a_failure(self, export, tmp_path):
        self._feed(export, 2.0, 6.5)
        export._part.write_bytes(b"....")

        export._fail("No space left on device")
        export._recorder.check_finished()

        assert export.said == [("failed", "No space left on device")]
        assert list(tmp_path.iterdir()) == []

    def test_a_file_never_finished_is_a_failure(self, export):
        self._feed(export, 2.0, 6.5)
        export._recorder._give_up_at = 0.0

        export._recorder.check_finished()

        assert [kind for kind, _ in export.said] == ["failed"]

    def test_a_range_with_no_frames_in_it_is_a_failure(self, export):
        self._feed(export, 6.5)

        assert [kind for kind, _ in export.said] == ["failed"]


class TestAnExportThatRunsAhead:
    """More decoded than written: the source waits, and then goes on."""

    def test_it_is_paused_slowed_and_started_again(self, tmp_path):
        calls = []

        class _Source:
            def pause(self):
                calls.append("pause")

            def play(self):
                calls.append("play")

            def stop(self):
                pass

            def setPlaybackRate(self, rate):  # noqa: N802 - Qt spelling
                calls.append(rate)

        exporter = Mp4Exporter(
            tmp_path / "in.webm", tmp_path / "out.mp4",
            TrimState(duration=10.0, start=0.0, end=10.0), muted=True,
        )
        exporter._source.player = _Source()
        exporter._recorder.recorder = _Recorder()
        exporter._recorder.video_input = _Input()
        exporter._recorder.video_input.open = False
        picture = _picture(width=8, height=6)

        for number in range(exporter._HOLD_AT + 3):
            exporter._source.pending.append((number / 30, picture))
            exporter._source.keep_pace()
            exporter._pump()
        assert calls == ["pause", exporter._source.PLAY_RATE / 2]

        exporter._recorder.video_input.open = True
        exporter._recorder.drain()

        assert calls[2:] == ["play"]
        assert len(exporter._recorder.video_input.sent) == exporter._HOLD_AT + 3

    def test_the_rate_has_a_floor(self, tmp_path):
        exporter = Mp4Exporter(
            tmp_path / "in.webm", tmp_path / "out.mp4",
            TrimState(duration=10.0, start=0.0, end=10.0), muted=True,
        )
        rates = []
        exporter._source.player = type(
            "P", (),
            {
                "pause": lambda s: None, "play": lambda s: None,
                "setPlaybackRate": lambda s, rate: rates.append(rate),
            },
        )()

        for _ in range(8):
            exporter._source.pending = [None] * exporter._HOLD_AT
            exporter._source.keep_pace()
            exporter._source.pending = []
            exporter._source.keep_pace()

        assert rates[-1] == exporter._source.SLOWEST_RATE


class TestAGifWithoutFfmpeg:
    """`GifExporter` past the decoder."""

    @pytest.fixture
    def export(self, tmp_path):
        exporter = GifExporter(
            tmp_path / "in.webm", tmp_path / "out.gif",
            TrimState(duration=10.0, start=2.0, end=3.0),
        )
        exporter._source.player = type(
            "P", (),
            {
                name: lambda *_: None
                for name in ("stop", "pause", "play", "setPlaybackRate")
            },
        )()
        exporter.said = []
        exporter.finished.connect(lambda path: exporter.said.append(("finished", path)))
        exporter.failed.connect(lambda why: exporter.said.append(("failed", why)))
        return exporter

    def _run(self, export, until=3.2, rate=30):
        for number in range(round((until - 2.0) * rate)):
            frame = QVideoFrame(
                QVideoFrameFormat(QSize(8, 6), QVideoFrameFormat.PixelFormat.Format_BGRX8888)
            )
            assert frame.map(QVideoFrame.MapMode.WriteOnly)
            bits = frame.bits(0)
            bits = bits[:frame.mappedBytes(0)]
            bits[0:frame.mappedBytes(0)] = bytes((number * 8 % 256,)) * frame.mappedBytes(0)
            frame.unmap()
            # Whole milliseconds, as a WebM has them.
            frame.setStartTime(round((2.0 + number / rate) * 1000) * 1000)
            export._source.on_frame(frame)
        QApplication.processEvents()

    def _wait(self, export):
        deadline = time.monotonic() + 10
        while not export.said and time.monotonic() < deadline:
            QApplication.processEvents()

    def test_it_is_whole_and_fifteen_to_the_second(self, export, tmp_path):
        self._run(export)
        self._wait(export)

        assert export.said == [("finished", str(tmp_path / "out.gif"))]
        assert [path.name for path in tmp_path.iterdir()] == ["out.gif"]
        reader = QImageReader(str(tmp_path / "out.gif"))
        assert reader.imageCount() == 15

    def test_the_marks_are_on_every_frame(self, export, tmp_path):
        export._marks = [_mark(Blackout, (0, 0), (4, 6))]
        self._run(export)
        self._wait(export)

        reader = QImageReader(str(tmp_path / "out.gif"))
        frames = [reader.read() for _ in range(reader.imageCount())]
        assert all(f.pixelColor(1, 1) == QColor(tokens.BLACKOUT_FILL) for f in frames)
        assert any(f.pixelColor(6, 3).red() > 100 for f in frames)

    def test_cancelling_leaves_nothing(self, export, tmp_path):
        self._run(export, until=2.5)

        export.cancel()
        QApplication.processEvents()

        assert list(tmp_path.iterdir()) == [] and export.said == []

    def test_a_folder_that_cannot_be_written_is_a_failure(self, export, tmp_path):
        export._file.part = tmp_path / "not" / "there.gif"
        self._run(export)
        self._wait(export)

        assert [kind for kind, _why in export.said] == ["failed"]
