"""Tests for `snipux/player.py` -- the recording player / trim editor from
`docs/design/player`.

The load-bearing claim here is that every readout in the window is a
different phrasing of one `TrimState`, and that what the transport, the
canvas badge, the trim row and the export estimate say can never disagree.
The second is that the rail maps a pixel to a time against *itself*, which
is the difference between a handle that drags and one that teleports.

Painting is exercised through `QWidget.grab()`, which runs a full
`paintEvent` into an offscreen pixmap -- the same technique the rest of the
suite uses, and the reason these pass with no display.
"""

from __future__ import annotations

import math
import re
import time
from dataclasses import replace
from pathlib import Path

import pytest
from PyQt6.QtCore import (
    QEvent,
    QMimeData,
    QObject,
    QPoint,
    QPointF,
    QProcess,
    QRect,
    QSize,
    Qt,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QFontMetrics, QImage, QImageReader, QMouseEvent, QPainter
from PyQt6.QtMultimedia import QMediaRecorder, QVideoFrame, QVideoFrameFormat
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox

from snipux import output
from snipux.design import tokens
from snipux.marks import MarkStore
from snipux.player import PlayerWindow, TrimState
from snipux.player import exporting as exporting_module
from snipux.player import menus
from snipux.player.canvas import VideoCanvas
from snipux.player.canvas.crop import Crop
from snipux.player.cropping import CropMode
from snipux.player.edit import Edit
from snipux.player.export import (
    FfmpegExporter,
    GifExporter,
    Mp4Exporter,
    estimate_size_mb,
    export_availability,
    export_frame,
    formats,
    systemffmpeg,
)
from snipux.player.export.direct import export_copy
from snipux.player.export.ffmpeg.ink import ink_graph, ink_layers
from snipux.player.export.formats import EXPORT_UNAVAILABLE
from snipux.player.export.mp4 import recorder as mp4_recorder
from snipux.player.export.mp4.sound import SoundFeed
from snipux.player.exporting import Exporting
from snipux.player.filmstrip import thumbnail
from snipux.player.footer import PlayerFooter
from snipux.player.playback import Playback
from snipux.player.rail import TimelineRail
from snipux.player.timeline import TimelinePanel
from snipux.player.timeline.readout import TrimReadout
from snipux.player.times import format_clock, format_timecode
from snipux.player.transport import TransportBar
from snipux.player.trimming import Trimming
from snipux.player.waveform import loudest
from snipux.shapes import Blackout, Blur, Pixelate, Rectangle, Spotlight, render
from snipux.winchrome import WinWindow


@pytest.fixture(scope="module", autouse=True)
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture(autouse=True)
def _a_current_ffmpeg(monkeypatch):
    """Which ffmpeg is asked its version is a path in these tests, and this
    machine may well have a real one there."""
    systemffmpeg.constant_rate_flag.cache_clear()
    monkeypatch.setattr(
        systemffmpeg, "ffmpeg_says_it_is", lambda binary: "ffmpeg version 7.1"
    )
    yield
    systemffmpeg.constant_rate_flag.cache_clear()


@pytest.fixture
def rail():
    state = TrimState(duration=27.4, start=2.6, end=22.8, position=4.2)
    widget = TimelineRail(state)
    widget.resize(940, tokens.PlayerMetric.RAIL_H)
    widget.sync()
    return widget


class TestTimecodesReadInFrames:
    def test_the_handoffs_own_example(self):
        # The handoff prints "00:12.18" for a playhead at 12.6s and 30fps.
        # Frames rather than hundredths because a trim lands on a frame
        # boundary -- "00:12.60" would not be a position in the file.
        assert format_timecode(12.6) == "00:12.18"

    def test_the_frame_field_never_reaches_the_frame_rate(self):
        # 0.999s is 29.97 frames, which rounds to 30 -- a frame number that
        # does not exist in a 30fps second.
        assert format_timecode(0.999).endswith(".29")

    def test_durations_drop_the_frame_field(self):
        # A duration is read at a glance rather than aimed at.
        assert format_clock(27.4) == "00:27"
        assert format_clock(90) == "01:30"

    def test_negative_time_does_not_produce_a_negative_clock(self):
        assert format_timecode(-1) == "00:00.00"


class TestTrimStateIsTheSingleSourceOfEveryReadout:
    def test_kept_and_cut_add_up_to_the_duration(self):
        state = TrimState(duration=27.4, start=2.6, end=22.8)
        assert state.kept == pytest.approx(20.2)
        assert state.kept + state.cut == pytest.approx(state.duration)

    def test_a_full_length_range_does_not_count_as_trimmed(self):
        # The cut clause must not appear on a recording nobody cut, and a
        # handle dragged to the very end lands within a rounding error.
        state = TrimState(duration=27.4, start=0.0, end=27.39)
        assert state.trimmed is False

    def test_a_real_cut_counts_as_trimmed(self):
        state = TrimState(duration=27.4, start=2.6, end=22.8)
        assert state.trimmed is True


class TestTheRailMapsPixelsToTimeAgainstItself:
    def test_time_at_and_x_for_are_inverses(self, rail):
        for seconds in (0.0, 5.0, 13.7, 27.4):
            assert rail.geo.time_at(rail.geo.x_for(seconds)) == pytest.approx(seconds)

    def test_a_position_past_either_edge_clamps(self, rail):
        assert rail.geo.time_at(-40) == 0.0
        assert rail.geo.time_at(rail.width() + 40) == pytest.approx(27.4)

    def test_dragging_the_in_handle_uses_the_rails_width_not_the_handles(self, rail):
        # The bug the handoff warns about: the handle is 14px wide, so a
        # fraction taken against it resolves to 0 or 1 and the handle
        # teleports to whichever end it was nearest. Pressing the handle
        # and dragging to the rail's midpoint must land at mid-duration.
        handle = rail.handle_in
        rail.begin_drag("in", QPointF(handle.mapToGlobal(QPoint(7, 10))))
        middle = rail.mapToGlobal(QPoint(rail.width() // 2, 10))
        rail.drag_to(QPointF(middle))

        assert rail.state.start == pytest.approx(13.7, abs=0.1)

    def test_the_handles_cannot_cross(self, rail):
        rail.begin_drag("in", QPointF(rail.mapToGlobal(QPoint(0, 10))))
        far_right = rail.mapToGlobal(QPoint(rail.width() - 1, 10))
        rail.drag_to(QPointF(far_right))

        floor = tokens.PlayerMetric.MIN_RANGE_S
        assert rail.state.start == pytest.approx(rail.state.end - floor)

    def test_dragging_a_handle_moves_the_playhead_to_it(self, rail):
        # So you always see the frame you are cutting on.
        rail.begin_drag("out", QPointF(rail.mapToGlobal(QPoint(400, 10))))

        assert rail.state.position == pytest.approx(rail.state.end)


class TestTheRailPaints:
    @staticmethod
    def _flag_extent(rail):
        """Where the playhead's time flag actually paints, in x.

        Measured off the rendered pixels rather than recomputed from the
        state, so the test can catch the flag being drawn somewhere the
        geometry says it should not be.
        """
        pixmap = rail.grab()
        image = pixmap.toImage()
        flag = QColor(tokens.PlayerColor.PLAYHEAD)
        # `grab()` returns PHYSICAL pixels, so at fractional scaling the
        # image is wider than the widget's logical width and the two spaces
        # must not be compared. Everything here stays in the image's own
        # space, and the caller is handed its width to compare against.
        dpr = pixmap.devicePixelRatio() or 1.0
        # Logical row 12 is inside the flag and below its text, so the
        # glyphs do not punch holes in the run being measured.
        row = round(12 * dpr)
        columns = [
            x for x in range(image.width()) if image.pixelColor(x, row) == flag
        ]
        return min(columns), max(columns), image.width()

    def test_the_playhead_flag_stays_inside_the_rail_at_the_start(self, rail):
        # At t=0 a flag centred on the playhead would hang half off the
        # left edge and be clipped by the rounded corner.
        rail.state.position = 0.0
        left, right, width = self._flag_extent(rail)

        assert left >= 0
        assert right < width

    def test_the_playhead_flag_stays_inside_the_rail_at_the_end(self, rail):
        rail.state.position = rail.state.duration
        left, right, width = self._flag_extent(rail)

        assert right <= width - 1
        assert left > width // 2

    def test_no_waveform_band_without_an_audio_track(self, rail):
        # A flat line looks like silence; silence is not the same fact as
        # no audio at all, so the band is hidden and the filmstrip grows.
        assert rail.geo.has_audio is False
        assert rail.geo.film_height == rail.height() - tokens.PlayerMetric.RULER_H

    def test_peaks_bring_the_band_back_and_shrink_the_filmstrip(self, rail):
        rail.set_peaks([abs(math.sin(i * 0.7)) for i in range(120)])

        assert rail.geo.has_audio is True
        assert rail.geo.film_height == tokens.PlayerMetric.FILMSTRIP_H

    def test_muting_greys_the_whole_waveform(self, rail):
        # "This export has no audio" has to be visible without reading a
        # control, so the greying is what the mute button promises.
        rail.set_peaks([1.0] * 120)
        loud = rail.grab().toImage()
        rail.set_muted(True)
        muted = rail.grab().toImage()

        assert loud != muted

    def test_cells_outside_the_range_are_dimmed_not_hidden(self, rail):
        # Dimmed rather than gone: what was cut still has to be findable to
        # be dragged back in.
        assert tokens.PlayerColor.OUTSIDE_OPACITY > 0


class TestTheTransportSaysWhatWillBeExported:
    def test_the_bar_builds_every_control_the_handoff_lists(self):
        bar = TransportBar()
        for control in (
            bar.play_button,
            bar.back_button,
            bar.forward_button,
            bar.time_label,
            bar.mute_button,
            bar.loop_button,
            bar.speed_button,
        ):
            assert control is not None

    def test_play_is_the_only_pre_lit_control(self):
        # A bar of uniformly idle buttons gives the eye nowhere to land.
        bar = TransportBar()
        assert bar.play_button._tone == "on"
        assert bar.back_button._tone == "idle"
        assert bar.mute_button._tone == "idle"

    def test_loop_starts_engaged(self):
        # You are judging a short clip, and a clip that stops dead after
        # two seconds cannot be judged.
        assert TransportBar().loop_button._tone == "accent"


class TestTheCanvas:
    def test_zoom_clamps_to_the_designs_range(self):
        canvas = VideoCanvas(MarkStore())
        low, high, _step = tokens.PlayerMetric.ZOOM_STEPS
        canvas.set_zoom(10)
        assert canvas.zoom == low
        canvas.set_zoom(500)
        assert canvas.zoom == high

    def test_a_frame_sets_the_source_size(self):
        canvas = VideoCanvas(MarkStore())
        canvas.set_frame(QImage(1017, 562, QImage.Format.Format_RGB32))
        assert canvas.source_size == QSize(1017, 562)

    def test_the_video_rect_is_centred(self):
        canvas = VideoCanvas(MarkStore())
        canvas.resize(900, 600)
        canvas.set_source_size(QSize(400, 300))
        rect = canvas.video_rect()
        assert rect.center().x() == pytest.approx(450)
        assert rect.center().y() == pytest.approx(300)

    def test_nothing_is_drawn_without_a_size(self):
        canvas = VideoCanvas(MarkStore())
        canvas.resize(400, 300)
        assert canvas.video_rect().isEmpty()
        canvas.grab()  # must not raise


class TestExportAvailabilityExplainsItself:
    """`ffmpeg` is passed explicitly throughout, never probed, so both
    worlds are covered whichever machine runs the suite -- the developer
    box has ffmpeg and a build machine may not, and a test that quietly
    exercises only one of them proves nothing about the other."""

    def test_a_system_ffmpeg_makes_every_format_reachable(self):
        assert export_availability(trimmed=False, ffmpeg=True) == {}
        assert export_availability(trimmed=True, ffmpeg=True) == {}

    def test_without_ffmpeg_gif_is_still_there(self):
        assert "gif" not in export_availability(trimmed=False, ffmpeg=False)
        assert "gif" not in export_availability(trimmed=True, ffmpeg=False)
        assert EXPORT_UNAVAILABLE["webm"]

    def test_without_ffmpeg_webm_survives_untrimmed_only(self):
        # Untrimmed it is a byte-for-byte copy and needs no encoder at all;
        # trimmed it would need the VP9 encoder Qt does not carry.
        assert "webm" not in export_availability(trimmed=False, ffmpeg=False)
        assert "webm" in export_availability(trimmed=True, ffmpeg=False)

    def test_mp4_and_a_still_frame_are_available_either_way(self):
        for ffmpeg in (True, False):
            for trimmed in (False, True):
                assert "mp4" not in export_availability(trimmed, ffmpeg=ffmpeg)
                assert "frame" not in export_availability(trimmed, ffmpeg=ffmpeg)


class TestTheFfmpegCommandsSayWhatTheyMean:
    """Built as argument lists and asserted as argument lists -- never as a
    joined string, which is how a quoting bug hides."""

    # Named, and asserted against `str(...)` rather than a "/in.webm"
    # literal, because a Path renders with the running platform's separator:
    # the same object is "/in.webm" on Linux and "\in.webm" on Windows. What
    # this class is checking is *which argument slot the source lands in*, not
    # how a path is spelled, so hard-coding one platform's spelling only
    # bought a red run on the other.
    SOURCE = Path("/in.webm")
    DEST = Path("/out.x")
    # Where it is written until it is whole; the suffix stays last, because
    # ffmpeg reads the container from it.
    PART = Path("/out.part.x")

    @staticmethod
    def _args(format_id, *, muted=False, start=2.6, end=22.8):
        exporter = FfmpegExporter(
            TestTheFfmpegCommandsSayWhatTheyMean.SOURCE,
            TestTheFfmpegCommandsSayWhatTheyMean.DEST,
            TrimState(duration=27.4, start=start, end=end),
            format_id,
            muted=muted,
            binary="/usr/bin/ffmpeg",
        )
        return exporter.arguments()

    def test_the_range_is_the_trim_not_the_whole_source(self):
        args = self._args("mp4")
        # A little before both ends: see TestTheCutLandsOnItsFrame.
        assert args[args.index("-ss") + 1] == "2.587"
        assert args[args.index("-t") + 1] == "20.200"

    def test_the_source_is_only_ever_an_input(self):
        # PRESERVE_ORIGINAL: the source appears after -i and nowhere else,
        # so no command can be one typo away from overwriting a recording.
        args = self._args("mp4")
        assert args[args.index("-i") + 1] == str(self.SOURCE)
        assert args.count(str(self.SOURCE)) == 1
        assert args[-1] == str(self.PART)

    def test_mp4_is_h264_in_a_layout_browsers_decode(self):
        args = self._args("mp4")
        assert "libx264" in args
        assert args[args.index("-pix_fmt") + 1] == "yuv420p"

    def test_muting_drops_the_track_rather_than_silencing_it(self):
        assert "-an" in self._args("mp4", muted=True)
        assert "-an" not in self._args("mp4", muted=False)
        assert "aac" in self._args("mp4", muted=False)

    def test_a_trimmed_webm_is_really_re_encoded(self):
        assert "libvpx-vp9" in self._args("webm")

    def test_only_dropping_the_sound_copies_the_video_as_it_is(self):
        # The whole of a WebM, into a WebM, minus its sound: every video
        # frame in the result is one the recording already has. Encoding
        # them again took as long as the clip and cost a generation.
        args = self._args("webm", muted=True, start=0.0, end=27.4)

        assert args[args.index("-c:v") + 1] == "copy"
        assert "libvpx-vp9" not in args
        assert "-an" in args
        # Nothing that only a re-encode can honour: a copy cut at -ss or -t
        # lands on a keyframe, not on the frame asked for, and a copied
        # stream cannot be given a new frame rate or a filter.
        for flag in ("-ss", "-t", "-r", "-fps_mode", "-vf"):
            assert flag not in args
        assert args[args.index("-i") + 1] == str(self.SOURCE)
        assert args[-1] == str(self.PART)

    def test_a_muted_trim_is_still_re_encoded(self):
        # A cut has to land on the frame it was made at, which a copy
        # cannot promise.
        args = self._args("webm", muted=True)

        assert "libvpx-vp9" in args
        assert "copy" not in args

    def test_a_change_of_container_is_still_re_encoded(self):
        args = self._args("mp4", muted=True, start=0.0, end=27.4)

        assert "libx264" in args
        assert "copy" not in args

    def test_a_copied_mp4_still_starts_playing_before_it_has_downloaded(self):
        args = FfmpegExporter(
            Path("/in.MP4"),
            self.DEST,
            TrimState(duration=27.4, start=0.0, end=27.4),
            "mp4",
            muted=True,
            binary="/usr/bin/ffmpeg",
        ).arguments()

        assert args[args.index("-c:v") + 1] == "copy"
        assert args[args.index("-movflags") + 1] == "+faststart"

    def test_gif_builds_its_own_palette(self):
        # A palette from this clip beats the fixed web palette by a wide
        # margin on the flat colour a screen recording is mostly made of.
        filters = self._args("gif")[self._args("gif").index("-vf") + 1]
        assert "palettegen" in filters and "paletteuse" in filters
        assert "-an" in self._args("gif")

    def test_a_format_ffmpeg_is_not_asked_to_handle_is_refused(self):
        # "frame" is a Qt path -- the pixels are already in memory.
        with pytest.raises(ValueError):
            self._args("frame")

    def test_progress_is_requested_in_a_parseable_form(self):
        args = self._args("mp4")
        assert args[args.index("-progress") + 1] == "pipe:1"


class TestWebmNeedsAnEncoderWheneverItIsNotACopy:
    def test_a_recording_that_is_not_a_webm_cannot_be_copied_into_one(self):
        # Untrimmed, but the file is an MP4: "copying" it wrote MP4 bytes
        # under a .webm name.
        unavailable = export_availability(
            trimmed=False, ffmpeg=False, webm_needs_encoding=True
        )
        assert "webm" in unavailable

    def test_an_untouched_webm_still_needs_nothing(self):
        unavailable = export_availability(
            trimmed=False, ffmpeg=False, webm_needs_encoding=False
        )
        assert "webm" not in unavailable

    def test_with_ffmpeg_it_is_always_reachable(self):
        assert export_availability(trimmed=True, ffmpeg=True, webm_needs_encoding=True) == {}


class TestSizeEstimatesFollowTheTrim:
    def test_an_estimate_scales_with_the_kept_duration(self):
        assert estimate_size_mb("mp4", 20.0) == pytest.approx(11.0)
        assert estimate_size_mb("mp4", 10.0) == pytest.approx(5.5)

    def test_a_still_has_a_fixed_estimate(self):
        # It is one frame; the trim length has nothing to do with it.
        assert estimate_size_mb("frame", 20.0) == estimate_size_mb("frame", 1.0)

    def test_gif_is_estimated_far_larger_than_mp4(self):
        # "Big above ~10 seconds" is a sentence; the figure is the answer.
        assert estimate_size_mb("gif", 20.0) > estimate_size_mb("mp4", 20.0) * 2


class TestExportsNeverTouchTheSource:
    def test_an_untrimmed_webm_is_copied_byte_for_byte(self, tmp_path):
        source = tmp_path / "recording.webm"
        source.write_bytes(b"not really a video, but bytes are bytes")
        destination = tmp_path / "copy.webm"

        export_copy(source, destination)

        assert destination.read_bytes() == source.read_bytes()
        assert source.exists()

    def test_a_still_frame_writes_a_real_png(self, tmp_path):
        image = QImage(64, 48, QImage.Format.Format_RGB32)
        image.fill(QColor("#c8d96a"))
        destination = tmp_path / "frame.png"

        export_frame(image, destination)

        # Read back rather than trusting the return: the point of this
        # export is a file another program can open.
        written = QImage(str(destination))
        assert written.size() == QSize(64, 48)
        assert written.pixelColor(10, 10) == QColor("#c8d96a")

    def test_exporting_a_frame_that_does_not_exist_says_so(self, tmp_path):
        with pytest.raises(ValueError):
            export_frame(QImage(), tmp_path / "nothing.png")


class TestTheReadoutIsNeverClippedShortOfItsLastFigure:
    """The trim readout answers "what am I about to export", and its last
    clause is the cut figure -- the one number that only appears when
    something was actually removed.

    `QLabel.sizeHint()` under-reports rich text by tens of pixels, and a
    label given that much rendered a sentence that read as complete while
    silently dropping its point. So what fits is measured here as well, off
    the plain text.
    """

    @staticmethod
    def _readout(state, width=2000):
        label = TrimReadout()
        label.resize(width, 26)
        label.set_state(state)
        return label

    TRIMMED = TrimState(duration=27.4, start=2.6, end=22.8)
    WHOLE = "in 00:02.18 · out 00:22.24 · keeping 00:20 of 00:27 · −00:07 cut"

    def test_all_of_it_where_there_is_room(self):
        label = self._readout(self.TRIMMED)
        needed = QFontMetrics(label.font()).horizontalAdvance(self.WHOLE)

        text = self._readout(self.TRIMMED, needed + 10).text()

        assert "in <" in text and "keeping" in text and "cut" in text

    def test_what_is_shown_fits_at_any_width(self):
        # One that held back nothing would fail this, and one that trusted
        # the rich text's own hint.
        label = self._readout(self.TRIMMED)
        metrics = QFontMetrics(label.font())
        least = metrics.horizontalAdvance("−00:07 cut") + 6

        for width in range(least, metrics.horizontalAdvance(self.WHOLE) + 40, 23):
            shown = self._readout(self.TRIMMED, width).text()
            plain = re.sub("<[^>]*>", "", shown)
            assert metrics.horizontalAdvance(plain) <= width
            assert plain.endswith("cut")

    def test_the_clauses_come_back_with_the_room(self):
        label = self._readout(self.TRIMMED, 50)
        label.resize(2000, 26)
        label.grab()

        assert "in <" in label.text()

    def test_no_cut_clause_when_nothing_was_cut(self):
        untrimmed = self._readout(TrimState(duration=27.4, start=0.0, end=27.4))

        assert "cut" not in untrimmed.text()
        assert "cut" in self._readout(self.TRIMMED).text()

    def test_the_kept_and_cut_figures_carry_their_own_colours(self):
        label = self._readout(TrimState(duration=27.4, start=2.6, end=22.8))

        assert tokens.PlayerColor.KEPT_FG in label.text()
        assert tokens.PlayerColor.CUT_FG in label.text()


class TestExportNamesNeverCollideWithTheSource:
    """`PRESERVE_ORIGINAL` -- the untrimmed original stays at its own path
    until the user explicitly overwrites it, which the export menu promises
    in so many words."""

    @staticmethod
    def _edit(tmp_path, monkeypatch, *, trimmed):
        source = tmp_path / "Recording from 2026-08-28 11-40-21.webm"
        source.write_bytes(b"stand-in")

        # The naming is pure path arithmetic on the edit; building the whole
        # window would need a decodable file and an event loop to say the
        # same thing.
        edit = Edit(source, MarkStore(), Crop())
        edit.trim.duration = 27.4
        edit.trim.start = 2.6 if trimmed else 0.0
        edit.trim.end = 22.8 if trimmed else 27.4
        return edit

    def test_a_trimmed_video_is_marked_as_a_different_clip(self, tmp_path, monkeypatch):
        edit = self._edit(tmp_path, monkeypatch, trimmed=True)
        assert edit.destination("mp4").name.endswith("(trimmed).mp4")

    def test_a_still_is_never_called_trimmed(self, tmp_path, monkeypatch):
        # One frame is not a trimmed clip, whatever the range says.
        edit = self._edit(tmp_path, monkeypatch, trimmed=True)
        assert "(trimmed)" not in edit.destination("frame").name
        assert edit.destination("frame").suffix == ".png"

    def test_an_untrimmed_export_keeps_the_plain_name(self, tmp_path, monkeypatch):
        edit = self._edit(tmp_path, monkeypatch, trimmed=False)
        assert edit.destination("mp4").name.endswith("11-40-21.mp4")

    def test_a_gif_is_named_as_a_gif(self, tmp_path, monkeypatch):
        # It was handed an .mp4 name, so ffmpeg wrote an H.264 file -- or
        # refused the GIF options outright -- and no GIF ever appeared.
        edit = self._edit(tmp_path, monkeypatch, trimmed=True)
        assert edit.destination("gif").name.endswith("(trimmed).gif")

    def test_an_export_is_never_the_recording_itself(self, tmp_path, monkeypatch):
        # A recording that is already an MP4 (gpu-screen-recorder writes
        # them), exported untrimmed as MP4: the plain name is the source's
        # own, and ffmpeg will not write the file it is reading.
        edit = self._edit(tmp_path, monkeypatch, trimmed=False)
        edit.path = edit.path.with_suffix(".mp4")
        edit.path.write_bytes(b"stand-in")

        destination = edit.destination("mp4")

        assert destination != edit.path
        assert destination.name.endswith("11-40-21 2.mp4")

    def test_a_second_export_does_not_overwrite_the_first(self, tmp_path, monkeypatch):
        edit = self._edit(tmp_path, monkeypatch, trimmed=True)
        first = edit.destination("mp4")
        first.write_bytes(b"already here")

        assert edit.destination("mp4") != first


class TestTheFfmpegOutputIsAFileOtherPlayersUnderstand:
    @staticmethod
    def _args(fps=None, format_id="mp4"):
        kwargs = {} if fps is None else {"fps": fps}
        return FfmpegExporter(
            Path("/in.webm"),
            Path("/out.mp4"),
            TrimState(duration=27.4, start=2.6, end=22.8),
            format_id,
            muted=True,
            binary="/usr/bin/ffmpeg",
            **kwargs,
        ).arguments()

    def test_odd_dimensions_are_rounded_down_to_even(self):
        # A snip is whatever rectangle was dragged, and H.264 in yuv420p
        # cannot encode an odd width -- the first real recording tried here
        # was 983x680 and libx264 refused it outright.
        filters = self._args()[self._args().index("-vf") + 1]
        assert "trunc(iw/2)*2" in filters and "trunc(ih/2)*2" in filters

    def test_a_timebase_masquerading_as_a_frame_rate_is_replaced(self):
        # GNOME writes `r_frame_rate=1000/1`, which is a millisecond
        # timebase. Believed, it made ffmpeg duplicate 31 real frames into
        # 1,455 and stamp the file 1000fps.
        args = self._args(fps=1000)
        assert args[args.index("-r") + 1] == str(tokens.PLAYER_FPS)

    def test_a_plausible_source_rate_is_kept(self):
        args = self._args(fps=60)
        assert args[args.index("-r") + 1] == "60"

    def test_the_output_is_constant_rate(self):
        args = self._args()
        assert args[args.index("-fps_mode") + 1] == "cfr"

    @pytest.mark.parametrize(
        "said, flag",
        [
            ("ffmpeg version 4.4.2-0ubuntu0.22.04.1 Copyright (c)", "-vsync"),
            ("ffmpeg version 5.0.1 Copyright (c)", "-vsync"),
            ("ffmpeg version 5.1.6-0+deb12u1 Copyright (c)", "-fps_mode"),
            ("ffmpeg version n7.1 Copyright (c)", "-fps_mode"),
            ("ffmpeg version N-118193-g5f38c82536 Copyright (c)", "-fps_mode"),
            ("", "-fps_mode"),
        ],
    )
    def test_an_ffmpeg_too_old_for_fps_mode_is_asked_the_old_way(
        self, monkeypatch, said, flag
    ):
        # 4.4, which Ubuntu 22.04 ships, refuses `-fps_mode` and every MP4
        # and WebM export with it.
        monkeypatch.setattr(systemffmpeg, "ffmpeg_says_it_is", lambda binary: said)
        args = self._args()
        assert args[args.index(flag) + 1] == "cfr"
        assert len({"-vsync", "-fps_mode"} & set(args)) == 1

    def test_a_gif_is_never_wider_than_the_clip(self):
        filters = self._args(format_id="gif")
        assert "scale='min(640,iw)':-1" in filters[filters.index("-vf") + 1]

    def test_gif_sets_its_rate_in_the_filter_instead(self):
        args = self._args(format_id="gif")
        assert "-fps_mode" not in args
        assert "fps=15" in args[args.index("-vf") + 1]


class TestTheCutClauseOnlyAppearsWhenItHasAFigure:
    def test_a_sub_second_cut_is_not_reported(self):
        # It renders as "−00:00 cut": a clause that announces a cut and then
        # reports nothing, which reads as a bug.
        state = TrimState(duration=2.4, start=0.11, end=2.05)
        assert state.trimmed is True
        assert state.cut_is_reportable is False

    def test_a_cut_of_a_second_or_more_is_reported(self):
        state = TrimState(duration=27.4, start=2.6, end=22.8)
        assert state.cut_is_reportable is True

    def test_an_untrimmed_range_reports_nothing(self):
        assert TrimState(duration=27.4, start=0.0, end=27.4).cut_is_reportable is False

    def test_the_readout_follows(self):
        label = TrimReadout()
        label.set_state(TrimState(duration=2.4, start=0.11, end=2.05))
        assert "cut" not in label.text()


class TestTheFileSOwnFrameRate:
    """`tokens.PLAYER_FPS` is the rate Snipux *records* at, not the rate of
    whatever file is open. `_on_metadata` reads the real one into
    `_source_fps`, and the exporter already honours it -- but frame stepping
    used the constant, so arrow keys moved two frames at a time through a
    60 fps recording, on exactly the files someone would trim precisely.
    """

    @staticmethod
    def _stub(source_fps):
        class FakePlayer:
            def __init__(self):
                self.position_ms = None

            def pause(self):
                pass

            def setPosition(self, ms):  # noqa: N802 - Qt spelling
                self.position_ms = ms

        trim = TrimState(
            duration=10.0, start=0.0, end=10.0, position=1.0, fps=source_fps
        )
        playback = Playback(trim, VideoCanvas(MarkStore()))
        playback.player = FakePlayer()
        return playback, trim

    def test_a_sixty_fps_recording_steps_one_sixtieth(self):
        playback, trim = self._stub(60.0)

        playback.step(1)

        assert trim.position == pytest.approx(1.0 + 1 / 60)

    def test_a_thirty_fps_recording_steps_one_thirtieth(self):
        playback, trim = self._stub(30.0)

        playback.step(1)

        assert trim.position == pytest.approx(1.0 + 1 / 30)

    def test_a_step_seeks_to_the_middle_of_its_frame(self):
        # To the millisecond, frame 31 of a 30 fps file starts at 1.033 and
        # really at 1.0333: the seek landed on frame 30, and the window
        # showed one frame while the trim was made on the next.
        playback, trim = self._stub(30.0)

        playback.step(1)

        assert 31 / 30 < playback.player.position_ms / 1000 < 32 / 30

    def test_steps_do_not_drift(self):
        playback, trim = self._stub(60.0)
        for _ in range(30):
            playback.step(1)
            # What the player reports back is where it was sent.
            trim.position = playback.player.position_ms / 1000

        assert int(trim.position * 60) == 90

    def test_start_here_and_end_here_keep_the_frame_on_screen(self):
        trim = TrimState(duration=10.0, start=0.0, end=10.0, fps=30.0)
        trimming = Trimming(trim, VideoCanvas(MarkStore()), TimelinePanel(trim))
        trim.position = 31.5 / 30   # the middle of frame 31
        trimming.mark_in()
        trim.position = 61.5 / 30
        trimming.mark_out()

        assert trim.start == pytest.approx(31 / 30)
        assert trim.end == pytest.approx(62 / 30)

    def test_stepping_back_stops_at_the_trim_start(self):
        playback, trim = self._stub(60.0)
        trim.start = 1.0

        playback.step(-1)

        assert trim.position == pytest.approx(1.0)


class TestCopyFileGoesThroughOutput:
    """The player built its own QMimeData, which omitted the
    `x-special/gnome-copied-files` flavour `output.copy_file_to_clipboard`
    sets -- the only one Nautilus reads for a paste -- and left the URI
    unencoded. Every default filename has spaces in it, so a copied
    recording never pasted into a GNOME file manager.
    """

    def test_copy_file_calls_the_shared_helper(self, tmp_path, monkeypatch):
        recording = tmp_path / "Recording from 2026-08-28 11-40-21.webm"
        recording.write_bytes(b"stand-in")
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)

        canvas = VideoCanvas(MarkStore())
        edit = Edit(recording, canvas.store, canvas.crop)
        window = WinWindow("Snipux", size=tokens.PlayerMetric.WINDOW_MIN)
        panel, footer = TimelinePanel(edit.trim), PlayerFooter(window)
        Exporting(
            edit, canvas, Playback(edit.trim, canvas),
            CropMode(canvas.crop, panel, footer), footer.status,
        ).copy_file()

        assert copied == [recording]


class _FakeDrop:
    """What `dragEnterEvent`/`dropEvent` read off a real drop event."""

    def __init__(self, path: Path):
        self._mime = QMimeData()
        self._mime.setUrls([QUrl.fromLocalFile(str(path))])
        self.accepted = False

    def mimeData(self) -> QMimeData:
        return self._mime

    def acceptProposedAction(self) -> None:
        self.accepted = True


def _recording(folder: Path, name: str = "clip.webm") -> Path:
    # Never played: these tests are about which file the window holds,
    # and a real decode would make them depend on this machine's codecs.
    path = folder / name
    path.write_bytes(b"")
    return path


@pytest.fixture
def windows():
    opened = []

    def make(*args, **kwargs):
        window = PlayerWindow(*args, **kwargs)
        opened.append(window)
        return window

    yield make
    for window in opened:
        # A window left with an unexported trim asks before closing, and
        # there is nobody here to answer.
        window.opening.confirm_discard = lambda: True
        window.close()


def _accent_pixels(pixmap) -> int:
    image = pixmap.toImage()
    accent = QColor(tokens.Color.ACCENT)
    return sum(
        1
        for y in range(0, image.height(), 2)
        for x in range(0, image.width(), 2)
        if QColor(image.pixel(x, y)) == accent
    )


class TestTheVideoEditorOnItsOwn:
    """`PlayerWindow()` with no file: `snipux --video-editor`."""

    def test_it_opens_on_an_empty_state_with_nothing_to_export(self, windows):
        window = windows()

        assert window.title_label.text() == "Video Editor"
        assert window._pages.currentWidget() is window._empty
        assert window.footer_bar.open_button.isEnabled()
        for control in (window.footer_bar.copy_button, window.footer_bar.folder_button, window.footer_bar.export_button):
            assert not control.isEnabled()

    def test_the_empty_state_paints_its_open_button(self, windows):
        window = windows()
        window.resize(*tokens.PlayerMetric.WINDOW_MIN)

        assert _accent_pixels(window._empty.grab()) > 100

    def test_a_dropped_recording_fills_it(self, windows, tmp_path):
        window = windows()
        target = _recording(tmp_path)

        window.dropEvent(_FakeDrop(target))

        assert window.path == target
        assert window.title_label.text() == "clip.webm"
        assert window._pages.currentWidget() is window._editor
        assert window.footer_bar.export_button.isEnabled()

    def test_a_hovering_file_lights_the_drop_zone(self, windows, tmp_path):
        window = windows()

        window.dragEnterEvent(_FakeDrop(tmp_path / "clip.webm"))
        assert window._empty.drag_active

        window.dragLeaveEvent(None)
        assert not window._empty.drag_active

    def test_its_keys_do_nothing_with_nothing_open(self, windows):
        window = windows()

        QTest.keyClick(window, Qt.Key.Key_I)

        assert window.edit.saved


class TestOpenAnotherRecording:
    """Open…, Ctrl+O and a drop load another recording into the window."""

    def test_ctrl_o_replaces_the_recording(self, windows, tmp_path, monkeypatch):
        window = windows(_recording(tmp_path, "first.webm"))
        second = _recording(tmp_path, "second.mp4")
        monkeypatch.setattr(
            QFileDialog, "getOpenFileName", lambda *a, **k: (str(second), "")
        )

        QTest.keyClick(window, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)

        assert window.path == second
        assert window.title_label.text() == "second.mp4"

    def test_the_footer_open_button_picks_a_file(self, windows, tmp_path, monkeypatch):
        window = windows(_recording(tmp_path, "first.webm"))
        second = _recording(tmp_path, "second.mkv")
        monkeypatch.setattr(
            QFileDialog, "getOpenFileName", lambda *a, **k: (str(second), "")
        )

        window.footer_bar.open_button.click()

        assert window.path == second

    def test_the_new_file_starts_untrimmed_with_its_sound_on(self, windows, tmp_path):
        window = windows(_recording(tmp_path, "first.webm"))
        window.state.duration, window.state.start, window.state.end = 20.0, 2.0, 15.0
        window.edit.muted = True
        window.edit.saved = True

        window.open_path(_recording(tmp_path, "second.webm"))

        assert (window.state.start, window.state.end, window.state.duration) == (0, 0, 0)
        assert window.edit.muted is False
        assert window.edit.saved is True

    def test_an_unsaved_trim_asks_before_it_is_discarded(self, windows, tmp_path, monkeypatch):
        first = _recording(tmp_path, "first.webm")
        window = windows(first)
        window.edit.touch()
        asked = []
        monkeypatch.setattr(
            QMessageBox,
            "question",
            lambda *a, **k: asked.append(True) or QMessageBox.StandardButton.Cancel,
        )

        window.open_path(_recording(tmp_path, "second.webm"))

        assert asked == [True]
        assert window.path == first
        assert window.edit.saved is False

    def test_confirming_discards_the_trim_and_opens_the_file(self, windows, tmp_path, monkeypatch):
        window = windows(_recording(tmp_path, "first.webm"))
        window.edit.touch()
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard
        )
        second = _recording(tmp_path, "second.webm")

        window.open_path(second)

        assert window.path == second
        assert window.edit.saved is True

    def test_nothing_to_lose_means_no_question(self, windows, tmp_path, monkeypatch):
        window = windows(_recording(tmp_path, "first.webm"))
        monkeypatch.setattr(
            QMessageBox, "question", lambda *a, **k: pytest.fail("nothing to discard")
        )
        second = _recording(tmp_path, "second.webm")

        window.open_path(second)

        assert window.path == second

    def test_a_file_that_is_not_a_recording_is_refused(self, windows, tmp_path, monkeypatch):
        first = _recording(tmp_path, "first.webm")
        window = windows(first)
        warnings = []
        monkeypatch.setattr(
            QMessageBox, "warning", lambda parent, title, text: warnings.append(text)
        )
        picture = tmp_path / "shot.png"
        picture.write_bytes(b"")

        window.open_path(picture)

        assert window.path == first
        assert len(warnings) == 1 and "shot.png" in warnings[0]

    def test_not_while_an_export_is_writing(self, windows, tmp_path):
        first = _recording(tmp_path, "first.webm")
        window = windows(first)
        window.exporting.busy = True

        window.open_path(_recording(tmp_path, "second.webm"))

        assert window.path == first
        assert "export" in window.status.label.text().lower()


class TestTheCutLandsOnItsFrame:
    @pytest.mark.parametrize("fps", [24.0, 30.0, 60.0])
    def test_the_seek_is_between_the_frame_before_and_the_first_kept(self, fps):
        for frame in (1, 31, 62, 100):
            args = TestTheCutLandsOnItsFrame.args(frame / fps, (frame + 10) / fps, fps)
            seek = float(args[args.index("-ss") + 1])
            cut = seek + float(args[args.index("-t") + 1])
            assert frame - 1 < seek * fps < frame
            assert frame + 9 < cut * fps < frame + 10

    def test_the_end_of_the_recording_is_not_cut_short(self):
        args = self.args(1.0, 10.0, 30.0)
        seek = float(args[args.index("-ss") + 1])
        assert seek + float(args[args.index("-t") + 1]) == pytest.approx(10.0, abs=0.002)

    @staticmethod
    def args(start, end, fps):
        return FfmpegExporter(
            Path("/in.webm"), Path("/out.mp4"),
            TrimState(duration=10.0, start=start, end=end), "mp4",
            muted=True, binary="/usr/bin/ffmpeg", fps=fps,
        ).arguments()


class TestAnFfmpegExportIsWholeOrAbsent:
    """What the process's signals turn into, with no process."""

    def _exporter(self, tmp_path):
        exporter = FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / "out.mp4",
            TrimState(duration=10.0, start=2.0, end=6.0), "mp4",
            muted=True, binary="/usr/bin/ffmpeg",
        )
        said = []
        exporter.finished.connect(lambda path: said.append(("finished", path)))
        exporter.failed.connect(lambda why: said.append(("failed", why)))
        return exporter, said

    def test_it_is_renamed_once_written(self, tmp_path):
        exporter, said = self._exporter(tmp_path)
        (tmp_path / "out.part.mp4").write_bytes(b"whole")

        exporter._on_finished(0, QProcess.ExitStatus.NormalExit)

        assert said == [("finished", str(tmp_path / "out.mp4"))]
        assert [path.name for path in tmp_path.iterdir()] == ["out.mp4"]

    def test_a_file_that_appeared_meanwhile_is_not_replaced(self, tmp_path):
        exporter, said = self._exporter(tmp_path)
        (tmp_path / "out.part.mp4").write_bytes(b"whole")
        (tmp_path / "out.mp4").write_bytes(b"somebody else's")

        exporter._on_finished(0, QProcess.ExitStatus.NormalExit)

        assert (tmp_path / "out.mp4").read_bytes() == b"somebody else's"
        assert said == [("finished", str(tmp_path / "out 2.mp4"))]

    @pytest.mark.parametrize(
        "code, status",
        [(1, QProcess.ExitStatus.NormalExit), (0, QProcess.ExitStatus.CrashExit)],
    )
    def test_a_failure_leaves_nothing_behind(self, tmp_path, code, status):
        exporter, said = self._exporter(tmp_path)
        (tmp_path / "out.part.mp4").write_bytes(b"half")

        exporter._on_finished(code, status)

        assert [kind for kind, _ in said] == ["failed"]
        assert list(tmp_path.iterdir()) == []

    def test_a_crash_is_reported_once(self, tmp_path):
        # QProcess says both: errorOccurred, then finished.
        exporter, said = self._exporter(tmp_path)

        exporter._on_error(QProcess.ProcessError.Crashed)
        exporter._on_finished(9, QProcess.ExitStatus.CrashExit)

        assert len(said) == 1

    def test_a_program_that_will_not_start_is_reported(self, tmp_path):
        exporter, said = self._exporter(tmp_path)

        exporter._on_error(QProcess.ProcessError.FailedToStart)

        assert said == [("failed", "ffmpeg could not be started")]

    def test_cancelling_says_nothing_and_leaves_nothing(self, tmp_path):
        exporter, said = self._exporter(tmp_path)
        (tmp_path / "out.part.mp4").write_bytes(b"half")

        exporter.cancel()
        exporter._on_finished(9, QProcess.ExitStatus.CrashExit)

        assert said == []
        assert list(tmp_path.iterdir()) == []


