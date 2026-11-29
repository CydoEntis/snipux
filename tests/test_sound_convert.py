"""Any device's samples as 48 kHz stereo float."""

import math
from array import array

import pytest

from snipux.platform.base.sound import SoundFormat, SoundLost
from snipux.recording.windows.sound.convert import converter


def floats(data):
    return list(array("f", data))


def stereo(left, right):
    return [value for pair in zip(left, right) for value in pair]


class TestSampleKinds:
    def test_the_usual_mix_is_passed_through_untouched(self):
        data = array("f", [0.1, -0.2, 0.3, -0.4]).tobytes()

        assert converter(SoundFormat(48000, 2, 32, True, 0x3))(data) == data

    @pytest.mark.parametrize("bits, data", [
        (16, array("h", [0x4000, -0x8000]).tobytes()),
        (24, bytes([0, 0, 0x40, 0, 0, 0x80])),
        (32, array("i", [0x40000000, -0x80000000]).tobytes()),
    ])
    def test_whole_numbers_become_fractions(self, bits, data):
        assert floats(converter(SoundFormat(48000, 2, bits, False))(data)) == [0.5, -1.0]

    @pytest.mark.parametrize("bits, is_float", [(8, False), (64, True)])
    def test_what_cannot_be_read_is_refused(self, bits, is_float):
        with pytest.raises(SoundLost):
            converter(SoundFormat(48000, 2, bits, is_float))


class TestChannels:
    def mixed(self, channels, frame, mask=0):
        data = array("f", frame).tobytes()
        return floats(converter(SoundFormat(48000, channels, 32, True, mask))(data))

    def test_mono_is_heard_on_both_sides(self):
        assert self.mixed(1, [0.5, 0.25]) == [0.5, 0.5, 0.25, 0.25]

    def test_stereo_on_a_surround_device_is_as_loud_as_it_was(self):
        assert self.mixed(6, [0.5, 0.25, 0, 0, 0, 0], 0x3F) == [0.5, 0.25]

    def test_the_centre_is_heard_on_both_sides_and_the_backs_on_their_own(self):
        left, right = self.mixed(6, [0, 0, 0.5, 0, 0.25, 0], 0x3F)

        assert left == pytest.approx(0.75 * 0.7071)
        assert right == pytest.approx(0.5 * 0.7071)

    def test_the_subwoofer_is_not_heard(self):
        assert self.mixed(6, [0, 0, 0, 1.0, 0, 0], 0x3F) == [0.0, 0.0]

    def test_sides_count_as_surround_where_the_device_has_those_instead(self):
        # 5.1 with side speakers: FL FR FC LFE SL SR.
        left, right = self.mixed(6, [0, 0, 0, 0, 0.5, 0], 0x60F)

        assert (left, right) == (pytest.approx(0.5 * 0.7071), 0.0)

    def test_a_layout_that_is_not_said_is_the_usual_one(self):
        assert self.mixed(6, [0, 0, 0, 1.0, 0, 0]) == [0.0, 0.0]

    def test_channels_nobody_named_are_left_out(self):
        assert self.mixed(5, [0.5, 0.25, 1, 1, 1]) == [0.5, 0.25]

    def test_too_loud_is_cut_off_rather_than_wrapped_round(self):
        assert self.mixed(6, [1, 1, 1, 0, 0, 0], 0x3F) == [1.0, 1.0]


class TestRates:
    def resampled(self, rate, seconds=0.5, packet=None):
        count = int(rate * seconds)
        tone = [math.sin(2 * math.pi * 440 * n / rate) for n in range(count)]
        data = array("f", stereo(tone, tone)).tobytes()
        convert = converter(SoundFormat(rate, 2, 32, True))
        step = (packet or count) * 8
        return floats(b"".join(
            convert(data[at : at + step]) for at in range(0, len(data), step)
        ))[0::2]

    @pytest.mark.parametrize("rate", [44100, 96000, 32000])
    def test_a_tone_keeps_its_pitch_and_its_length(self, rate):
        made = self.resampled(rate)

        assert len(made) == pytest.approx(24000, abs=2)
        # The first point sits on the first sample, at time nothing.
        for n, value in enumerate(made[:20000]):
            assert value == pytest.approx(
                math.sin(2 * math.pi * 440 * n / 48000), abs=0.02
            )

    @pytest.mark.parametrize("rate", [44100, 96000])
    def test_packets_join_without_a_seam(self, rate):
        whole, pieces = self.resampled(rate), self.resampled(rate, packet=rate // 100)

        assert len(pieces) == pytest.approx(len(whole), abs=1)
        assert pieces[:20000] == pytest.approx(whole[:20000], abs=1e-4)
