"""The player's timeline: the trim, the rail it is dragged on, and what is
said about it.

The load-bearing claim here is that every readout in the window is a
different phrasing of one `TrimState`, and that what the transport, the
canvas badge, the trim row and the export estimate say can never disagree.
The second is that the rail maps a pixel to a time against *itself*, which
is the difference between a handle that drags and one that teleports.
"""

from __future__ import annotations

import math
import re

import pytest
from PySide6.QtCore import QPoint, QPointF, QSize
from PySide6.QtGui import QColor, QFontMetrics, QImage

from player_support import (
    _a_current_ffmpeg,  # noqa: F401 - a fixture
    qapp,  # noqa: F401 - a fixture
    rail,  # noqa: F401 - a fixture
)

from snipux.design import tokens
from snipux.marks import MarkStore
from snipux.player.rail import metrics
from snipux.player import TrimState
from snipux.player.canvas import VideoCanvas
from snipux.player.filmstrip import thumbnail
from snipux.player.playback import Playback
from snipux.player.timeline import TimelinePanel
from snipux.player.transport.readout import FinalReadout
from snipux.player.times import format_clock, format_timecode
from snipux.player.transport import TransportBar
from snipux.player.trimming import Trimming
from snipux.player.trimsteps import TrimHistory
from snipux.player.waveform import loudest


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
        flag = QColor(metrics.PLAYHEAD)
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

    def test_no_waveform_row_without_an_audio_track(self, rail):
        # A flat line looks like silence; silence is not the same fact as
        # no audio at all, so there is no row.
        assert rail.geo.audio_rows == 0

    def test_peaks_make_the_row_and_the_timeline_taller(self, rail):
        silent = rail.height()

        rail.set_peaks([abs(math.sin(i * 0.7)) for i in range(120)])

        assert rail.geo.audio_rows == 1
        assert rail.height() > silent

    def test_the_row_is_there_before_the_waveform_is(self, rail):
        rail.expect_audio()

        assert rail.geo.audio_rows == 1

    def test_muting_greys_the_whole_waveform(self, rail):
        # "This export has no audio" has to be visible without reading a
        # control, so the greying is what the mute button promises.
        rail.set_peaks([1.0] * 120)
        loud = rail.grab().toImage()
        rail.set_muted(True)
        muted = rail.grab().toImage()

        assert loud != muted



class TestTheTransportSaysWhatWillBeExported:
    def test_loop_starts_engaged(self):
        # You are judging a short clip, and a clip that stops dead after
        # two seconds cannot be judged.
        assert TransportBar().loop_button._tone == "accent"

    def test_the_time_is_in_tenths(self):
        bar = TransportBar()

        bar.show_time(0.0, 10.0)

        assert bar.time_label.text() == "0:00.0 / 0:10.0"

    def test_the_effects_button_counts_them(self):
        bar = TransportBar()

        bar.show_effects(3, True)

        assert "3" in bar.effects_button._text
        assert bar.effects_button._tone == "lit"

    def test_the_readout_gives_the_length_kept_and_the_whole(self):
        label = FinalReadout()

        label.set_state(TrimState(duration=27.4, start=2.6, end=22.8))

        assert re.sub("<[^>]*>", "", label.text()) == "Final 0:20.2 of 0:27.4"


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
        store = MarkStore()
        trimming = Trimming(
            trim, VideoCanvas(store), TimelinePanel(trim), TrimHistory(trim, store)
        )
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