class _Recorder:
    def __init__(self):
        self.stopped = False
        self.state = QMediaRecorder.RecorderState.RecordingState

    def record(self):
        pass

    def stop(self):
        self.stopped = True

    def recorderState(self):  # noqa: N802 - Qt spelling
        return self.state

    def setVideoResolution(self, size):  # noqa: N802 - Qt spelling
        pass


class _Input:
    """A video input that takes frames only while `open`."""

    def __init__(self):
        self.open = True
        self.sent = []

    def sendVideoFrame(self, frame):  # noqa: N802 - Qt spelling
        if self.open:
            self.sent.append(frame.startTime())
        return self.open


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

    def test_it_waits_for_a_finished_file(self, export, tmp_path, monkeypatch):
        whole = []
        monkeypatch.setattr(mp4_recorder, "_mp4_is_finalised", lambda path: bool(whole))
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
        data = self._data
        return type("V", (), {"asstring": lambda _self, _count: data})()

    def byteCount(self):  # noqa: N802 - Qt spelling
        return len(self._data)

    def startTime(self):  # noqa: N802 - Qt spelling
        return self._starts


class _SoundInput(QObject):
    readyToSendAudioBuffer = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.open = True
        self.sent = []

    def sendAudioBuffer(self, buffer):  # noqa: N802 - Qt spelling
        if self.open:
            self.sent.append((buffer.startTime(), buffer.data().asstring(buffer.byteCount())))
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
            bits.setsize(frame.mappedBytes(0))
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


