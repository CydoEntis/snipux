"""The computer's sound and the microphone, mixed for the recorder on
Windows and each written alone beside it."""

import struct
from array import array
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from snipux.platform.base.sound import SoundFormat
from snipux.recording import AUDIO_MIC, AUDIO_SYSTEM, lost_sound
from snipux.recording.windows.sound.convert import RATE
from snipux.recording.windows.sound.mix import Mixer
from snipux.recording.windows.sound.system_sound import SystemSound
from snipux.recording.windows.sound.wave_file import WaveFile

from sound_support import FakeInput, FakeListener


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def pcm(*values: float) -> bytes:
    """Frames of `values`, each the same on both sides."""
    return array("f", [value for value in values for _side in (0, 1)]).tobytes()


def samples(chunks) -> list:
    """What `chunks` sound like, a frame at a time: a side's sample each."""
    heard = []
    for chunk in chunks:
        if isinstance(chunk, int):
            heard += [0.0] * chunk
        else:
            heard += list(array("f", chunk))[0::2]
    return heard


class Written(list):
    def __call__(self, chunks):
        self.extend(chunks)


class TestMixing:
    def test_the_two_are_added_frame_for_frame(self):
        written = Written()
        mixer = Mixer(2, written)

        mixer.add(0, [pcm(0.25, 0.5)])
        mixer.add(1, [pcm(0.125, -0.5)])

        assert samples(written) == [0.375, 0.0]

    def test_silence_with_silence_stays_a_number(self):
        written = Written()
        mixer = Mixer(2, written)

        mixer.add(0, [RATE * 3600])
        mixer.add(1, [RATE * 3600])

        assert written == [RATE * 3600]

    def test_one_heard_against_silence_is_passed_on_untouched(self):
        written = Written()
        mixer = Mixer(2, written)
        voice = pcm(0.1, 0.2, 0.3)

        mixer.add(0, [3])
        mixer.add(1, [voice])

        assert written == [voice]

    def test_what_one_has_waits_for_the_other(self):
        written = Written()
        mixer = Mixer(2, written)

        mixer.add(0, [pcm(0.5, 0.5, 0.5, 0.5)])
        assert written == []
        mixer.add(1, [pcm(0.25), 2])

        assert samples(written) == [0.75, 0.5, 0.5]
        mixer.add(1, [pcm(0.25, 0.25)])
        assert samples(written) == [0.75, 0.5, 0.5, 0.75]

    def test_too_loud_is_held_at_full_scale(self):
        written = Written()
        mixer = Mixer(2, written)

        mixer.add(0, [pcm(0.75, -0.75)])
        mixer.add(1, [pcm(0.75, -0.75)])

        assert samples(written) == [1.0, -1.0]

    def test_the_end_of_one_that_stopped_short_is_silence(self):
        written = Written()
        mixer = Mixer(2, written)
        mixer.add(0, [pcm(0.5, 0.5, 0.5)])
        mixer.add(1, [pcm(0.25)])

        mixer.finish()

        assert samples(written) == [0.75, 0.5, 0.5]

    def test_one_sound_alone_goes_straight_through(self):
        written = Written()
        mixer = Mixer(1, written)

        mixer.add(0, [pcm(0.5), 10])

        assert written == [pcm(0.5), 10]


class TestEachAlone:
    def test_each_file_has_its_own_sound_frame_for_frame_with_the_mix(self, tmp_path):
        apart = [WaveFile(str(tmp_path / "system.wav")), WaveFile(str(tmp_path / "mic.wav"))]
        mixer = Mixer(2, Written(), apart)

        mixer.add(0, [pcm(0.5, 0.5), 1])
        mixer.add(1, [2, pcm(0.25)])
        mixer.finish()

        assert all(wave.whole for wave in apart)
        assert read_wave(tmp_path / "system.wav") == [0.5, 0.5, 0.0]
        assert read_wave(tmp_path / "mic.wav") == [0.0, 0.0, 0.25]


