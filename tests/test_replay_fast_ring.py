"""Instant replay with the fast Windows recorder: ffmpeg's segment muxer
writing the ring, the sound kept beside it in pieces, a save stopping and
restarting the take. Every ffmpeg here is a fake."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QRectF

from ffmpeg_fakes import FakeClock, FakeFfmpeg, FakeRun, FakeSystemSound
from snipux.platform.windows.dxgi_outputs import Output
from snipux.recording import RecorderRegistry
from snipux.recording.windows.fast import FastWindowsRecorder, probe
from snipux.recording.windows.fast.encoders import AMF, NVENC
from snipux.recording.windows.sound.convert import RATE
from snipux.recording.windows.sound.wave_pieces import WavePieces
from snipux.replay import ReplayError, ReplaySettings, ReplayTarget, buffer_for
from snipux.replay.fast_ring import FastReplay

TARGET = ReplayTarget(QRectF(-1920, 0, 1920, 1080), (1920, 1080))
OUTPUTS = [Output(0, 0, 2560, 1440), Output(-1920, 0, 0, 1080)]


def _found(*encoders, scales=False):
    probe.start(lambda: probe.Found("ffmpeg", tuple(encoders), scales))
    probe.result(5)


def _replay(ffmpeg, run=None, clock=None):
    FakeSystemSound.made.clear()
    return FastReplay(popen=ffmpeg, run=run or FakeRun(), outputs=lambda: OUTPUTS,
                      clock=clock or FakeClock(), system_sound=FakeSystemSound)


def _graph(process) -> str:
    return process.command[process.command.index("-filter_complex") + 1]


def _list_pieces(folder: Path, take: int, pieces) -> None:
    """What ffmpeg's segment muxer has written of take `take` so far."""
    lines = []
    for index, (start, end) in enumerate(pieces):
        name = f"take-{take:04d}-{index:05d}.mp4"
        (folder / name).write_bytes(b"piece")
        lines.append(f"{name},{start},{end}\n")
    (folder / f"take-{take:04d}.csv").write_text("".join(lines))


class TestStarting:
    def test_the_ring_grabs_the_monitor_by_its_dxgi_output(self, tmp_path):
        _found(NVENC)
        ffmpeg = FakeFfmpeg()

        _replay(ffmpeg).start(ReplaySettings(frame_rate=60, sound="off"), TARGET, tmp_path)

        command = ffmpeg.launched[0].command
        assert _graph(ffmpeg.launched[0]) == "ddagrab=output_idx=1:framerate=60:draw_mouse=1"
        # A keyframe every second, for a save to be cut at.
        assert command[command.index("-g") + 1] == "60"
        assert command[command.index("-b:v") + 1] == "9000k"
        assert command[command.index("-segment_list") + 1] == str(tmp_path / "take-0001.csv")
        assert command[-1] == str(tmp_path / "take-0001-%05d.mp4")

    def test_a_smaller_resolution_is_scaled_on_the_card_where_it_can_be(self, tmp_path):
        _found(NVENC, scales=True)
        ffmpeg = FakeFfmpeg()
        target = ReplayTarget(QRectF(0, 0, 1707, 960), (2560, 1440))

        _replay(ffmpeg).start(ReplaySettings(resolution="720", sound="off"), target, tmp_path)

        assert _graph(ffmpeg.launched[0]).endswith(",scale_d3d11=width=1280:height=720")

    def test_without_the_scaler_it_records_the_monitor_as_it_is(self, tmp_path):
        _found(NVENC, scales=False)
        ffmpeg = FakeFfmpeg()

        _replay(ffmpeg).start(ReplaySettings(resolution="720", sound="off"), TARGET, tmp_path)

        assert "scale_d3d11" not in _graph(ffmpeg.launched[0])

    def test_no_working_encoder_says_how_to_get_the_standard_recorder(self, tmp_path):
        _found()

        with pytest.raises(ReplayError, match="standard recorder"):
            _replay(FakeFfmpeg()).start(ReplaySettings(), TARGET, tmp_path)

    def test_it_is_the_buffer_the_fast_recorder_keeps_a_replay_with(self, monkeypatch):
        from snipux import platform

        monkeypatch.setattr(platform, "is_windows", lambda: True)
        _found(AMF)

        buffer = buffer_for(RecorderRegistry([FastWindowsRecorder()]))

        assert isinstance(buffer, FastReplay)
        assert buffer.off_thread and buffer.clashes_with_recording