def _mark(kind, start=(10, 10), end=(40, 30), **kwargs):
    return kind(
        colour=QColor("#ff0000"), stroke_width=4,
        start=QPointF(*start), end=QPointF(*end), **kwargs,
    )


def _picture(colour="#202020", width=100, height=60):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    return image


def _drag_to(point: QPointF) -> QMouseEvent:
    # QTest's own move reports no button held.
    return QMouseEvent(
        QEvent.Type.MouseMove, point, point, Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
    )


class TestDrawingOnARecording:
    """The image editor's tools, over a frame (`snipux.annotate`)."""

    @pytest.fixture
    def window(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        # An empty file: what it says of that would put the tools away.
        window.playback.player.errorOccurred.disconnect()
        window.resize(1000, 700)
        window.show()
        window.state.duration = window.state.end = 10.0
        window.canvas.set_frame(_picture())
        window._annotate_button.click()
        QApplication.processEvents()
        return window

    def _drag(self, window, tool, start, end):
        """A drag between two points of the video's own pixels."""
        canvas = window.canvas
        window._bar.select_tool(tool)
        start, end = (canvas.to_widget(QPointF(*p)) for p in (start, end))
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start.toPoint())
        canvas.mouseMoveEvent(_drag_to(end))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end.toPoint())

    def test_a_mark_is_in_the_videos_own_pixels_at_any_zoom(self, window):
        window.canvas.set_zoom(160)

        self._drag(window, "rect", (10, 10), (60, 40))

        (mark,) = window._store.marks
        assert (mark.start - QPointF(10, 10)).manhattanLength() < 2
        assert (mark.end - QPointF(60, 40)).manhattanLength() < 2

    def test_a_press_draws_and_does_not_play(self, window, monkeypatch):
        played = []
        monkeypatch.setattr(window.playback.player, "play", lambda: played.append(True))

        self._drag(window, "rect", (10, 10), (60, 40))
        QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton,
                         pos=window.canvas.video_rect().center().toPoint())

        assert played == []

    def test_with_the_tools_put_away_a_click_plays_again(self, window, monkeypatch):
        played = []
        monkeypatch.setattr(window.playback.player, "play", lambda: played.append(True))
        window._bar.saveRequested.emit()

        QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton,
                         pos=window.canvas.video_rect().center().toPoint())

        assert played == [True]
        assert window._bar.isHidden()

    def test_the_bars_cover_none_of_the_picture(self, window):
        picture = window.canvas.video_rect().toAlignedRect()

        assert not picture.isEmpty()
        assert not picture.intersects(window._bar.geometry())
        assert not picture.intersects(window.transport.geometry())
        assert not window._bar.geometry().intersects(window.transport.geometry())

    def test_the_marks_are_painted_on_every_frame(self, window):
        window._store.add(_mark(Blackout))
        window._bar.saveRequested.emit()

        for colour in ("#ffffff", "#00ff00"):
            window.canvas.set_frame(_picture(colour))
            shown = window.canvas.ink.composited()
            assert shown.pixelColor(20, 20) == QColor(tokens.BLACKOUT_FILL)
            assert shown.pixelColor(80, 50) == QColor(colour)

    def test_a_mark_is_an_unexported_edit_and_undo_takes_it_back(self, window):
        assert not window.has_unsaved_work

        self._drag(window, "rect", (10, 10), (60, 40))
        assert window.has_unsaved_work
        assert "Unsaved edits" in window.pending_label.text()
        assert "1 mark" in window.overlays.size_badge.text()

        QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert not window._store and "mark" not in window.overlays.size_badge.text()

    def test_the_export_has_the_marks_and_a_name_of_its_own(self, window):
        mark = _mark(Rectangle)
        window._store.add(mark)

        window.exporting.run()

        (exporter,) = _FakeExporter.made
        assert exporter.marks == [mark] and exporter.size == QSize(100, 60)
        assert exporter.destination.name == "clip (edited).mp4"
        assert not window.has_unsaved_work

    def test_a_label_still_being_typed_is_exported(self, window):
        window._bar.select_tool("text")
        QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton,
                         pos=window.canvas.video_rect().center().toPoint())
        window.canvas.labels.editor.field.setText("here")

        window.exporting.run()

        assert [mark.text for mark in _FakeExporter.made[0].marks] == ["here"]

    def test_a_mark_made_during_an_export_is_still_unexported(self, window):
        _FakeExporter.slow = True
        window._store.add(_mark(Rectangle))
        window.exporting.run()
        window._store.add(_mark(Rectangle, (50, 10), (90, 40)))

        _FakeExporter.made[0].finish()

        assert window.has_unsaved_work

    @pytest.mark.parametrize("tool_format", ["mp4", "gif"])
    def test_without_ffmpeg_the_marks_go_too(self, window, monkeypatch, tool_format):
        class _Own(_FakeExporter):
            def __init__(
                self, source, destination, state, *, marks, muted=True, crop=None,
                parent=None,
            ):
                super().__init__(
                    source, destination, state, tool_format, muted=muted,
                    binary="", fps=30, marks=marks, parent=parent,
                )

        _system_ffmpeg_is(monkeypatch, None)
        monkeypatch.setattr(exporting_module, "Mp4Exporter", _Own)
        monkeypatch.setattr(exporting_module, "GifExporter", _Own)
        window.exporting.format = tool_format
        mark = _mark(Rectangle)
        window._store.add(mark)

        window.exporting.run()

        assert _FakeExporter.made[0].marks == [mark]

    def test_a_saved_frame_has_the_marks(self, window, tmp_path):
        window._store.add(_mark(Blackout))
        window.exporting.format = "frame"

        window.exporting.run()

        saved = QImage(str(tmp_path / "clip.png"))
        assert saved.pixelColor(20, 20) == QColor(tokens.BLACKOUT_FILL)
        assert saved.pixelColor(80, 50) == QColor("#202020")

    def test_another_recording_starts_clean(self, window, tmp_path):
        window._store.add(_mark(Rectangle))
        window.opening.confirm_discard = lambda: True

        window.open_path(_recording(tmp_path, "other.mp4"))

        assert not window._store and not window._store.can_undo
        assert not window.has_unsaved_work
        assert not window.canvas.is_annotating() and window._bar.isHidden()

    def test_the_letters_are_the_tools_while_drawing(self, window):
        window.state.position = 4.0

        QTest.keyClick(window, Qt.Key.Key_O)
        assert window._bar.active_tool == "ellipse"
        QTest.keyClick(window, Qt.Key.Key_I)
        assert window._bar.active_tool == "eyedropper"
        assert (window.state.start, window.state.end) == (0.0, 10.0)

    def test_the_tools_keys_do_nothing_until_they_are_out(self, window):
        window._bar.saveRequested.emit()

        QTest.keyClick(window, Qt.Key.Key_R)
        QTest.keyClick(window, Qt.Key.Key_M)

        assert window._bar.active_tool == tokens.SELECT_TOOL
        assert window.edit.muted

    def test_escape_puts_the_tools_away_and_leaves_the_window(self, window):
        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert not window.canvas.is_annotating() and window.isVisible()