def read_wave(path) -> list:
    data = path.read_bytes()
    riff, size, wave, fmt, fmt_size, kind, channels, rate, _rate, block, bits, tag, length = (
        struct.unpack("<4sI4s4sIHHIIHH4sI", data[:44])
    )
    assert (riff, wave, fmt, tag) == (b"RIFF", b"WAVE", b"fmt ", b"data")
    assert (kind, channels, rate, block, bits) == (3, 2, RATE, 8, 32)
    assert size == len(data) - 8 and length == len(data) - 44
    return list(array("f", data[44:]))[0::2]


class TestAWaveFile:
    def test_a_long_silence_is_written_as_silence(self, tmp_path):
        wave = WaveFile(str(tmp_path / "quiet.wav"))

        wave.write(RATE * 2 + 1)
        wave.close()

        assert read_wave(tmp_path / "quiet.wav") == [0.0] * (RATE * 2 + 1)

    def test_one_never_written_to_is_still_a_file_with_nothing_in_it(self, tmp_path):
        wave = WaveFile(str(tmp_path / "empty.wav"))

        wave.close()

        assert read_wave(tmp_path / "empty.wav") == []
        assert wave.whole

    def test_nothing_is_made_until_there_is_sound(self, tmp_path):
        WaveFile(str(tmp_path / "never.wav"))

        assert list(tmp_path.iterdir()) == []

    def test_one_that_cannot_be_written_is_not_whole_and_raises_nothing(self, tmp_path):
        wave = WaveFile(str(tmp_path / "no such folder" / "x.wav"))

        wave.write(pcm(0.5))
        wave.close()

        assert not wave.whole


class BothRecording:
    def __init__(self, tmp_path):
        self.now = 10.0
        self.taken = FakeInput()
        self.paths = (str(tmp_path / "system.wav"), str(tmp_path / "mic.wav"))
        self.sound = SystemSound(
            open_source=lambda: None, input_factory=lambda: self.taken,
            clock=lambda: self.now, open_microphone=lambda: None, apart=self.paths,
        )
        self.system, self.mic = (FakeListener(), FakeListener())
        self.sound._heard[0].listener, self.sound._heard[1].listener = self.system, self.mic
        self.sound.start()

    def seconds(self):
        return self.taken.frames() / RATE


class TestARecordingWithBoth:
    def test_both_are_listened_to(self, tmp_path):
        recording = BothRecording(tmp_path)

        assert recording.system.started and recording.mic.started

    def test_the_mix_and_each_sound_are_as_long_as_the_recording(self, tmp_path):
        recording = BothRecording(tmp_path)
        recording.sound.begin(10.5)
        recording.now = 12.0
        recording.sound.pause()
        recording.now = 13.0
        recording.sound.resume(1.0)
        recording.now = 13.5

        recording.sound.finish()

        assert recording.seconds() == pytest.approx(2.0)
        for path in recording.paths:
            assert len(read_wave(Path(path))) == round(2.0 * RATE)
        assert all(wave.whole for wave in recording.sound.apart)
        assert recording.system.stopped and recording.mic.stopped

    def test_a_microphone_that_was_never_there_is_said_as_that(self, tmp_path):
        recording = BothRecording(tmp_path)
        recording.mic.has_heard = False
        recording.mic.deaf_seconds = 3.0

        assert recording.sound.take_warning() == lost_sound.none_of(AUDIO_MIC)
        assert recording.sound.take_warning() is None

    def test_the_computers_sound_lost_is_said_as_that(self, tmp_path):
        recording = BothRecording(tmp_path)
        recording.system.deaf_seconds = 3.0

        assert recording.sound.take_warning() == lost_sound.some_of(AUDIO_SYSTEM)


class TestWithRealListeners:
    def test_two_quiet_devices_leave_a_silent_mix_and_two_silent_files(self, tmp_path):
        class Quiet:
            format = SoundFormat(RATE, 2, 32, True)

            def read(self):
                return []

            def moved(self):
                return False

            def close(self):
                pass

        paths = (str(tmp_path / "system.wav"), str(tmp_path / "mic.wav"))
        taken = FakeInput()
        sound = SystemSound(
            open_source=Quiet, input_factory=lambda: taken, open_microphone=Quiet, apart=paths,
        )
        sound.start()
        sound.begin(sound._clock())
        sound.finish()

        lengths = {len(read_wave(Path(path))) for path in paths}
        assert lengths == {taken.frames()}
        assert not any(any(chunk) for chunk in taken.sent)
