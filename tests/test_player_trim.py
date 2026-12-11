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
from snipux.player import TrimState
from snipux.player.canvas import VideoCanvas
from snipux.player.filmstrip import thumbnail
from snipux.player.playback import Playback
from snipux.player.timeline import TimelinePanel
from snipux.player.timeline.readout import TrimReadout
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