class TestWhenAMarkIsThere:
    @pytest.fixture
    def window(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        window.playback.player.errorOccurred.disconnect()
        window.resize(1000, 700)
        window.show()
        window.state.duration = window.state.end = 10.0
        window.state.fps = 30.0
        window.canvas.set_frame(_picture(), 4.0)
        window._annotate_button.click()
        QApplication.processEvents()
        return window

    @pytest.fixture
    def mark(self, window):
        mark = _mark(Blackout)
        window._store.add(mark)
        window.canvas.selection.select(mark)
        return mark

    @staticmethod
    def _on(window):
        (mark,) = window._store.marks
        return [
            number for number in range(300) if mark.shows_at(number / 30)
        ]

    def test_a_new_one_is_on_the_whole_clip(self, window, mark):
        assert mark.span is None
        assert "whole clip" in window.panel.readout.text()

    def test_from_here_starts_on_the_frame_on_screen(self, window, mark):
        window.panel.show_from_button.clicked.emit()

        assert self._on(window) == list(range(120, 300))

    def test_to_here_ends_with_it(self, window, mark):
        window.panel.show_to_button.clicked.emit()

        assert self._on(window) == list(range(0, 121))

    def test_both_are_one_frame_at_least(self, window, mark):
        window.mark_times.show_from()
        window.mark_times.show_to()

        assert self._on(window) == [120]

    def test_from_here_past_its_end_is_on_to_the_end(self, window, mark):
        window.mark_times._set(1.0, 2.0)

        window.mark_times.show_from()

        assert self._on(window) == list(range(120, 300))

    def test_to_here_before_its_start_is_on_from_the_start(self, window, mark):
        window.mark_times._set(6.0, 8.0)

        window.mark_times.show_to()

        assert self._on(window) == list(range(0, 121))

    def test_whole_clip_takes_it_off_again_and_undo_puts_it_back(self, window, mark):
        window.mark_times.show_from()
        window.panel.show_always_button.clicked.emit()
        assert window._store.marks[0].span is None

        window._store.undo()

        assert window._store.marks[0].span is not None
        assert "on from" in window.panel.readout.text()

    def test_it_is_on_screen_then_and_only_then(self, window, mark):
        window.mark_times._set(3.0, 5.0)
        window.canvas.selection.select(None)

        for at, shown in ((2.0, False), (4.0, True), (6.0, False)):
            window.canvas.set_frame(_picture("#ffffff"), at)
            picture = window.canvas.marked_frame()
            assert (picture.pixelColor(20, 20) != QColor("#ffffff")) is shown
            assert window.canvas.ink.composited().pixelColor(20, 20) == picture.pixelColor(20, 20)

    def test_what_is_not_there_is_not_clicked_or_erased(self, window, mark):
        window.mark_times._set(3.0, 5.0)
        window.canvas.selection.select(None)
        window.canvas.set_frame(_picture(), 6.0)
        middle = window.canvas.to_widget(QPointF(25, 20)).toPoint()

        QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton, pos=middle)
        assert window.canvas.selected is None

        window._bar.select_tool("eraser")
        QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton, pos=middle)
        assert len(window._store) == 1

    def test_the_selected_one_stays_so_while_another_frame_is_found(self, window, mark):
        window.mark_times._set(3.0, 5.0)
        window.canvas.set_frame(_picture(), 6.0)
        window.canvas.grab()

        assert window.canvas.selected is not None
        window.mark_times.show_to()
        assert self._on(window)[-1] == 180

    def test_the_row_is_the_marks_only_while_one_is_selected(self, window, mark):
        assert not window.panel.show_from_button.isHidden() and window.panel.mark_in_button.isHidden()

        window.canvas.selection.select(None)

        assert window.panel.show_from_button.isHidden() and not window.panel.mark_in_button.isHidden()

    def test_the_arrows_move_the_mark_and_the_comma_steps(self, window, mark):
        stepped = []
        window.playback.step = stepped.append

        QTest.keyClick(window, Qt.Key.Key_Right)
        QTest.keyClick(window, Qt.Key.Key_Comma)
        QTest.keyClick(window, Qt.Key.Key_Period)

        assert stepped == [-1, 1]
        assert window._store.marks[0].start == mark.start + QPointF(1, 0)

    def test_the_lane_is_there_for_as_long_as_the_tools_are(self, window):
        assert window.rail.height() == tokens.PlayerMetric.RAIL_H + tokens.PlayerMetric.LANE_H

        window._annotate_button.click()

        assert window.rail.height() == tokens.PlayerMetric.RAIL_H

    def test_an_edge_dragged_in_the_lane_is_one_step(self, window, mark):
        window.mark_times._set(2.0, 8.0)
        rail = window.rail
        y = rail.height() - 5
        start = QPoint(round(rail.geo.x_for(2.0)), y)

        QTest.mousePress(rail, Qt.MouseButton.LeftButton, pos=start)
        for seconds in (3.0, 4.0):
            rail.drag_to(QPointF(rail.mapToGlobal(QPoint(round(rail.geo.x_for(seconds)), y))))
        QTest.mouseRelease(rail, Qt.MouseButton.LeftButton, pos=start)

        start, end = window._store.marks[0].span
        assert start == pytest.approx(4.0, abs=0.05) and end == 8.0
        window._store.undo()
        assert window._store.marks[0].span == (2.0, 8.0)

    def test_the_bar_itself_is_moved_and_a_click_on_it_is_not_a_move(self, window, mark):
        window.mark_times._set(2.0, 4.0)
        rail = window.rail
        y = rail.height() - 5
        at = QPoint(round(rail.geo.x_for(3.0)), y)

        QTest.mouseClick(rail, Qt.MouseButton.LeftButton, pos=at)
        assert window._store.marks[0].span == (2.0, 4.0)

        QTest.mousePress(rail, Qt.MouseButton.LeftButton, pos=at)
        rail.drag_to(QPointF(rail.mapToGlobal(QPoint(round(rail.geo.x_for(6.0)), y))))
        QTest.mouseRelease(rail, Qt.MouseButton.LeftButton, pos=at)
        start, end = window._store.marks[0].span
        assert start == pytest.approx(5.0, abs=0.05) and end == pytest.approx(7.0, abs=0.05)

    def test_the_lane_paints(self, window, mark):
        window.mark_times._set(2.0, 4.0)
        rail = window.rail
        shot = rail.grab().toImage()
        ratio = shot.devicePixelRatio()
        y = rail.height() - tokens.PlayerMetric.LANE_H // 2

        def at(seconds):
            return shot.pixelColor(round(rail.geo.x_for(seconds) * ratio), round(y * ratio))

        assert at(3.0) == QColor(tokens.PlayerColor.LANE_BAR_ON)
        assert at(6.0) != at(3.0)

    def test_ffmpeg_is_told_when_each_layer_is_there(self):
        layers = ink_layers(
            [replace(_mark(Blackout), span=(2.0, 4.0)),
             replace(_mark(Blackout), span=(2.0, 4.0)),
             _mark(Rectangle),
             replace(_mark(Blur), span=(1.0, 3.0))],
            QSize(100, 60),
        )

        graph, _out = ink_graph(layers, seek=1.0)

        # The two that are on together are one picture.
        assert [layer.span for layer in layers] == [(2.0, 4.0), None, (1.0, 3.0)]
        assert graph.count("enable=") == 2
        assert "enable='gte(t,1.0000)*lt(t,3.0000)'" in graph
        assert "enable='gte(t,0.0000)*lt(t,2.0000)'" in graph

    def test_spotlights_on_at_once_are_one_dim_at_every_moment(self):
        early = replace(_mark(Spotlight, (0, 0), (20, 20)), span=(0.0, 4.0))
        late = replace(_mark(Spotlight, (60, 0), (80, 20)), span=(2.0, 6.0))

        layers = ink_layers([early, late], QSize(100, 60))

        holes = {
            layer.span: tuple(
                layer.picture.pixelColor(x, 5).alpha() == 0 for x in (5, 70)
            )
            for layer in layers
        }
        assert holes == {
            (0.0, 2.0): (True, False), (2.0, 4.0): (True, True), (4.0, 6.0): (False, True),
        }

    def test_without_ffmpeg_only_the_marks_on_then_are_drawn(self, tmp_path):
        exporter = Mp4Exporter(
            tmp_path / "in.webm", tmp_path / "out.mp4",
            TrimState(duration=10.0, start=0.0, end=10.0), muted=True,
            marks=[replace(_mark(Blackout), span=(2.0, 4.0))],
        )

        colours = [
            exporter._inked(_picture("#ffffff"), at).pixelColor(20, 20)
            for at in (1.9, 2.0, 4.0)
        ]

        assert colours == [
            QColor("#ffffff"), QColor(tokens.BLACKOUT_FILL), QColor("#ffffff")
        ]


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
        assert "Unsaved trim" in window.pending_label.text()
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

    def test_an_edge_is_dragged_to_a_frame(self, rail):
        rail.state.cuts = [(8.0, 12.0)]
        y = tokens.PlayerMetric.RULER_H + 40
        press = QPoint(round(rail.geo.x_for(12.0)), y)

        QTest.mousePress(rail, Qt.MouseButton.LeftButton, pos=press)
        rail.drag_to(QPointF(rail.mapToGlobal(QPoint(round(rail.geo.x_for(15.0)), y))))
        QTest.mouseRelease(rail, Qt.MouseButton.LeftButton, pos=press)

        ((start, end),) = rail.state.cuts
        assert start == 8.0 and end == pytest.approx(15.0, abs=0.05)
        assert (end * 30) == pytest.approx(round(end * 30))

    def test_an_edge_stops_at_the_next_cut_and_before_its_own_other_edge(self, rail):
        rail.state.cuts = [(8.0, 12.0), (14.0, 16.0)]
        rail._drag, rail._dragged_cut = "cut-out", 0

        rail._drag_cut(15.0)
        assert rail.state.cuts[0][1] < 14.0
        rail._drag_cut(1.0)
        assert rail.state.cuts[0][1] > 8.0

    def test_the_cross_puts_it_back(self, rail):
        rail.state.cuts = [(8.0, 12.0)]
        told = []
        rail.trim_changed.connect(lambda: told.append(True))

        QTest.mouseClick(
            rail, Qt.MouseButton.LeftButton,
            pos=rail.cuts.restore_rect((8.0, 12.0)).center().toPoint(),
        )

        assert rail.state.cuts == [] and told

    def test_the_rail_shows_it(self, rail):
        plain = rail.grab().toImage()
        rail.state.cuts = [(8.0, 12.0)]
        rail.set_pending_cut(14.0)

        shown = rail.grab().toImage()

        ratio = shown.devicePixelRatio()
        y = round((tokens.PlayerMetric.RULER_H + 60) * ratio)
        edge = round(rail.geo.x_for(8.0) * ratio)
        assert shown.pixelColor(edge, y) == QColor(tokens.PlayerColor.CUT_EDGE)
        assert shown != plain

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
        assert "nothing to export" in window.status.label.text()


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
        window.footer_bar.crop_button.click()
        self._drag(window, start, end)
        QTest.keyClick(window, Qt.Key.Key_Return)

    def test_a_drag_on_the_whole_picture_is_the_crop(self, window):
        self._crop(window)

        assert window.canvas.crop.kept == QRect(100, 60, 200, 120)
        assert not window.canvas.crop.is_active()
        assert "Unsaved edits" in window.pending_label.text()
        assert "200 × 120" in window.overlays.size_badge.text()

    def test_it_is_even_whatever_was_dragged(self, window):
        self._crop(window, (101, 61), (299, 177))

        crop = window.canvas.crop.kept
        assert not any(each % 2 for each in crop.getRect())

    def test_an_odd_pictures_own_edge_is_reached(self, window):
        window.canvas.set_frame(_picture(width=401, height=241))
        window.footer_bar.crop_button.click()

        assert window.canvas.crop.pending == QRect(0, 0, 401, 241)

    def test_a_handle_and_then_all_of_it(self, window):
        self._crop(window)
        window.footer_bar.crop_button.click()

        self._drag(window, (300, 180), (340, 200))
        assert window.canvas.crop.pending == QRect(100, 60, 240, 140)
        self._drag(window, (200, 120), (220, 100))
        assert window.canvas.crop.pending == QRect(120, 40, 240, 140)
        # As far as the edge and no further, at the size it is.
        self._drag(window, (200, 120), (395, 235))
        assert window.canvas.crop.pending == QRect(160, 100, 240, 140)

    def test_it_is_never_too_small_to_be_found_again(self, window):
        window.footer_bar.crop_button.click()
        self._drag(window, (100, 60), (102, 61))

        assert window.canvas.crop.pending == QRect(0, 0, 400, 240)

    def test_escape_leaves_it_as_it_was(self, window):
        self._crop(window)
        window.footer_bar.crop_button.click()
        self._drag(window, (300, 180), (340, 200))

        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert window.canvas.crop.kept == QRect(100, 60, 200, 120)
        assert window.isVisible() and not window.canvas.crop.is_active()

    def test_the_whole_picture_is_no_crop(self, window):
        self._crop(window)
        window.footer_bar.crop_button.click()
        window.panel.crop_whole_button.clicked.emit()
        window.panel.crop_done_button.clicked.emit()

        assert window.canvas.crop.kept is None

    def test_the_row_says_what_there_is_to_do(self, window):
        window.footer_bar.crop_button.click()
        assert not window.panel.crop_done_button.isHidden() and window.panel.cut_button.isHidden()
        assert "400 × 240" in window.panel.readout.text()

        QTest.keyClick(window, Qt.Key.Key_Escape)
        assert window.panel.crop_done_button.isHidden() and not window.panel.cut_button.isHidden()

    def test_the_picture_is_clear_of_the_transport_meanwhile(self, window):
        window.canvas.set_frame(_picture(width=1600, height=1200))
        window.footer_bar.crop_button.click()

        picture = window.canvas.video_rect().toAlignedRect()
        assert not picture.intersects(window.transport.geometry())

    def test_only_it_is_shown_and_marks_stay_where_they_were(self, window):
        mark = _mark(Blackout, (100, 60), (140, 100))
        window._store.add(mark)
        self._crop(window)

        shown = window.canvas.video_rect()
        # Its top left corner is the mark's.
        assert (window.canvas.to_image(shown.topLeft()) - mark.start).manhattanLength() < 1
        shot = window.canvas.grab().toImage()
        at = (shown.topLeft() + QPointF(4, 4)) * shot.devicePixelRatio()
        assert shot.pixelColor(at.toPoint()).red() < 40

    def test_nothing_is_painted_past_its_edge(self, window):
        window._store.add(_mark(Blackout, (0, 0), (400, 240)))
        window._store.add(replace(_mark(Rectangle, (0, 0), (400, 240)), colour=QColor("#ff0000")))
        self._crop(window)
        shown = window.canvas.video_rect()
        outside = shown.topLeft() - QPointF(30, 20)

        shot = window.canvas.grab().toImage()
        seen = shot.pixelColor((outside * shot.devicePixelRatio()).toPoint())

        window.canvas.clear()
        bare = window.canvas.grab().toImage()
        under = bare.pixelColor((outside * bare.devicePixelRatio()).toPoint())
        assert abs(seen.red() - under.red()) < 12

    def test_a_drawing_tool_draws_in_the_whole_pictures_pixels(self, window):
        self._crop(window)
        window._annotate_button.click()
        window._bar.select_tool("rect")

        self._drag(window, (150, 80), (250, 150))

        (mark,) = window._store.marks
        assert (mark.start - QPointF(150, 80)).manhattanLength() < 3

    def test_drawing_puts_the_crop_away_and_the_other_way_round(self, window):
        window.footer_bar.crop_button.click()
        self._drag(window, (100, 60), (300, 180))

        window._annotate_button.click()
        assert not window.canvas.crop.is_active() and window.canvas.crop.kept is not None

        window.footer_bar.crop_button.click()
        assert window.canvas.crop.is_active() and not window.canvas.is_annotating()

    def test_a_still_is_cropped(self, window):
        self._crop(window)

        assert window.canvas.marked_frame().size() == QSize(200, 120)

    def test_one_still_being_dragged_is_exported(self, window):
        window.footer_bar.crop_button.click()
        self._drag(window, (100, 60), (300, 180))

        window.exporting.run()

        (exporter,) = _FakeExporter.made
        assert exporter.crop == QRect(100, 60, 200, 120)
        assert exporter.size == QSize(400, 240)
        assert exporter.destination.name == "clip (edited).mp4"
        assert not window.has_unsaved_work

    def test_another_file_has_none(self, window, tmp_path):
        self._crop(window)
        window.footer_bar.crop_button.click()

        window._load(_recording(tmp_path, "other.mp4"))

        assert window.canvas.crop.kept is None and not window.canvas.crop.is_active()

    def test_the_handles_paint(self, window):
        window.footer_bar.crop_button.click()
        self._drag(window, (100, 60), (300, 180))
        canvas = window.canvas

        shot = canvas.grab().toImage()

        corner = canvas.to_widget(QPointF(100, 60)) * shot.devicePixelRatio()
        assert shot.pixelColor(corner.toPoint()) == QColor(tokens.Color.ACCENT)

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


