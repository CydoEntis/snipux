"""What is left out of an export: cuts out of the middle, in the picture and
in the sound, and the part of the picture that is cropped away."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from player_support import (
    _a_current_ffmpeg,  # noqa: F401 - a fixture
    _drag_to,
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
from snipux.player.rail import metrics
from snipux.player import TrimState
from snipux.player.export import FfmpegExporter, Mp4Exporter
from snipux.player.export.mp4.sound import SoundFeed
from snipux.shapes import Blackout, Rectangle


class _Sound:
    """A decoder with `chunks` to read: (frames of sound, when, in us)."""

    def __init__(self, chunks):
        self.chunks = list(chunks)

    def bufferAvailable(self):  # noqa: N802 - Qt spelling
        return bool(self.chunks)

    def read(self):
        frames, starts_us = self.chunks.pop(0)
        return _Buffer(frames, starts_us)

    def stop(self):
        pass


class _Buffer:
    def __init__(self, frames, starts_us):
        self._data, self._starts = frames, starts_us

    def isValid(self):  # noqa: N802 - Qt spelling
        return True

    def constData(self):  # noqa: N802 - Qt spelling
        return memoryview(self._data)

    def byteCount(self):  # noqa: N802 - Qt spelling
        return len(self._data)

    def startTime(self):  # noqa: N802 - Qt spelling
        return self._starts


class _SoundInput(QObject):
    readyToSendAudioBuffer = Signal()

    def __init__(self):
        super().__init__()
        self.open = True
        self.sent = []

    def sendAudioBuffer(self, buffer):  # noqa: N802 - Qt spelling
        if self.open:
            self.sent.append((buffer.startTime(), buffer.data()[:buffer.byteCount()].tobytes()))
        return self.open

    @property
    def sound(self):
        return b"".join(data for _at, data in self.sent)


class TestTheSoundOfAnExportWithoutFfmpeg:
    """`_SoundFeed` with the decoder and the recorder's input faked. The
    sound is numbered frames, so what came out can be read back."""

    RATE = 48000

    @staticmethod
    def _numbered(first, count):
        return b"".join((n % 65536).to_bytes(4, "little") for n in range(first, first + count))

    def _feed(self, chunks, start, end):
        feed = SoundFeed(Path("/none.mp4"), start, end)
        feed._decoder.stop()
        feed._decoder = _Sound(chunks)
        return feed

    def test_only_the_range_is_sent_and_it_starts_at_zero(self):
        chunks = [
            (self._numbered(n * 4800, 4800), n * 100_000) for n in range(20)
        ]
        feed, into = self._feed(chunks, 0.55, 1.25), _SoundInput()

        feed.feed(into)

        assert feed.done
        assert into.sent[0][0] == 0
        assert into.sound == self._numbered(26400, 33600)

    def test_a_gap_is_silence_so_what_follows_stays_in_time(self):
        chunks = [
            (self._numbered(0, 4800), 0),
            (self._numbered(9600, 4800), 200_000),
        ]
        feed, into = self._feed(chunks, 0.0, 0.3), _SoundInput()

        feed.feed(into)

        assert into.sound == (
            self._numbered(0, 4800) + b"\0" * 4800 * 4 + self._numbered(9600, 4800)
        )

    def test_a_timestamp_rounded_down_adds_no_click(self):
        chunks = [(self._numbered(0, 1024), 0), (self._numbered(1024, 1024), 21_354)]
        feed, into = self._feed(chunks, 0.0, 1.0), _SoundInput()

        feed.feed(into)

        assert into.sound == self._numbered(0, 2048)

    def test_nothing_is_lost_to_a_recorder_that_is_not_ready(self):
        chunks = [(self._numbered(n * 4800, 4800), n * 100_000) for n in range(4)]
        feed, into = self._feed(chunks, 0.0, 0.4), _SoundInput()
        into.open = False
        feed.feed(into)
        assert into.sent == [] and not feed.done

        into.open = True
        into.readyToSendAudioBuffer.emit()

        assert feed.done and into.sound == self._numbered(0, 19200)

    def test_sound_that_ends_early_ends_the_feed(self):
        feed, into = self._feed([(self._numbered(0, 480), 0)], 0.0, 5.0), _SoundInput()
        feed.feed(into)
        assert not feed.done

        feed._on_decoded_all()

        assert feed.done

    def test_a_recording_with_no_sound_says_so(self):
        feed, said = self._feed([], 0.0, 1.0), []
        feed.settled.connect(said.append)

        feed._on_decoded_all()

        assert said == [False] and feed.done

    def test_the_file_is_not_closed_before_the_sound_is_in(self, tmp_path):
        exporter = Mp4Exporter(
            tmp_path / "in.webm", tmp_path / "out.mp4",
            TrimState(duration=10.0, start=0.0, end=1.0), muted=False,
        )
        exporter._recorder.recorder = _Recorder()
        exporter._recorder.video_input = _Input()
        exporter._source.player = type("P", (), {"stop": lambda self: None})()
        exporter._recorder._format = object()
        exporter._sound = self._feed([], 0.0, 1.0)

        exporter._source.ended = True
        exporter._pump()
        assert not exporter._recorder.recorder.stopped

        exporter._sound.done = True
        exporter._recorder.drain()
        assert exporter._recorder.recorder.stopped
        exporter._recorder._finish_timer.stop()
        exporter._sound_timer.stop()


class TestCuttingOutTheMiddle:
    @staticmethod
    def _state(*cuts, start=0.0, end=10.0):
        return TrimState(
            duration=10.0, start=start, end=end, cuts=list(cuts), fps=30.0
        )

    @pytest.fixture
    def window(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        window.playback.player.errorOccurred.disconnect()
        window.resize(1000, 700)
        window.show()
        window.state.duration = window.state.end = 10.0
        window.canvas.set_frame(_picture(), 4.0)
        QApplication.processEvents()
        return window

    def test_what_is_kept_is_what_is_between(self):
        state = self._state((2.0, 4.0), (6.0, 7.0))

        assert state.segments == [(0.0, 2.0), (4.0, 6.0), (7.0, 10.0)]
        assert state.gaps == [(2.0, 4.0), (6.0, 7.0)]
        assert state.kept == 7.0 and state.cut == 3.0 and state.trimmed

    def test_one_that_reaches_the_range_is_a_trim(self):
        state = self._state((0.0, 2.0), (9.0, 10.0))

        assert state.gaps == [] and state.span == (2.0, 9.0) and state.trimmed

    def test_one_outside_the_range_is_nothing(self):
        state = self._state((1.0, 2.0), start=3.0)

        assert state.segments == [(3.0, 10.0)]

    def test_one_frame_is_enough_to_be_a_cut(self):
        assert self._state((5.0, 5.0 + 1 / 60)).trimmed

    def test_two_that_meet_are_one(self):
        state = self._state((2.0, 4.0))

        assert state.cut_out(3.0, 5.0)
        assert state.cut_out(1.0, 2.0)

        assert state.cuts == [(1.0, 5.0)]

    def test_there_is_always_something_left(self):
        state = self._state((2.0, 4.0))

        assert not state.cut_out(0.0, 9.9)
        assert state.cuts == [(2.0, 4.0)]

    def test_how_far_into_it_a_time_is(self):
        state = self._state((2.0, 4.0))

        assert [state.within(at) for at in (1.0, 3.0, 5.0)] == [1.0, 2.0, 3.0]

    def test_a_frames_rounded_time_is_still_on_its_own_side(self):
        state = self._state((2.0, 4.0))

        assert state.in_gap(1.999) and not state.in_gap(3.999)

    def test_x_twice_cuts_from_one_frame_to_another(self, window):
        QTest.keyClick(window, Qt.Key.Key_X)
        window.canvas.set_frame(_picture(), 6.0)
        QTest.keyClick(window, Qt.Key.Key_X)

        # Both of them, so to where the second one ends.
        (cut,) = window.state.cuts
        assert cut == pytest.approx((4.0, 6.0 + 1 / 30))
        assert not window.edit.saved
        assert window.edit.now()[2] == (cut,)

    def test_either_way_round(self, window):
        window.trimming.mark_cut()
        window.canvas.set_frame(_picture(), 2.0)
        window.trimming.mark_cut()

        assert window.state.cuts[0] == pytest.approx((2.0, 4.0 + 1 / 30))

    def test_escape_forgets_one_that_was_started(self, window):
        window.trimming.mark_cut()
        QTest.keyClick(window, Qt.Key.Key_Escape)
        assert window.isVisible() and not window.trimming.is_cutting()

        window.trimming.mark_cut()
        assert window.state.cuts == [] and window.trimming.is_cutting()

    def test_one_that_leaves_nothing_is_refused_and_said(self, window):
        window.canvas.set_frame(_picture(), 0.0)
        window.trimming.mark_cut()
        window.canvas.set_frame(_picture(), 9.9)
        window.trimming.mark_cut()

        assert window.state.cuts == []
        assert "nothing" in window.status.label.text()

    def test_reset_puts_it_all_back(self, window):
        window.state.cut_out(2.0, 4.0)
        window.trimming.mark_cut()

        window.trimming.reset()

        assert window.state.cuts == [] and not window.trimming.is_cutting()

    def test_another_file_has_none(self, window, tmp_path):
        window.state.cut_out(2.0, 4.0)
        window.trimming.mark_cut()

        window._load(_recording(tmp_path, "other.mp4"))

        assert window.state.cuts == [] and not window.trimming.is_cutting()

    def test_playing_goes_past_it(self, window, monkeypatch):
        window.state.cut_out(2.0, 4.0)
        sought = []
        monkeypatch.setattr(window.playback, "is_playing", lambda: True)
        monkeypatch.setattr(window.playback.player, "setPosition", sought.append)

        window.playback.on_position(1500)
        window.playback.on_position(2010)
        window.playback.on_position(2040)

        # Once, to the middle of the first frame after it.
        assert sought == [pytest.approx(4016, abs=1)]
        assert window.state.position == 1.5

    def test_looking_at_it_paused_does_not(self, window):
        window.state.cut_out(2.0, 4.0)

        window.playback.on_position(3000)

        assert window.state.position == 3.0

    def test_a_step_is_over_it(self, window, monkeypatch):
        window.state.cut_out(2.0, 4.0)
        monkeypatch.setattr(window.playback.player, "setPosition", lambda _ms: None)
        window.state.position = 2.0 - 1 / 30

        window.playback.step(1)
        assert window.state.position == 4.0
        window.playback.step(-1)
        assert window.state.position == pytest.approx(2.0 - 1 / 30)

    @staticmethod
    def _on_the_timeline(window, seconds):
        rail = window.rail
        return QPoint(round(rail.geo.x_for(seconds)), metrics.EFFECTS[0] + 10)

    def _drag_on_the_timeline(self, window, start, end):
        rail = window.rail
        press = self._on_the_timeline(window, start)
        QTest.mousePress(rail, Qt.MouseButton.LeftButton, pos=press)
        rail.drag_to(QPointF(rail.mapToGlobal(self._on_the_timeline(window, end))))
        QTest.mouseRelease(rail, Qt.MouseButton.LeftButton, pos=press)

    def test_an_edge_is_dragged_to_a_frame(self, window):
        window.state.cuts = [(2.0, 4.0)]
        window.effects_ui.sync()

        self._drag_on_the_timeline(window, 4.0, 6.0)

        ((start, end),) = window.state.cuts
        assert start == 2.0 and end == pytest.approx(6.0, abs=0.05)
        assert (end * 30) == pytest.approx(round(end * 30))

    def test_an_edge_stops_at_the_next_cut(self, window):
        window.state.cuts = [(2.0, 4.0), (6.0, 7.0)]
        window.effects_ui.sync()

        self._drag_on_the_timeline(window, 4.0, 9.0)

        assert window.state.cuts[0][1] < 6.0

    def test_delete_puts_a_selected_one_back_and_undo_cuts_it_again(self, window):
        window.state.cut_out(2.0, 4.0)
        window.effects_ui.sync()
        QTest.mouseClick(
            window.rail, Qt.MouseButton.LeftButton,
            pos=self._on_the_timeline(window, 3.0),
        )
        assert window.effects.selected.kind == "cut"

        QTest.keyClick(window, Qt.Key.Key_Delete)
        assert window.state.cuts == []

        QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert window.state.cuts == [(2.0, 4.0)]

    def test_the_rail_shows_it(self, rail):
        plain = rail.grab().toImage()
        rail.state.cuts = [(8.0, 12.0)]
        rail.set_pending_cut(14.0)

        assert rail.grab().toImage() != plain

    def _exporter(self, tmp_path, state, **more):
        return FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / "out.mp4", state, "mp4",
            **{"muted": False, "binary": "/usr/bin/ffmpeg", "fps": 30.0, **more},
        )

    def test_ffmpeg_leaves_it_out_of_the_picture_and_the_sound(self, tmp_path):
        args = self._exporter(tmp_path, self._state((2.0, 4.0))).arguments()

        graph = args[args.index("-filter_complex") + 1]
        assert "select='not(gte(t,1.9867)*lt(t,3.9867))'" in graph
        assert "setpts='PTS-(gte(T,3.9867)*2.0000)/TB'" in graph
        assert "atrim=0.0000:1.9867" in graph and "atrim=3.9867:10.0000" in graph
        assert "concat=n=2:v=0:a=1[sound]" in graph
        assert args[args.index("-t") + 1] == "8.000"
        assert [args[i + 1] for i, a in enumerate(args) if a == "-map"] == ["[out]", "[sound]"]

    @pytest.mark.parametrize("more", [{"muted": True}, {"has_sound": False}])
    def test_with_no_sound_to_write_none_is_named(self, tmp_path, more):
        args = self._exporter(tmp_path, self._state((2.0, 4.0)), **more).arguments()

        assert "atrim" not in args[args.index("-filter_complex") + 1]
        assert args.count("-map") == 1

    def test_ink_goes_on_before_it_is_cut(self, tmp_path):
        exporter = self._exporter(
            tmp_path, self._state((2.0, 4.0)), marks=[_mark(Rectangle)], size=QSize(100, 60)
        )
        exporter._write_ink()
        graph = exporter.arguments()
        graph = graph[graph.index("-filter_complex") + 1]

        assert graph.index("overlay") < graph.index("select=") < graph.index("scale=trunc")

    def test_without_ffmpeg_the_frames_are_left_out_and_moved_up(self, tmp_path):
        exporter = Mp4Exporter(
            tmp_path / "in.webm", tmp_path / "out.mp4",
            self._state((2.0, 4.0), start=1.0), muted=True,
        )

        assert exporter._kept.offset(1.5) == pytest.approx(0.5)
        assert exporter._kept.offset(5.0) == pytest.approx(2.0)
        assert exporter._kept.length == pytest.approx(7.0)

    def test_without_ffmpeg_the_sound_is_too(self):
        numbered = TestTheSoundOfAnExportWithoutFfmpeg._numbered
        feed = SoundFeed(
            Path("/none.mp4"), 0.0, 1.0, gaps=[(0.25, 0.45), (0.5, 0.6)]
        )
        feed._decoder.stop()
        feed._decoder = _Sound(
            [(numbered(n * 4800, 4800), n * 100_000) for n in range(10)]
        )
        into = _SoundInput()

        feed.feed(into)

        assert feed.done
        assert into.sound == (
            numbered(0, 12000) + numbered(21600, 2400) + numbered(28800, 19200)
        )

    def test_everything_cut_out_is_not_exported(self, window):
        window.state.cuts = [(0.0, 10.0)]

        window.exporting.run()

        assert _FakeExporter.made == []
        # The label itself is cut to fit, sooner where the font is wider.
        assert "nothing to export" in window.status.label.toolTip()


class TestCropping:
    @pytest.fixture
    def window(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        window.playback.player.errorOccurred.disconnect()
        window.resize(1000, 700)
        window.show()
        window.state.duration = window.state.end = 10.0
        window.canvas.set_frame(_picture(width=400, height=240), 4.0)
        QApplication.processEvents()
        return window

    @staticmethod
    def _drag(window, start, end):
        """Between two points of the video's own pixels."""
        canvas = window.canvas
        start, end = (canvas.to_widget(QPointF(*p)) for p in (start, end))
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start.toPoint())
        canvas.mouseMoveEvent(_drag_to(end))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end.toPoint())

    def _crop(self, window, start=(100, 60), end=(300, 180)):
        window._bar._crop_button.click()
        self._drag(window, start, end)
        QTest.keyClick(window, Qt.Key.Key_Return)

    def test_a_drag_on_the_whole_picture_is_the_crop(self, window):
        self._crop(window)

        assert window.canvas.crop.kept == QRect(100, 60, 200, 120)
        assert not window.canvas.crop.is_active()
        assert not window.edit.saved
        assert "200 × 120" in window.title_detail.text()

    def test_it_is_even_whatever_was_dragged(self, window):
        self._crop(window, (101, 61), (299, 177))

        crop = window.canvas.crop.kept
        assert not any(each % 2 for each in crop.getRect())

    def test_an_odd_pictures_own_edge_is_reached(self, window):
        window.canvas.set_frame(_picture(width=401, height=241))
        window._bar._crop_button.click()

        assert window.canvas.crop.pending == QRect(0, 0, 401, 241)

    def test_a_handle_and_then_all_of_it(self, window):
        self._crop(window)
        window._bar._crop_button.click()

        self._drag(window, (300, 180), (340, 200))
        assert window.canvas.crop.pending == QRect(100, 60, 240, 140)
        self._drag(window, (200, 120), (220, 100))
        assert window.canvas.crop.pending == QRect(120, 40, 240, 140)
        # As far as the edge and no further, at the size it is.
        self._drag(window, (200, 120), (395, 235))
        assert window.canvas.crop.pending == QRect(160, 100, 240, 140)

    def test_it_is_never_too_small_to_be_found_again(self, window):
        window._bar._crop_button.click()
        self._drag(window, (100, 60), (102, 61))

        assert window.canvas.crop.pending == QRect(0, 0, 400, 240)

    def test_escape_leaves_it_as_it_was(self, window):
        self._crop(window)
        window._bar._crop_button.click()
        self._drag(window, (300, 180), (340, 200))

        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert window.canvas.crop.kept == QRect(100, 60, 200, 120)
        assert window.isVisible() and not window.canvas.crop.is_active()

    def test_the_whole_picture_is_no_crop(self, window):
        self._crop(window)
        window._bar._crop_button.click()
        window.crop_bar.whole_button.clicked.emit()
        window.crop_bar.done_button.clicked.emit()

        assert window.canvas.crop.kept is None

    def test_its_bar_is_in_the_tools_place(self, window):
        window.toggle_drawing()
        window._bar._crop_button.click()
        assert window.crop_bar.isVisible() and not window._bar.isVisible()
        assert window.crop_bar.size_label.text() == "400 × 240"
        self._drag(window, (100, 60), (300, 180))
        assert window.crop_bar.size_label.text() == "200 × 120"
        assert window.crop_bar.size_label.toolTip() == "200 × 120 of 400 × 240"

        QTest.keyClick(window, Qt.Key.Key_Escape)
        assert not window.crop_bar.isVisible() and window._bar.isVisible()

    def test_the_picture_is_all_on_the_canvas_meanwhile(self, window):
        window.canvas.set_frame(_picture(width=1600, height=1200))
        window._bar._crop_button.click()

        picture = window.canvas.picture_rect().toAlignedRect()
        assert window.canvas.rect().contains(picture)

    def test_only_it_is_shown_and_marks_stay_where_they_were(self, window):
        mark = _mark(Blackout, (100, 60), (140, 100))
        window._store.add(mark)
        self._crop(window)

        shown = window.canvas.picture_rect()
        # Its top left corner is the mark's.
        assert (window.canvas.to_image(shown.topLeft()) - mark.start).manhattanLength() < 1
        shot = window.canvas.grab().toImage()
        at = (shown.topLeft() + QPointF(4, 4)) * shot.devicePixelRatio()
        assert shot.pixelColor(at.toPoint()).red() < 40

    def test_nothing_is_painted_past_its_edge(self, window):
        window._store.add(_mark(Blackout, (0, 0), (400, 240)))
        window._store.add(replace(_mark(Rectangle, (0, 0), (400, 240)), colour=QColor("#ff0000")))
        self._crop(window)
        shown = window.canvas.picture_rect()
        outside = shown.topLeft() - QPointF(30, 20)

        shot = window.canvas.grab().toImage()
        seen = shot.pixelColor((outside * shot.devicePixelRatio()).toPoint())

        window.canvas.clear()
        bare = window.canvas.grab().toImage()
        under = bare.pixelColor((outside * bare.devicePixelRatio()).toPoint())
        assert abs(seen.red() - under.red()) < 12

    def test_a_drawing_tool_draws_in_the_whole_pictures_pixels(self, window):
        self._crop(window)
        window._bar.select_tool("rect")

        self._drag(window, (150, 80), (250, 150))

        (mark,) = window._store.marks
        assert (mark.start - QPointF(150, 80)).manhattanLength() < 3

    def test_nothing_is_drawn_while_one_is_set(self, window):
        window._bar.select_tool("rect")
        window._bar._crop_button.click()
        self._drag(window, (100, 60), (300, 180))
        assert not window.canvas.is_annotating() and not window._store

        window.crop_bar.done_button.clicked.emit()
        assert window.canvas.is_annotating() and window._bar.active_tool == "rect"

    def test_a_still_is_cropped(self, window):
        self._crop(window)

        assert window.canvas.marked_frame().size() == QSize(200, 120)

    def test_one_still_being_dragged_is_exported(self, window):
        window._bar._crop_button.click()
        self._drag(window, (100, 60), (300, 180))

        window.exporting.run()

        (exporter,) = _FakeExporter.made
        assert exporter.crop == QRect(100, 60, 200, 120)
        assert exporter.size == QSize(400, 240)
        assert exporter.destination.name == "clip (edited).mp4"
        assert not window.has_unsaved_work

    def test_another_file_has_none(self, window, tmp_path):
        self._crop(window)
        window._bar._crop_button.click()

        window._load(_recording(tmp_path, "other.mp4"))

        assert window.canvas.crop.kept is None and not window.canvas.crop.is_active()

    def test_the_handles_paint(self, window):
        window._bar._crop_button.click()
        self._drag(window, (100, 60), (300, 180))
        canvas = window.canvas

        shot = canvas.grab().toImage()

        corner = canvas.to_widget(QPointF(100, 60)) * shot.devicePixelRatio()
        assert shot.pixelColor(corner.toPoint()) == QColor("#f4f4f5")

    @pytest.mark.parametrize("format_id", ["mp4", "webm", "gif"])
    @pytest.mark.parametrize("marks", [[], [1]])
    def test_ffmpeg_crops_after_the_ink_and_before_the_size(self, tmp_path, format_id, marks):
        exporter = FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / f"out.{format_id}",
            TrimState(duration=10.0, start=0.0, end=10.0), format_id,
            muted=False, binary="/usr/bin/ffmpeg",
            marks=[_mark(Rectangle) for _ in marks], size=QSize(100, 60),
            crop=QRect(10, 20, 40, 30),
        )
        exporter._write_ink()
        args = exporter.arguments()

        filters = args[args.index("-filter_complex" if marks else "-vf") + 1]
        crop = filters.index("crop=40:30:10:20:exact=1")
        assert not marks or filters.index("overlay") < crop
        assert format_id == "webm" or crop < filters.index("scale=")

    def test_without_ffmpeg_each_frame_is(self, tmp_path):
        exporter = Mp4Exporter(
            tmp_path / "in.webm", tmp_path / "out.mp4",
            TrimState(duration=10.0, start=0.0, end=10.0), muted=True,
            marks=[_mark(Blackout)], crop=QRect(10, 10, 20, 20),
        )

        picture = exporter._inked(_picture("#ffffff"), 0.0)

        assert picture.size() == QSize(20, 20)
        assert picture.pixelColor(1, 1) == QColor(tokens.BLACKOUT_FILL)
