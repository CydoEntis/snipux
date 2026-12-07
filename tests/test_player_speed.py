"""Playing stretches of a recording faster: the two clocks, every exporter,
the marks and close-ups that must still land on their moment, and the rail."""

from __future__ import annotations

import time
from array import array
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QRect, QSize, Qt
from PySide6.QtGui import QColor, QImageReader
from PySide6.QtMultimedia import QVideoFrame, QVideoFrameFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from player_support import (
    _a_current_ffmpeg,  # noqa: F401 - a fixture
    _FakeExporter,
    _Input,
    _mark,
    _picture,
    _Recorder,
    _recording,
    exporting,  # noqa: F401 - a fixture
    qapp,  # noqa: F401 - a fixture
    rail,  # noqa: F401 - a fixture
    windows,  # noqa: F401 - a fixture
)

from snipux.design import tokens
from snipux.player import TrimState
from snipux.player.closeups.fromtaps import close_up_at
from snipux.player.closeups.path import ViewPath
from snipux.player.export import FfmpegExporter, GifExporter, Mp4Exporter
from snipux.player.export.kept import KeptRange
from snipux.player.export.mp4.faster import FADE, GRAIN, kept_sound
from snipux.player.export.mp4.sound import SoundFeed
from snipux.player.speed import Stretch, output_time, paced, source_time, with_stretch
from snipux.shapes import Rectangle

_C = tokens.PlayerColor


def _state(*stretches, cuts=(), duration=20.0):
    return TrimState(
        duration=duration, start=0.0, end=duration, cuts=list(cuts),
        stretches=list(stretches), fps=30.0,
    )


class TestTheTwoClocks:
    """Source time is the recording's; output time is the export's."""

    def test_a_stretch_at_four_times_lasts_a_quarter(self):
        state = _state(Stretch(2.0, 6.0, 4))

        assert state.length == pytest.approx(17.0)
        assert state.within(2.0) == pytest.approx(2.0)
        assert state.within(4.0) == pytest.approx(2.5)
        assert state.within(6.0) == pytest.approx(3.0)
        assert state.within(10.0) == pytest.approx(7.0)

    def test_and_back_again(self):
        state = _state(Stretch(2.0, 6.0, 4), cuts=[(8.0, 9.0)])

        for output in (0.0, 1.5, 2.5, 3.0, 4.9, 5.0, 7.5, 15.0):
            assert state.within(state.source_at(output)) == pytest.approx(output)
        assert state.source_at(2.5) == pytest.approx(4.0)
        assert state.source_at(5.5) == pytest.approx(9.5)

    def test_a_cut_inside_a_stretch_takes_its_source_time_out(self):
        state = _state(Stretch(2.0, 10.0, 2), cuts=[(4.0, 6.0)])

        assert state.pieces == [(0.0, 2.0, 1), (2.0, 4.0, 2), (6.0, 10.0, 2), (10.0, 20.0, 1)]
        assert state.length == pytest.approx(2 + 1 + 2 + 10)

    def test_pieces_work_in_any_unit(self):
        # The sound of an export counts in frames of sound.
        pieces = paced([(0, 48000)], [Stretch(12000, 24000, 2)])

        assert pieces == [(0, 12000, 1), (12000, 24000, 2), (24000, 48000, 1)]
        assert output_time(24000, pieces) == 18000
        assert source_time(18000, pieces) == 24000

    def test_a_new_speed_over_part_of_one_splits_it(self):
        stretches = with_stretch([Stretch(2.0, 10.0, 2)], 4.0, 6.0, 8)

        assert stretches == [Stretch(2.0, 4.0, 2), Stretch(4.0, 6.0, 8), Stretch(6.0, 10.0, 2)]

    def test_normal_speed_takes_it_out(self):
        assert with_stretch([Stretch(2.0, 10.0, 2)], 2.0, 10.0, 1) == []

    def test_sped_up_is_an_edit(self):
        assert _state(Stretch(2.0, 6.0, 2)).trimmed
        assert not _state().trimmed