class TestInkForFfmpeg:
    SIZE = QSize(100, 60)

    def test_ink_is_one_picture_and_solid_covers_are_ink(self):
        (layer,) = ink_layers(
            [_mark(Rectangle), _mark(Blackout, (50, 10), (90, 40))], self.SIZE
        )

        ink = layer.picture
        assert ink.size() == self.SIZE
        assert ink.pixelColor(60, 20) == QColor(tokens.BLACKOUT_FILL)
        assert ink.pixelColor(95, 55).alpha() == 0

    def test_a_blur_is_between_the_ink_under_it_and_the_ink_over_it(self):
        blur = _mark(Blur)

        layers = ink_layers([_mark(Rectangle), blur, _mark(Rectangle)], self.SIZE)

        assert layers[0].picture is not None and layers[2].picture is not None
        assert (layers[1].mark, layers[1].rect) == (blur, QRect(10, 10, 30, 20))

    def test_a_blur_off_the_edge_is_cut_to_the_video(self):
        (layer,) = ink_layers([_mark(Blur, (-20, 40), (30, 90))], self.SIZE)
        assert layer.rect == QRect(0, 40, 30, 20)
        assert ink_layers([_mark(Blur, (200, 0), (300, 40))], self.SIZE) == []

    def test_two_spotlights_are_one_dim_with_two_holes(self):
        layers = ink_layers(
            [_mark(Spotlight, (0, 0), (20, 20)), _mark(Blur),
             _mark(Spotlight, (60, 0), (80, 20))],
            self.SIZE,
        )

        dim = layers[0].picture
        assert len(layers) == 2
        assert dim.pixelColor(5, 5).alpha() == dim.pixelColor(70, 5).alpha() == 0
        assert dim.pixelColor(40, 50).alpha() > 0

    def test_the_layers_are_what_a_still_would_be(self):
        # Without the sampling ones, which ffmpeg does: the rest laid over
        # a frame in turn is `render`'s own picture of it.
        marks = [_mark(Rectangle), _mark(Spotlight, (5, 5), (70, 50)), _mark(Blackout)]
        frame = _picture("#80a0c0")
        (layer,) = ink_layers(marks, self.SIZE)

        painter = QPainter(frame)
        painter.drawImage(0, 0, layer.picture)
        painter.end()

        want = render(_picture("#80a0c0"), marks)
        for x in range(0, 100, 7):
            for y in range(0, 60, 7):
                got, expected = frame.pixelColor(x, y), want.pixelColor(x, y)
                assert all(
                    abs(a - b) <= 2 for a, b in zip(got.getRgb(), expected.getRgb())
                ), (x, y)

    def test_the_graph_samples_as_the_screen_does(self):
        graph, out = ink_graph(ink_layers([_mark(Pixelate, strength=10)], self.SIZE))

        assert "crop=30:20:10:10" in graph and "scale=3:2:flags=area" in graph
        assert "scale=30:20:flags=neighbor" in graph
        assert "overlay=10:10:format=gbrp" + out in graph

    @pytest.mark.parametrize("format_id", ["mp4", "webm", "gif"])
    def test_the_command_reads_the_ink_and_keeps_the_trim(self, tmp_path, format_id):
        args = self._exporter(tmp_path, format_id).arguments()

        ink = args.index(str(tmp_path / "out.part.ink0.png"))
        assert args.index("-ss") < ink < args.index("-t")
        assert "-vf" not in args
        assert args[args.index("-filter_complex") + 1].endswith("[out]")
        assert args[args.index("-map") + 1] == "[out]"

    def _exporter(self, tmp_path, format_id="mp4"):
        exporter = FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / f"out.{format_id}",
            TrimState(duration=10.0, start=0.0, end=10.0), format_id,
            muted=False, binary="/usr/bin/ffmpeg",
            marks=[_mark(Rectangle)], size=self.SIZE,
        )
        exporter._write_ink()
        return exporter

    def test_an_untrimmed_clip_with_ink_is_not_copied(self, tmp_path):
        assert "copy" not in self._exporter(tmp_path).arguments()

    def test_the_ink_does_not_outlive_the_export(self, tmp_path):
        for end in ("_fail", "cancel"):
            exporter = self._exporter(tmp_path)
            assert [p.suffix for p in tmp_path.iterdir()] == [".png"]
            exporter._fail("stopped") if end == "_fail" else exporter.cancel()
            assert list(tmp_path.iterdir()) == [], end

        exporter = self._exporter(tmp_path)
        exporter._part.write_bytes(b"whole")
        exporter._on_finished(0, QProcess.ExitStatus.NormalExit)
        assert [p.name for p in tmp_path.iterdir()] == ["out.mp4"]

    def test_a_folder_that_takes_no_ink_is_a_failure(self, tmp_path):
        exporter = FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / "gone" / "out.mp4",
            TrimState(duration=10.0, start=0.0, end=10.0), "mp4",
            muted=False, binary="/usr/bin/ffmpeg",
            marks=[_mark(Rectangle)], size=self.SIZE,
        )
        said = []
        exporter.failed.connect(said.append)

        exporter.start()

        assert len(said) == 1 and exporter._process is None


