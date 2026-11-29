"""Sound laid out in the recording's time."""

import pytest

from snipux.recording.windows.sound.convert import FRAME_BYTES, RATE
from snipux.recording.windows.sound.media_clock import MediaClock
from snipux.recording.windows.sound.track import SoundTrack


def pcm(milliseconds, mark=b"\x01"):
    return mark * (FRAME_BYTES * RATE * milliseconds // 1000)


def ms(chunks):
    """What was written, as (kind, milliseconds)."""
    return [
        ("silence", chunk * 1000 / RATE) if isinstance(chunk, int)
        else ("sound", len(chunk) / FRAME_BYTES * 1000 / RATE)
        for chunk in chunks
    ]


@pytest.fixture
def track():
    made = SoundTrack()
    made.begin(10.0)
    return made


class TestMediaClock:
    def test_time_starts_at_the_first_frame_and_only_once(self):
        clock = MediaClock()
        clock.begin(10.0)
        clock.begin(20.0)

        assert clock.seconds_in(9.0) == 0.0
        assert clock.seconds_in(12.0) == 2.0

    def test_paused_time_does_not_pass(self):
        clock = MediaClock()
        clock.begin(10.0)
        clock.pause(12.0)

        assert clock.seconds_in(15.0) == 2.0

        clock.resume(3.0)

        assert clock.seconds_in(15.5) == 2.5

    def test_the_picture_says_how_long_a_pause_was(self):
        # The frames left out spanned 2.9 s of a pause that took 3.
        clock = MediaClock()
        clock.begin(10.0)
        clock.pause(12.0)
        clock.resume(2.9)

        assert clock.seconds_in(15.0) == pytest.approx(2.1)

    def test_every_pause_counts(self):
        clock = MediaClock()
        clock.begin(0.0)
        for start in (1.0, 3.0):
            clock.pause(start)
            clock.resume(1.0)

        assert clock.seconds_in(5.0) == pytest.approx(3.0)

    def test_a_pause_the_first_frame_fell_in_counts_from_that_frame(self):
        clock = MediaClock()
        clock.pause(9.0)
        clock.begin(10.0)
        clock.resume(2.0)

        assert clock.seconds_in(11.5) == pytest.approx(0.5)

    def test_a_pause_before_the_recording_costs_it_nothing(self):
        clock = MediaClock()
        clock.pause(1.0)
        clock.resume(2.0)
        clock.begin(10.0)

        assert clock.seconds_in(11.0) == pytest.approx(1.0)

    def test_pausing_again_before_the_last_pause_is_out_starts_after_it(self):
        clock = MediaClock()
        clock.begin(0.0)
        clock.pause(1.0)
        clock.resume(2.0)  # out until 3
        clock.pause(2.5)
        clock.resume(1.0)

        assert clock.seconds_in(5.0) == pytest.approx(2.0)

    def test_what_is_kept_leaves_out_the_paused_parts(self):
        clock = MediaClock()
        clock.begin(10.0)
        clock.pause(12.0)
        clock.resume(1.0)

        assert clock.kept(9.0, 14.0) == [(10.0, 12.0), (13.0, 14.0)]
        assert clock.kept(12.2, 12.8) == []
        assert MediaClock().kept(0.0, 1.0) == []


class TestSilence:
    def test_before_the_first_frame_nothing_is_written(self):
        track = SoundTrack()

        assert track.add(5.0, pcm(10)) == []
        assert track.silence_until(6.0) == []

    def test_a_computer_playing_nothing_is_silence_as_time_passes(self, track):
        assert ms(track.silence_until(10.5)) == [("silence", 500)]
        assert ms(track.silence_until(11.0)) == [("silence", 500)]
        assert track.silence_until(11.0) == []

    def test_sound_that_starts_late_is_put_where_it_was_heard(self, track):
        assert ms(track.add(10.3, pcm(10))) == [("silence", 300), ("sound", 10)]

    def test_a_gap_between_two_sounds_is_silence(self, track):
        track.add(10.0, pcm(10))

        assert ms(track.add(11.0, pcm(10))) == [("silence", 990), ("sound", 10)]

    def test_after_silence_sound_goes_exactly_where_it_was_heard(self, track):
        track.silence_until(10.1)

        assert ms(track.add(10.102, pcm(10))) == [("silence", 2), ("sound", 10)]

    def test_sound_arriving_after_its_place_was_filled_loses_only_that(self, track):
        track.silence_until(10.1)

        assert ms(track.add(10.095, pcm(10))) == [("sound", 5)]

    def test_a_computer_asleep_for_hours_costs_one_number(self, track):
        assert track.silence_until(10.0 + 8 * 3600) == [8 * 3600 * RATE]


class TestDrift:
    def test_timestamps_that_wobble_do_not_cut_the_sound(self, track):
        track.add(10.0, pcm(10))

        assert ms(track.add(10.013, pcm(10))) == [("sound", 10)]
        assert ms(track.add(10.018, pcm(10))) == [("sound", 10)]

    def test_a_device_running_slow_is_brought_back(self, track):
        track.add(10.0, pcm(10))

        assert ms(track.add(10.06, pcm(10))) == [("silence", 50), ("sound", 10)]

    def test_and_one_running_fast_all_the_way(self, track):
        track.add(10.0, pcm(100))

        written = [track.add(10.05 + n / 100, pcm(10)) for n in range(6)]

        assert [ms(chunks) for chunks in written[:5]] == [[]] * 5
        assert ms(written[5]) == [("sound", 10)]

    def test_an_hour_of_drift_ends_where_the_clock_says(self, track):
        # A device 200 parts in a million slow: 0.72 s out by the end.
        total = 0
        for n in range(360_00):
            total += sum(
                chunk if isinstance(chunk, int) else len(chunk) // FRAME_BYTES
                for chunk in track.add(10.0 + n * 0.1 * 1.0002, b"\0" * FRAME_BYTES * 4800)
            )

        assert total / RATE == pytest.approx(3600 * 1.0002, abs=0.1)


class TestPausing:
    def test_what_is_heard_while_paused_is_left_out(self, track):
        track.add(10.0, pcm(10))
        track.pause(10.01)

        assert track.add(10.5, pcm(10)) == []
        assert track.silence_until(11.0) == []

    def test_a_packet_across_the_pause_keeps_the_part_before_it(self, track):
        track.pause(10.004)

        assert ms(track.add(10.0, pcm(10))) == [("sound", 4)]

    def test_and_across_the_resume_the_part_after_it(self, track):
        track.add(10.0, pcm(10))
        track.pause(10.01)
        track.resume(1.0)

        chunks = track.add(11.004, pcm(10))

        assert ms(chunks) == [("sound", pytest.approx(4))]

    def test_sound_goes_on_where_it_was(self, track):
        track.silence_until(12.0)
        track.pause(12.0)
        track.resume(3.0)

        assert ms(track.add(15.25, pcm(10))) == [("silence", 250), ("sound", 10)]

    def test_sound_from_before_the_pause_read_after_it_is_kept(self, track):
        track.pause(10.1)
        track.resume(0.05)

        assert ms(track.add(10.0, pcm(100))) == [("sound", 100)]


class TestTheEnd:
    def test_the_sound_reaches_the_end(self, track):
        track.add(10.0, pcm(10))

        assert ms(track.finish(11.0)) == [("silence", 990)]

    def test_and_stops_there(self, track):
        track.finish(11.0)

        assert track.add(11.0, pcm(10)) == []
        assert track.silence_until(12.0) == []
        assert track.finish(12.0) == []

    def test_one_finished_while_paused_ends_at_the_pause(self, track):
        track.pause(10.5)

        assert ms(track.finish(20.0)) == [("silence", 500)]