class TestFfmpeg:
    def _arguments(self, tmp_path, state, **more):
        return FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / "out.mp4", state, "mp4",
            **{"muted": False, "binary": "/usr/bin/ffmpeg", "fps": 30.0, **more},
        ).arguments()

    @staticmethod
    def _graph(args):
        return args[args.index("-filter_complex") + 1]

    def test_the_picture_is_retimed_and_the_output_lasts_what_is_written(self, tmp_path):
        args = self._arguments(tmp_path, _state(Stretch(2.0, 6.0, 4)))

        graph = self._graph(args)
        assert (
            "setpts='(lt(T,1.9867)*(0.0000+(T-0.0000)/1)"
            "+gte(T,1.9867)*lt(T,5.9867)*(1.9867+(T-1.9867)/4)"
            "+gte(T,5.9867)*(2.9867+(T-5.9867)/1))/TB'" in graph
        )
        assert "select=" not in graph
        assert args[args.index("-t") + 1] == "17.000"
        # A constant rate is what drops the frames that land in one slot.
        assert args[args.index("-r") + 1] == "30"

    @pytest.mark.parametrize("times, chain", [
        (2, ",atempo=2.0"),
        (4, ",atempo=2.0,atempo=2.0"),
        (8, ",atempo=2.0,atempo=2.0,atempo=2.0"),
    ])
    def test_the_sound_is_tempo_changed_two_at_a_time(self, tmp_path, times, chain):
        graph = self._graph(self._arguments(tmp_path, _state(Stretch(2.0, 6.0, times))))

        assert f"atrim=1.9867:5.9867,asetpts=PTS-STARTPTS{chain}[t1]" in graph
        assert "atrim=0.0000:1.9867,asetpts=PTS-STARTPTS[t0]" in graph
        assert "concat=n=3:v=0:a=1[sound]" in graph

    def test_with_a_cut_the_frames_in_it_are_still_selected_out(self, tmp_path):
        graph = self._graph(
            self._arguments(tmp_path, _state(Stretch(6.0, 10.0, 2), cuts=[(2.0, 4.0)]))
        )

        assert "select='not(gte(t,1.9867)*lt(t,3.9867))'" in graph
        assert "concat=n=4" in graph

    def test_muted_it_names_no_sound(self, tmp_path):
        args = self._arguments(tmp_path, _state(Stretch(2.0, 6.0, 2)), muted=True)

        assert "atrim" not in self._graph(args)
        assert args.count("-map") == 1

    def test_the_video_is_never_copied(self, tmp_path):
        args = self._arguments(tmp_path, _state(Stretch(2.0, 6.0, 2)), muted=True)

        assert "copy" not in args

    def test_a_gif_is_retimed_too(self, tmp_path):
        args = FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / "out.gif", _state(Stretch(2.0, 6.0, 8)), "gif",
            muted=False, binary="/usr/bin/ffmpeg", fps=30.0,
        ).arguments()

        graph = self._graph(args)
        assert graph.index("setpts=") < graph.index("fps=15")
        assert "atempo" not in graph