class TestTheRing:
    def test_finished_pieces_are_kept_and_the_oldest_deleted(self, tmp_path):
        _found(NVENC)
        ffmpeg = FakeFfmpeg()
        replay = _replay(ffmpeg)
        replay.start(ReplaySettings(keep_seconds=30, sound="off"), TARGET, tmp_path)

        _list_pieces(tmp_path, 1, [(0, 20), (20, 40), (40, 60)])
        replay.roll()

        assert not (tmp_path / "take-0001-00000.mp4").exists()
        assert replay.buffered_seconds() == 30
        assert replay.is_running()

    def test_a_save_stops_the_take_keeps_it_and_starts_another(self, tmp_path):
        _found(NVENC)
        run = FakeRun()
        ffmpeg = FakeFfmpeg(pieces=[(0, 20), (20, 40), (40, 45)])
        replay = _replay(ffmpeg, run)
        replay.start(ReplaySettings(sound="off"), TARGET, tmp_path)

        snapshot = replay.snapshot()

        assert ffmpeg.launched[0].stdin.written == b"q"
        assert [p.name for p in snapshot.files] == [
            "take-0001-00000.mp4", "take-0001-00001.mp4", "take-0001-00002.mp4",
        ]
        assert snapshot.seconds == [20, 20, 5]
        assert len(ffmpeg.launched) == 2 and "take-0002" in ffmpeg.launched[1].command[-1]

        joined = replay.join(snapshot, 30.5)

        # 45s kept; the last 30.5 start 14.5s into the first piece, and the
        # copied picture starts at the keyframe before, a second at most.
        assert joined.excess_seconds == pytest.approx(0.5)
        assert joined.path.read_bytes() == b"joined"
        assert "-c:a" not in run.commands[0]
        video = next(text for name, text in run.lists[0].items() if "video" in name)
        assert "take-0001-00000.mp4'\ninpoint 14.000000\nfile" in video

    def test_its_sound_goes_with_each_piece_lined_up_by_the_end(self, tmp_path):
        _found(NVENC)
        clock = FakeClock(100.0)
        run = FakeRun()
        # 5s heard; 3.9s out_time + one frame at 10fps = 4s of video.
        ffmpeg = FakeFfmpeg(pieces=[(0, 2), (2, 4)], video_seconds=[3.9])
        replay = _replay(ffmpeg, run, clock)
        FakeSystemSound.finish_frames = RATE * 5
        try:
            replay.start(ReplaySettings(sound="both", frame_rate=10), TARGET, tmp_path)
            clock.now = 105.0
            snapshot = replay.snapshot()
        finally:
            FakeSystemSound.finish_frames = 480

        replay.join(snapshot, 4)

        command = run.commands[0]
        assert command.count("-map") == 4
        mix = next(text for name, text in run.lists[0].items() if name.endswith("sound0.txt"))
        assert "saving-1" in mix
        assert "inpoint 1.000000\noutpoint 3.000000" in mix
        assert "inpoint 3.000000\noutpoint 5.000000" in mix

    def test_it_gives_way_to_a_recording_and_comes_back(self, tmp_path):
        _found(NVENC)
        ffmpeg = FakeFfmpeg(pieces=[(0, 20)])
        replay = _replay(ffmpeg)
        replay.start(ReplaySettings(sound="off"), TARGET, tmp_path)

        replay.hold()
        assert ffmpeg.launched[0].returncode == 0
        assert replay.is_running()
        replay.release()

        assert len(ffmpeg.launched) == 2
        assert replay.buffered_seconds() == 20

    def test_an_ffmpeg_that_dies_is_noticed(self, tmp_path):
        _found(NVENC)
        ffmpeg = FakeFfmpeg()
        replay = _replay(ffmpeg)
        replay.start(ReplaySettings(sound="off"), TARGET, tmp_path)

        ffmpeg.launched[0].returncode = 1

        assert not replay.is_running()

    def test_stopping_deletes_everything_it_kept(self, tmp_path):
        _found(NVENC)
        ffmpeg = FakeFfmpeg(pieces=[(0, 20)])
        replay = _replay(ffmpeg)
        replay.start(ReplaySettings(sound="system"), TARGET, tmp_path)
        _list_pieces(tmp_path, 1, [(0, 20)])
        replay.roll()

        replay.stop()

        assert ffmpeg.launched[0].killed
        leftovers = [p.name for p in tmp_path.iterdir() if not p.name.endswith(".txt")]
        assert leftovers == []


class TestJoining:
    def test_the_first_pieces_sound_starts_where_its_picture_does(self):
        from snipux.replay.ring_takes import joined_entries

        sound = [
            [[(Path("a.wav"), 1.0, 1.5), (Path("b.wav"), 0.0, 19.5)]],
            [[(Path("b.wav"), 19.5, 20.0), (Path("c.wav"), 0.0, 19.5)]],
        ]

        video, tracks = joined_entries([Path("p0"), Path("p1")], sound, 2.0)

        assert video == [(Path("p0"), 2.0, None), Path("p1")]
        assert tracks == [[
            (Path("b.wav"), 1.5, 19.5),
            (Path("b.wav"), 19.5, 20.0), (Path("c.wav"), 0.0, 19.5),
        ]]

    def test_a_piece_without_sound_leaves_all_of_it_out(self):
        from snipux.replay.ring_takes import joined_entries

        sound = [[[(Path("a.wav"), 0.0, 20.0)]], None]

        assert joined_entries([Path("p0"), Path("p1")], sound, 0.0)[1] == []


class TestWavePieces:
    def test_a_long_sound_is_a_row_of_files_cut_where_asked(self, tmp_path):
        pieces = WavePieces(str(tmp_path / "mix"), 2.0)
        pieces.write(RATE * 5)
        pieces.close()

        assert sorted(p.name for p in tmp_path.iterdir()) == [
            "mix.00000.wav", "mix.00001.wav", "mix.00002.wav",
        ]
        assert pieces.whole
        assert pieces.stretches(1.5, 4.5) == [
            (tmp_path / "mix.00000.wav", 1.5, 2.0),
            (tmp_path / "mix.00001.wav", 0.0, 2.0),
            (tmp_path / "mix.00002.wav", 0.0, 0.5),
        ]

    def test_the_oldest_go_once_nothing_needs_them(self, tmp_path):
        pieces = WavePieces(str(tmp_path / "mix"), 2.0)
        pieces.write(b"\0" * 8 * RATE * 5)

        pieces.drop_before(4.5)

        assert sorted(p.name for p in tmp_path.iterdir()) == ["mix.00002.wav"]
        pieces.remove_all()
        assert list(tmp_path.iterdir()) == []
