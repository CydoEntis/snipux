"""A replay made of pieces from an ordinary recorder, faked: no recorder and
no ffmpeg are run."""

from pathlib import Path

import pytest
from PySide6.QtCore import QRectF

from snipux.recording import RecordingBackend
from snipux.replay import ReplayError, ReplaySettings, ReplayTarget
from snipux.replay.segmented import SegmentedReplay

_MONITOR = ReplayTarget(QRectF(0, 0, 1920, 1080), (1920, 1080))
_EVERYTHING = ReplayTarget(QRectF(0, 0, 3840, 1080), (3840, 1080), whole_desktop=True)


class _Recorder(RecordingBackend):
    """Writes a file on start, as a recorder would; remembers every call."""

    extension = "webm"
    calls: list = []

    def name(self):
        return "fake-recorder"

    def is_available(self):
        return True

    def start(self, rect, path):
        type(self).calls.append(("start", rect, Path(path).name))
        Path(path).write_bytes(b"piece")
        return path

    def stop(self):
        type(self).calls.append(("stop",))


class _Clock:
    now = 0.0

    def __call__(self):
        return self.now


@pytest.fixture
def made(tmp_path):
    _Recorder.calls = []
    clock = _Clock()
    joins = []

    def join(binary, tail, output):
        joins.append((binary, tail))
        output.write_bytes(b"joined")
        return output

    replay = SegmentedReplay(
        _Recorder, ffmpeg=lambda: "/usr/bin/ffmpeg", no_ffmpeg_reason="needs ffmpeg",
        join=join, clock=clock,
    )
    return replay, clock, joins, tmp_path / "buffer"


def _run(replay, clock, folder, pieces, keep=60, target=_MONITOR):
    replay.start(ReplaySettings(keep_seconds=keep), target, folder)
    for _ in range(pieces):
        clock.now += 20
        replay.roll()


class TestPieces:
    def test_a_monitor_is_recorded_as_its_rect(self, made):
        replay, clock, _joins, folder = made
        replay.start(ReplaySettings(), _MONITOR, folder)

        assert _Recorder.calls[0] == ("start", QRectF(0, 0, 1920, 1080), "piece-00001.webm")

    def test_every_monitor_is_no_rect(self, made):
        replay, _clock, _joins, folder = made
        replay.start(ReplaySettings(), _EVERYTHING, folder)

        assert _Recorder.calls[0][1] is None

    def test_the_oldest_pieces_are_deleted_from_disk(self, made):
        replay, clock, _joins, folder = made
        _run(replay, clock, folder, pieces=10, keep=60)

        on_disk = sorted(path.name for path in folder.glob("piece-*"))
        # Three whole pieces make the minute, and the one being recorded.
        assert on_disk == [f"piece-{n:05d}.webm" for n in (8, 9, 10, 11)]

    def test_buffered_counts_the_piece_being_recorded(self, made):
        replay, clock, _joins, folder = made
        _run(replay, clock, folder, pieces=1, keep=600)
        clock.now += 5

        assert replay.buffered_seconds() == pytest.approx(25)


class TestSaving:
    def test_the_snapshot_ends_at_the_press(self, made):
        replay, clock, _joins, folder = made
        _run(replay, clock, folder, pieces=2, keep=600)
        clock.now += 7

        snapshot = replay.snapshot()

        assert snapshot.seconds == [20, 20, 7]
        assert all(path.parent == snapshot.folder for path in snapshot.files)
        assert replay.is_running()

    def test_the_snapshot_survives_the_ring(self, made):
        replay, clock, _joins, folder = made
        _run(replay, clock, folder, pieces=3, keep=40)
        snapshot = replay.snapshot()
        for _ in range(10):
            clock.now += 20
            replay.roll()

        assert all(path.is_file() for path in snapshot.files)

    def test_the_last_minute_is_joined_from_the_newest(self, made):
        replay, clock, joins, folder = made
        _run(replay, clock, folder, pieces=6, keep=600)
        clock.now += 5
        snapshot = replay.snapshot()

        joined = replay.join(snapshot, 50)

        binary, tail = joins[0]
        assert binary == "/usr/bin/ffmpeg"
        assert [s.path.name for s in tail.segments] == [
            f"piece-{n:05d}.webm" for n in (4, 5, 6, 7)
        ]
        assert tail.inpoint == pytest.approx(15)
        assert joined.excess_seconds == 0
        assert joined.path.parent == snapshot.folder

    def test_no_ffmpeg_no_join(self):
        replay = SegmentedReplay(_Recorder, ffmpeg=lambda: None, no_ffmpeg_reason="needs ffmpeg")

        assert not replay.is_available()
        assert replay.unavailable_reason() == "needs ffmpeg"


class TestGivingWay:
    def test_a_hold_ends_the_piece_and_a_release_starts_one(self, made):
        replay, clock, _joins, folder = made
        _run(replay, clock, folder, pieces=1)
        _Recorder.calls.clear()

        replay.hold()
        replay.roll()
        replay.release()

        assert [call[0] for call in _Recorder.calls] == ["stop", "start"]

    def test_stop_deletes_every_piece(self, made):
        replay, clock, _joins, folder = made
        _run(replay, clock, folder, pieces=3)

        replay.stop()

        assert list(folder.glob("piece-*")) == []
        assert not replay.is_running()

    def test_a_lost_piece_is_said_and_recording_goes_on(self, made, tmp_path):
        replay, clock, _joins, folder = made
        _run(replay, clock, folder, pieces=1)

        def fails():
            raise RuntimeError("Shell said no")

        replay._backend.stop = fails
        with pytest.raises(ReplayError, match="Shell said no"):
            replay.roll()
        assert replay._current is not None


class TestTheWindowsRecorder:
    """Size and bitrate reach `QMediaRecorder` only when a replay asks."""

    class _Recorder:
        def __init__(self):
            self.calls = []

        def __getattr__(self, name):
            return lambda *args: self.calls.append((name, *args))

    def _built(self, **asked):
        from PySide6.QtCore import QSize
        from PySide6.QtMultimedia import QMediaFormat

        from snipux.recording.windows.pipeline import Audio, Destination, Pipeline

        class _Pipeline(Pipeline):
            start = pause = resume = stop = lambda self: None

        recorder = self._Recorder()
        factories = type("F", (), {"recorder": staticmethod(lambda: recorder)})()
        pipeline = _Pipeline(Destination("/x.mp4", QMediaFormat(), **asked), Audio(), [])
        pipeline._build_recorder(factories)
        return [call[0] for call in recorder.calls], recorder.calls, QSize

    def test_a_normal_recording_sets_neither(self):
        names, _calls, _size = self._built()

        assert "setVideoResolution" not in names and "setVideoBitRate" not in names

    def test_a_replay_sets_both(self):
        names, calls, size = self._built(video_size=(1280, 720), video_bitrate_kbps=4000)

        assert ("setVideoResolution", size(1280, 720)) in calls
        assert ("setVideoBitRate", 4_000_000) in calls