class TestWithoutFfmpeg:
    def test_three_frames_in_four_are_left_out_of_a_stretch_at_four(self):
        kept = KeptRange.of(_state(Stretch(2.0, 6.0, 4)))

        frames = [n / 30 for n in range(60, 72)]
        written = [at for at in frames if not kept.skips(at, 30.0)]

        assert written == pytest.approx([2.0, 2 + 4 / 30, 2 + 8 / 30])
        # And those that are come a frame apart.
        offsets = [kept.offset(at) for at in written]
        assert offsets == pytest.approx([2.0, 2 + 1 / 30, 2 + 2 / 30])
        assert not kept.skips(7 / 30, 30.0)

    def test_an_mp4_has_its_frames_a_frame_apart(self, tmp_path):
        export = Mp4Exporter(
            tmp_path / "in.webm", tmp_path / "out.mp4",
            TrimState(duration=10.0, start=2.0, end=6.0, stretches=[Stretch(3.0, 5.0, 2)]),
            muted=True,
        )
        export._recorder.recorder = _Recorder()
        export._recorder.video_input = _Input()
        export._source.player = type(
            "P", (),
            {name: lambda *_: None for name in ("stop", "pause", "play", "setPlaybackRate")},
        )()
        for number in range(60, 180):
            frame = QVideoFrame(
                QVideoFrameFormat(QSize(4, 4), QVideoFrameFormat.PixelFormat.Format_BGRX8888)
            )
            frame.setStartTime(round(number / 30 * 1_000_000))
            export._source.on_frame(frame)
        QApplication.processEvents()

        sent = export._recorder.video_input.sent
        # One second at its own speed, two at twice, one more: three seconds.
        assert len(sent) == 30 + 30 + 30
        gaps = {round((later - earlier) / 1000) for earlier, later in zip(sent, sent[1:])}
        assert gaps == {33}

    def test_a_gif_is_as_long_as_what_is_kept_says(self, tmp_path):
        export = GifExporter(
            tmp_path / "in.webm", tmp_path / "out.gif",
            TrimState(duration=10.0, start=2.0, end=4.0, stretches=[Stretch(2.0, 4.0, 2)]),
        )
        export._source.player = type(
            "P", (),
            {name: lambda *_: None for name in ("stop", "pause", "play", "setPlaybackRate")},
        )()
        said = []
        export.finished.connect(said.append)
        # And on past the out-point, which is what ends it.
        for number in range(66):
            frame = QVideoFrame(
                QVideoFrameFormat(QSize(8, 6), QVideoFrameFormat.PixelFormat.Format_BGRX8888)
            )
            # Each its own picture: the same one twice is one frame of a GIF.
            assert frame.map(QVideoFrame.MapMode.WriteOnly)
            bits = frame.bits(0)
            bits = bits[:frame.mappedBytes(0)]
            bits[0:frame.mappedBytes(0)] = bytes((number * 4 % 256,)) * frame.mappedBytes(0)
            frame.unmap()
            frame.setStartTime(round((2.0 + number / 30) * 1000) * 1000)
            export._source.on_frame(frame)
        deadline = time.monotonic() + 10
        while not said and time.monotonic() < deadline:
            QApplication.processEvents()

        # Two seconds of source at 2x is one of GIF, at fifteen a second.
        assert QImageReader(said[0]).imageCount() == 15


class TestTheSoundWithoutFfmpeg:
    @staticmethod
    def _loud(frames, channels=2):
        return array("h", [1000] * frames * channels).tobytes()

    def test_a_faster_piece_keeps_one_grain_in_so_many(self):
        chunk = self._loud(GRAIN * 8)

        kept = kept_sound(chunk, 0, [(0, GRAIN * 8, 4)], 2)

        assert len(kept) == len(chunk) // 4

    def test_each_grain_is_faded_in_and_out(self):
        kept = array("h", kept_sound(self._loud(GRAIN * 2), 0, [(0, GRAIN * 2, 2)], 2))

        assert kept[0] == 0
        assert kept[2 * FADE] == 1000
        assert kept[-1] < 50

    def test_what_is_at_its_own_speed_is_untouched(self):
        chunk = self._loud(GRAIN)

        assert kept_sound(chunk, 0, [(0, GRAIN, 1)], 2) == chunk

    def test_the_grains_are_the_same_whatever_the_buffers(self):
        chunk = array("h", range(GRAIN * 8 * 2)).tobytes()
        pieces = [(0, GRAIN * 8, 2)]

        whole = kept_sound(chunk, 0, pieces, 2)
        half = len(chunk) // 2 + 4 * 37
        split = kept_sound(chunk[:half], 0, pieces, 2) + kept_sound(
            chunk[half:], half // 4, pieces, 2
        )

        assert split == whole

    def test_the_feed_sends_a_stretch_shortened(self):
        feed = SoundFeed(
            Path("/none.mp4"), 0.0, 1.0, stretches=[Stretch(0.0, 0.5, 2)]
        )

        assert feed._pieces == [(0, 24000, 2), (24000, 48000, 1)]