class TestAFileThatWillNotPlay:
    def test_an_empty_recording_says_it_is_empty(self, windows, tmp_path):
        window = windows(_recording(tmp_path, "empty.mp4"))

        window._on_unplayable("Could not open file")

        assert "recording is empty" in window.status.label.text()

    def test_a_damaged_recording_passes_on_qts_reason(self, windows, tmp_path):
        path = tmp_path / "damaged.mp4"
        path.write_bytes(b"not a video")
        window = windows(path)

        window._on_unplayable("Invalid data")

        assert window.status.label.text() == "Could not play this file: Invalid data"

    def test_it_cannot_be_exported_but_can_be_found(self, windows, tmp_path):
        window = windows(_recording(tmp_path, "empty.mp4"))

        window._on_unplayable("Could not open file")

        assert not window.footer_bar.export_button.isEnabled()
        assert not window.footer_bar.copy_button.isEnabled()
        assert window.footer_bar.folder_button.isEnabled()


class _FakeExporter(QObject):
    """Stands in for `FfmpegExporter`: records what it was asked to write
    and, on `start()`, writes a file there and says so. No ffmpeg runs."""

    progressed = pyqtSignal(float)
    finished = pyqtSignal(str)
    failed = pyqtSignal(str)
    made: list = []
    fail_with: str | None = None
    # Held until the test calls `finish()`, as a real one is for seconds.
    slow = False
    cancelled = False

    def __init__(
        self, source, destination, state, format_id,
        *, muted, binary, fps, marks=(), size=None, has_sound=True, crop=None,
        parent=None,
    ):
        super().__init__(parent)
        self.marks, self.size = list(marks), size
        self.source, self.destination = source, destination
        self.format_id, self.muted = format_id, muted
        self.range = (state.start, state.end)
        self.gaps, self.crop = state.gaps, crop
        type(self).made.append(self)

    def start(self) -> None:
        if type(self).fail_with is not None:
            self.failed.emit(type(self).fail_with)
            return
        if not type(self).slow:
            self.finish()

    def finish(self) -> None:
        self.destination.write_bytes(b"exported")
        self.finished.emit(str(self.destination))

    def cancel(self) -> None:
        self.cancelled = True


