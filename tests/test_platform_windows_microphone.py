"""A microphone heard through WASAPI, for a recording that mixes it with the
computer's sound itself."""

import pytest

from snipux.platform.base.sound import SoundFormat, SoundLost
from snipux.platform.windows import microphone_sound

from wasapi_support import ENUMERATOR, machine  # noqa: F401 - a fixture

STEREO_FLOAT = SoundFormat(48000, 2, 32, True, 0x3)


@pytest.fixture
def microphones(machine):
    machine.flow = 1  # eCapture
    machine.named = {"{0.0.1.00000000}.{usb}"}
    return machine


class TestOpening:
    def test_the_default_input_is_opened_without_the_loopback_flag(self, microphones):
        source = microphone_sound.MicrophoneSource()

        assert source.format == STEREO_FLOAT
        assert microphones.initialized == [(0, STEREO_FLOAT)]
        assert "GetDefaultAudioEndpoint" in microphones.calls

    def test_one_asked_for_by_name_is_looked_up_by_it(self, microphones):
        microphone_sound.MicrophoneSource("{0.0.1.00000000}.{usb}")

        assert "GetDevice" in microphones.calls
        assert "GetDefaultAudioEndpoint" not in microphones.calls

    def test_one_that_is_not_there_is_lost_sound(self, microphones):
        with pytest.raises(SoundLost, match="find the microphone"):
            microphone_sound.MicrophoneSource("{0.0.1.00000000}.{gone}")

        assert microphones.com[-1] == ("uninit",)

    def test_get_device_is_where_the_headers_put_it(self):
        assert microphone_sound._ENUMERATOR_GET_DEVICE == ENUMERATOR.index("GetDevice")


class TestMoving:
    def test_the_default_follows_the_default(self, microphones):
        source = microphone_sound.MicrophoneSource()
        microphones.device_name = "headset"

        assert source.moved()

    def test_one_chosen_by_name_stays(self, microphones):
        source = microphone_sound.MicrophoneSource("{0.0.1.00000000}.{usb}")
        microphones.device_name = "headset"

        assert not source.moved()

    def test_reading_is_loopbacks_own(self, microphones):
        source = microphone_sound.MicrophoneSource()
        microphones.packets = [(1, b"abcdefgh", 0, 40_000_000)]

        (packet,) = source.read()

        assert packet.data == b"abcdefgh"