class TestTheMomentsStillLineUp:
    """A close-up's moves are in output time, a mark's span in source time:
    after a stretch at 4x, both must still meet the same frame."""

    STATE = staticmethod(lambda: _state(Stretch(2.0, 6.0, 4)))

    def test_a_close_up_moves_when_its_frame_is_written(self):
        state = self.STATE()
        close_up = close_up_at(QPointF(50, 30), QRect(0, 0, 100, 60), (8.0, 12.0))

        views = ViewPath.of([close_up], QRect(0, 0, 100, 60), state.within)

        # Source 8 comes 2 + 4/4 + 2 = 5 seconds into the export.
        assert views.moves[0].start == pytest.approx(5.0)
        assert views.at(4.9) == views.first
        assert views.at(7.0) != views.first

    def test_in_ffmpeg_the_ink_is_timed_before_the_picture_is(self, tmp_path):
        state = self.STATE()
        close_up = close_up_at(QPointF(50, 30), QRect(0, 0, 100, 60), (8.0, 12.0))
        exporter = FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / "out.mp4", state, "mp4",
            muted=True, binary="/usr/bin/ffmpeg", fps=30.0,
            marks=[_mark(Rectangle, span=(8.0, 12.0))], size=QSize(100, 60),
            views=ViewPath.of([close_up], QRect(0, 0, 100, 60), state.within),
        )
        exporter._write_ink()
        args = exporter.arguments()
        graph = args[args.index("-filter_complex") + 1]

        # The mark is laid on in the source's own time, before the frames
        # are moved; the close-up follows the frames' new time.
        assert "enable='gte(t,8.0000)*lt(t,12.0000)'" in graph
        assert graph.index("overlay") < graph.index("setpts=") < graph.index("perspective")
        assert "-5.000)" in graph

    def test_without_ffmpeg_a_frame_has_the_mark_of_its_source_moment(self, tmp_path):
        export = Mp4Exporter(
            tmp_path / "in.webm", tmp_path / "out.mp4", self.STATE(), muted=True,
            marks=[_mark(Rectangle, (0, 0), (40, 30), span=(8.0, 12.0))],
        )
        frame = _picture("#202020", 100, 60)
        red = QColor("#ff0000")

        assert export._inked(frame, 8.5).pixelColor(1, 15) == red
        assert export._inked(frame, 7.5).pixelColor(1, 15) != red
        assert export._kept.offset(8.5) == pytest.approx(5.5)