def _system_ffmpeg_is(monkeypatch, binary) -> None:
    """For everything that asks."""
    for asker in (exporting_module, menus, formats):
        monkeypatch.setattr(asker, "system_ffmpeg", lambda: binary)


@pytest.fixture
def exporting(monkeypatch):
    """A system ffmpeg that is "there", with `_FakeExporter` behind it."""
    _FakeExporter.made = []
    _FakeExporter.fail_with = None
    _FakeExporter.slow = False
    _system_ffmpeg_is(monkeypatch, "/usr/bin/ffmpeg")
    monkeypatch.setattr(exporting_module, "FfmpegExporter", _FakeExporter)
    copied = []
    monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)
    return copied


def _trim(window, start=2.0, end=6.0, duration=10.0) -> None:
    window.state.duration = duration
    window.state.start, window.state.end = start, end
    window.edit.touch()


class TestAnEditReachesAFile:
    """The recordings Hyprland makes are MP4s, and the editor was built
    around GNOME's WebMs: its exports named the wrong file, or the source
    itself, and Copy handed over the recording the edit was made on."""

    def test_a_trim_is_written_to_a_new_file_beside_the_recording(
        self, windows, tmp_path, exporting
    ):
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)
        written = []
        window.exported.connect(written.append)
        _trim(window)

        window.exporting.run()

        exporter = _FakeExporter.made[0]
        assert exporter.source == source
        assert exporter.destination == tmp_path / "clip (trimmed).mp4"
        assert exporter.range == (2.0, 6.0)
        assert exporter.destination.exists()
        assert written == [str(exporter.destination)]
        assert source.read_bytes() == b""  # the recording is never written to

    def test_the_footer_goes_on_saying_where_the_edit_went(
        self, windows, tmp_path, exporting
    ):
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)

        window.exporting.run()
        # What the footer falls back to once the short-lived message goes.
        window._sync_chrome()

        assert window.status.label.text() == "Saved to clip (trimmed).mp4"
        assert "clip (trimmed).mp4" in window.status.path_label.toolTip()

        # A further edit is a different clip, and that file is not it.
        _trim(window, 3.0, 5.0)
        assert window.status.label.text() == "Edited — not exported"
        assert window.status.path_label.toolTip().endswith("clip.mp4")

    def test_copy_after_an_export_copies_the_export(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.run()

        window.exporting.copy_file()

        assert exporting == [tmp_path / "clip (trimmed).mp4"]

    def test_copy_over_an_unexported_trim_exports_it_first(
        self, windows, tmp_path, exporting
    ):
        # It copied the recording, untrimmed, and said "Copied".
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)
        _trim(window)

        window.exporting.copy_file()

        assert exporting == [tmp_path / "clip (trimmed).mp4"]
        assert window.edit.saved is True
        assert "copied" in window.status.label.text().lower()

    def test_copy_with_no_edit_copies_the_recording(self, windows, tmp_path, exporting):
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)

        window.exporting.copy_file()

        assert exporting == [source]
        assert _FakeExporter.made == []

    def test_a_failed_export_copies_nothing(self, windows, tmp_path, exporting):
        _FakeExporter.fail_with = "No space left on device"
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)

        window.exporting.copy_file()

        assert exporting == []
        assert window.edit.saved is False
        assert window.status.label.text() == "No space left on device"
        # And the next successful export does not copy behind the user's back.
        _FakeExporter.fail_with = None
        window.exporting.run()
        assert exporting == []

    def test_a_gif_is_written_as_a_gif(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.menus.choose_format("gif")

        window.exporting.run()

        assert _FakeExporter.made[0].format_id == "gif"
        assert _FakeExporter.made[0].destination == tmp_path / "clip (trimmed).gif"

    def test_an_mp4_recording_is_encoded_to_webm_not_renamed(
        self, windows, tmp_path, exporting
    ):
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)
        window.menus.choose_format("webm")

        window.exporting.run()

        assert _FakeExporter.made[0].format_id == "webm"
        assert _FakeExporter.made[0].destination == tmp_path / "clip.webm"

    def test_without_ffmpeg_an_mp4_recording_cannot_become_a_webm(
        self, windows, tmp_path, exporting, monkeypatch
    ):
        _system_ffmpeg_is(monkeypatch, None)
        window = windows(_recording(tmp_path, "clip.mp4"))
        window.menus.choose_format("webm")

        window.exporting.run()

        assert window.status.label.text() == EXPORT_UNAVAILABLE["webm"]
        assert not (tmp_path / "clip.webm").exists()

    def test_exporting_an_unedited_recording_writes_nothing(
        self, windows, tmp_path, exporting
    ):
        # Same container, nothing cut, sound left alone: the file asked for
        # is the file that is open. It used to be handed to ffmpeg as both
        # input and output, which failed with "Error opening output files".
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)

        window.exporting.run()

        assert _FakeExporter.made == []
        assert list(tmp_path.iterdir()) == [source]
        assert "clip.mp4" in window.status.label.text()

    def test_dropping_the_sound_is_an_edit_worth_a_file(
        self, windows, tmp_path, exporting
    ):
        source = _recording(tmp_path, "clip.mp4")
        window = windows(source)
        window.toggle_mute()

        window.exporting.run()

        exporter = _FakeExporter.made[0]
        assert exporter.muted is True
        assert exporter.destination == tmp_path / "clip 2.mp4"

    def test_ctrl_s_exports(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)

        QTest.keyClick(window, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)

        assert len(_FakeExporter.made) == 1

    def test_closing_while_exporting_asks_and_then_stops_it(
        self, windows, tmp_path, exporting, monkeypatch
    ):
        _FakeExporter.slow = True
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.run()
        exporter = _FakeExporter.made[0]
        assert window.has_unsaved_work and window.is_exporting
        window.show()
        answers = [
            QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Discard
        ]
        asked = []
        monkeypatch.setattr(
            QMessageBox, "question",
            lambda parent, title, *a, **k: (asked.append(title), answers.pop(0))[1],
        )

        window.close()
        assert window.isVisible() and not exporter.cancelled

        window.close()
        assert not window.isVisible() and exporter.cancelled
        assert asked == ["Stop exporting?"] * 2

    def test_an_export_of_work_already_saved_still_asks(
        self, windows, tmp_path, exporting
    ):
        # A second export of the same trim: nothing is dirty, and closing
        # killed ffmpeg part-way without a word.
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.run()
        assert not window.has_unsaved_work
        _FakeExporter.slow = True

        window.exporting.run()

        assert window.has_unsaved_work

    def test_discarding_the_work_stops_the_export(self, windows, tmp_path, exporting):
        _FakeExporter.slow = True
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.run()

        window.discard_unsaved_work()

        assert _FakeExporter.made[0].cancelled
        # And closing has nothing left to ask about.
        assert not window.has_unsaved_work

    def test_a_trim_changed_during_the_export_is_not_saved_by_it(
        self, windows, tmp_path, exporting
    ):
        _FakeExporter.slow = True
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.copy_file()
        _trim(window, 3.0, 5.0)

        _FakeExporter.made[0].finish()

        assert window.edit.saved is False
        assert window.edit.last_export is None
        assert exporting == [], "copied a clip that is not the one on screen"
        assert "changed since" in window.status.label.text()
        assert not window.is_exporting

    def test_without_ffmpeg_a_gif_is_written_by_snipux_itself(
        self, windows, tmp_path, exporting, monkeypatch
    ):
        made = []

        class _Gif(_FakeExporter):
            def __init__(
                self, source, destination, state, *, marks, crop, parent=None
            ):
                super().__init__(
                    source, destination, state, "gif",
                    muted=True, binary="", fps=15, marks=marks, parent=parent,
                )
                made.append(destination.suffix)

        _system_ffmpeg_is(monkeypatch, None)
        monkeypatch.setattr(exporting_module, "GifExporter", _Gif)
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.exporting.format = "gif"

        window.exporting.run()

        assert made == [".gif"]

    def test_closing_over_an_unexported_trim_asks_first(
        self, windows, tmp_path, exporting
    ):
        window = windows(_recording(tmp_path, "clip.mp4"))
        _trim(window)
        window.show()
        asked = []
        window.opening.confirm_discard = lambda: asked.append(True) and False

        window.close()

        assert asked == [True]
        assert window.isVisible()

        window.opening.confirm_discard = lambda: True
        window.close()
        assert not window.isVisible()

    def test_closing_with_nothing_pending_does_not_ask(self, windows, tmp_path, exporting):
        window = windows(_recording(tmp_path, "clip.mp4"))
        window.show()
        window.opening.confirm_discard = lambda: pytest.fail("asked with nothing to lose")

        window.close()

        assert not window.isVisible()