class TestInTheWindow:
    @pytest.fixture
    def window(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        window.playback.player.errorOccurred.disconnect()
        window.resize(1000, 700)
        window.show()
        window.state.duration = window.state.end = 20.0
        QApplication.processEvents()
        return window

    @staticmethod
    def _at(window, seconds):
        window.canvas.set_frame(_picture(), seconds)

    def _faster(self, window, start, end):
        self._at(window, start)
        QTest.keyClick(window, Qt.Key.Key_F)
        self._at(window, end)
        QTest.keyClick(window, Qt.Key.Key_F)

    def test_f_twice_plays_that_stretch_twice_as_fast(self, window):
        self._faster(window, 2.0, 6.0 - 1 / 30)

        assert window.state.stretches == [Stretch(2.0, pytest.approx(6.0), 2)]
        assert "2× faster" in window.status.label.text()
        assert window.panel.shorten_button._text == "Shorten…"

    def test_shorten_starts_one_and_then_finishes_it(self, window):
        self._at(window, 2.0)
        window.shortening.shorten()
        window.menus.menu.chosen.emit("faster")
        window.menus.close()
        assert window.panel.shorten_button._text == "Faster to here"

        self._at(window, 4.0 - 1 / 30)
        window.shortening.shorten()

        assert window.state.stretches == [Stretch(2.0, pytest.approx(4.0), 2)]
        assert window.menus.menu is None

    def test_the_length_shown_is_what_is_written(self, window):
        self._faster(window, 2.0, 6.0 - 1 / 30)

        assert "00:18</span> of 00:20" in window.panel.readout.text()

    def test_ctrl_z_takes_it_back_and_ctrl_y_puts_it_back(self, window):
        self._faster(window, 2.0, 6.0 - 1 / 30)

        QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert window.state.stretches == []
        assert "00:20</span> of 00:20" in window.panel.readout.text()

        QTest.keyClick(window, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
        assert len(window.state.stretches) == 1

    def test_undo_goes_back_through_marks_and_trim_in_order(self, window):
        window._store.add(_mark(Rectangle))
        self._faster(window, 2.0, 6.0 - 1 / 30)

        window._store.undo()
        assert window.state.stretches == [] and len(window._store) == 1
        window._store.undo()
        assert len(window._store) == 0

    def test_its_label_opens_a_menu_that_changes_it(self, window):
        self._faster(window, 2.0, 6.0 - 1 / 30)
        rail = window.rail
        label = rail.stretches.label_rect(window.state.stretches[0])

        QTest.mouseClick(rail, Qt.MouseButton.LeftButton, pos=label.center().toPoint())
        assert window.menus.menu is not None
        window.menus.menu.chosen.emit("8")

        assert window.state.stretches[0].times == 8
        window.shortening.choose_speed(0)
        window.menus.menu.chosen.emit("1")
        assert window.state.stretches == []

    def test_reset_takes_stretches_too_and_is_undone(self, window):
        self._faster(window, 2.0, 6.0 - 1 / 30)

        window.trimming.reset()
        assert window.state.stretches == []
        window._store.undo()
        assert len(window.state.stretches) == 1

    def test_escape_drops_one_only_started(self, window):
        self._at(window, 2.0)
        QTest.keyClick(window, Qt.Key.Key_F)
        assert window.rail.stretches.pending == pytest.approx(2.0)

        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert window.rail.stretches.pending is None
        assert window.state.stretches == []

    def test_the_export_is_given_the_stretches(self, window):
        window.state.stretches = [Stretch(2.0, 6.0, 4)]

        window.exporting.run()

        assert _FakeExporter.made[0].destination.name == "clip (trimmed).mp4"

    def test_a_still_is_one_frame_whatever_the_speed(self, window, tmp_path):
        window.state.stretches = [Stretch(2.0, 6.0, 4)]
        self._at(window, 3.0)
        window.exporting.format = "frame"

        window.exporting.run()

        assert _FakeExporter.made == []
        assert (tmp_path / "clip.png").exists()


class TestTheRail:
    def test_a_stretch_is_a_band_with_its_speed_on_it(self, rail):
        plain = rail.grab().toImage()
        rail.state.stretches = [Stretch(8.0, 12.0, 4)]

        shown = rail.grab().toImage()

        ratio = shown.devicePixelRatio()
        label = rail.stretches.label_rect(rail.state.stretches[0])
        corner = label.topLeft() + QPointF(2, label.height() / 2)
        assert shown.pixelColor(
            round(corner.x() * ratio), round(corner.y() * ratio)
        ) == QColor(_C.SPEED)
        assert shown != plain

    def test_its_label_is_what_a_click_takes(self, rail):
        rail.state.stretches = [Stretch(8.0, 12.0, 4)]
        clicked = []
        rail.stretch_clicked.connect(clicked.append)

        label = rail.stretches.label_rect(rail.state.stretches[0])
        QTest.mouseClick(rail, Qt.MouseButton.LeftButton, pos=label.center().toPoint())

        assert clicked == [0]


class TestPlayingIt:
    def test_the_player_goes_faster_inside_a_stretch(self):
        from snipux.marks import MarkStore
        from snipux.player.canvas import VideoCanvas
        from snipux.player.playback import Playback

        trim = _state(Stretch(2.0, 6.0, 4))
        playback = Playback(trim, VideoCanvas(MarkStore()))
        playback.set_speed("1.5")

        playback.on_position(3000)
        assert playback.player.playbackRate() == pytest.approx(6.0)

        playback.on_position(7000)
        assert playback.player.playbackRate() == pytest.approx(1.5)