class TestAFilmstripThumbnailIsKeptSmall:
    """Sixteen frames are read when a recording opens. Each was kept at
    full size -- 14MB for a 2560x1440 monitor -- to be drawn 44 pixels
    tall."""

    def test_a_full_screen_frame_is_shrunk_to_what_a_cell_can_show(self):
        frame = QImage(2560, 1440, QImage.Format.Format_RGB32)
        frame.fill(QColor("#336699"))

        shrunk = thumbnail(frame)

        # Still covers the tallest and widest cell there is...
        assert shrunk.height() >= tokens.PlayerMetric.RAIL_H
        assert shrunk.width() >= 240
        # ...at the frame's own shape...
        assert shrunk.width() / shrunk.height() == pytest.approx(16 / 9, rel=0.02)
        # ...and a small fraction of its size.
        assert shrunk.sizeInBytes() < frame.sizeInBytes() / 50
        assert shrunk.pixelColor(10, 10) == QColor("#336699")

    def test_a_frame_already_small_is_not_enlarged(self):
        frame = QImage(200, 120, QImage.Format.Format_RGB32)
        frame.fill(QColor("#336699"))

        assert thumbnail(frame).size() == QSize(200, 120)

    def test_a_tall_narrow_frame_keeps_enough_width_to_fill_a_cell(self):
        # A cell is filled by expanding, so a thumbnail shrunk on height
        # alone would be stretched back up across the cell's width.
        frame = QImage(400, 3000, QImage.Format.Format_RGB32)
        frame.fill(QColor("#336699"))

        shrunk = thumbnail(frame)

        assert shrunk.width() >= 240
        assert shrunk.height() < 3000

    def test_the_thumbnail_does_not_share_the_frames_memory(self):
        # The decoder reuses a frame's buffer once the signal returns.
        frame = QImage(200, 120, QImage.Format.Format_RGB32)
        frame.fill(QColor("#336699"))

        shrunk = thumbnail(frame)
        frame.fill(QColor("#000000"))

        assert shrunk.pixelColor(10, 10) == QColor("#336699")


class TestTheLoudestSampleInABuffer:
    """What one decoded buffer contributes to the waveform."""

    @staticmethod
    def _floats(*values):
        from array import array

        return array("f", values).tobytes()

    def test_it_is_the_largest_sample(self):
        assert loudest(self._floats(0.1, 0.5, 0.25)) == pytest.approx(0.5)

    def test_a_swing_below_zero_is_as_loud_as_one_above(self):
        # Sound swings both ways; taking only the maximum would draw a
        # buffer that peaks downwards as nearly silent.
        assert loudest(self._floats(0.1, -0.75, 0.25)) == pytest.approx(0.75)

    def test_a_buffer_that_is_not_whole_samples_is_skipped(self):
        assert loudest(self._floats(0.5)[:-1]) is None

    def test_an_empty_buffer_is_skipped(self):
        assert loudest(b"") is None
