"""Sound handed to the recorder, and a whole recording's sound together."""

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtMultimedia import QAudioFormat
from PySide6.QtWidgets import QApplication

from snipux.platform.base.sound import SoundFormat, SoundLost
from snipux.recording.windows.sound import system_sound
from snipux.recording.windows.sound.convert import FRAME_BYTES, RATE
from snipux.recording.windows.sound.feed import SoundFeed, audio_format
from snipux.recording.windows.sound.system_sound import SystemSound


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


class FakeInput(QObject):
    """A `QAudioBufferInput` that takes `room` buffers at a time."""

    readyToSendAudioBuffer = Signal()

    def __init__(self, room=10**9):
        super().__init__()
        self.room = room
        self.sent = []

    def sendAudioBuffer(self, buffer):
        if self.room <= 0:
            return False
        self.room -= 1
        self.sent.append(bytes(buffer.constData()[:buffer.byteCount()].tobytes()))
        return True

    def frames(self):
        return sum(len(pcm) for pcm in self.sent) // FRAME_BYTES


class FakeListener:
    """Stands where the listening thread would be."""

    def __init__(self):
        self.started = self.stopped = False
        self.deaf_seconds = None
        self.has_heard = True
        self.on_stop = lambda: None

    def start(self):
        self.started = True

    def stop(self, wait_seconds):
        self.stopped = True
        self.on_stop()

    def is_deaf(self):
        return self.deaf_seconds is not None

    def deaf_for(self):
        return self.deaf_seconds or 0.0

    def reason(self):
        return "no output"


class TestFeed:
    def test_the_recorder_is_told_what_it_is_given(self):
        assert (audio_format().sampleRate(), audio_format().channelCount()) == (RATE, 2)
        assert audio_format().sampleFormat() == QAudioFormat.SampleFormat.Float

    def test_sound_goes_in_the_order_it_came(self, qapp):
        taken = FakeInput()
        feed = SoundFeed(taken)

        feed.write([b"a" * 8, b"b" * 8])
        qapp.processEvents()

        assert taken.sent == [b"a" * 8, b"b" * 8]

    def test_a_long_silence_is_sent_a_piece_at_a_time(self):
        taken = FakeInput()
        feed = SoundFeed(taken)

        feed.write([RATE * 3 + 1])
        feed.send()

        assert taken.frames() == RATE * 3 + 1
        assert max(len(pcm) for pcm in taken.sent) <= RATE // 4 * FRAME_BYTES
        assert not any(any(pcm) for pcm in taken.sent)

    def test_a_recorder_with_no_room_is_waited_for_and_nothing_is_lost(self, qapp):
        taken = FakeInput(room=2)
        feed = SoundFeed(taken)
        feed.write([b"a" * 8, b"b" * 8, b"c" * 8, RATE])
        qapp.processEvents()
        assert len(taken.sent) == 2

        taken.room = 100
        taken.readyToSendAudioBuffer.emit()
        qapp.processEvents()

        assert taken.sent[2] == b"c" * 8
        assert taken.frames() == 3 + RATE

    def test_one_that_never_takes_any_holds_no_more_than_a_minute(self):
        taken = FakeInput(room=0)
        feed = SoundFeed(taken)

        for _ in range(7000):
            feed.write([b"x" * 480 * FRAME_BYTES])

        assert sum(isinstance(chunk, bytes) for chunk in feed._waiting) == 6000
        taken.room = 10**9
        feed.send()
        assert taken.frames() == 7000 * 480  # in time all the same

    def test_draining_gives_up(self):
        feed = SoundFeed(FakeInput(room=0))
        feed.write([b"x" * 8])

        assert not feed.drain(0.02)

    def test_and_waits_for_a_recorder_that_is_only_slow(self):
        taken = FakeInput(room=0)
        feed = SoundFeed(taken)
        feed.write([b"x" * 8])
        refusals = []

        def after_a_while(buffer):
            refusals.append(1)
            return len(refusals) > 3

        taken.sendAudioBuffer = after_a_while

        assert feed.drain(5.0)

    def test_nothing_is_sent_once_closed(self, qapp):
        taken = FakeInput()
        feed = SoundFeed(taken)
        feed.close()

        feed.write([b"x" * 8])
        qapp.processEvents()

        assert taken.sent == []


class Recording:
    def __init__(self, room=10**9):
        self.now = 10.0
        self.taken = FakeInput(room)
        self.sound = SystemSound(
            open_source=lambda: None, input_factory=lambda: self.taken,
            clock=lambda: self.now,
        )
        self.listener = self.sound._listener = FakeListener()
        self.sound.start()

    def seconds(self):
        return self.taken.frames() / RATE


class TestAWholeRecording:
    def test_it_is_as_long_as_the_recording(self):
        recording = Recording()
        recording.sound.begin(10.5)
        recording.now = 13.0

        recording.sound.finish()

        assert recording.seconds() == pytest.approx(2.5)
        assert recording.listener.stopped

    def test_less_what_was_paused_out_of_the_picture(self):
        recording = Recording()
        recording.sound.begin(10.0)
        recording.now = 12.0
        recording.sound.pause()
        recording.now = 15.0
        recording.sound.resume(2.9)
        recording.now = 16.0

        recording.sound.finish()

        assert recording.seconds() == pytest.approx(3.1)

    def test_a_picture_that_does_not_say_is_paused_as_long_as_it_took(self):
        recording = Recording()
        recording.sound.begin(10.0)
        recording.now = 12.0
        recording.sound.pause()
        recording.now = 15.0
        recording.sound.resume()
        recording.now = 16.0

        recording.sound.finish()

        assert recording.seconds() == pytest.approx(3.0)

    def test_flushing_hands_over_everything_so_far(self):
        recording = Recording()
        recording.sound.begin(10.0)
        recording.now = 12.0

        recording.sound.flush()

        assert recording.seconds() == pytest.approx(2.0)

    def test_finishing_twice_adds_nothing(self):
        recording = Recording()
        recording.sound.begin(10.0)
        recording.now = 11.0
        recording.sound.finish()
        recording.now = 20.0

        recording.sound.finish()

        assert recording.seconds() == pytest.approx(1.0)

    def test_one_that_never_showed_a_frame_has_no_sound(self):
        recording = Recording()
        recording.now = 11.0

        recording.sound.finish()

        assert recording.taken.sent == []


class TestWarnings:
    def test_sound_that_works_is_not_mentioned(self):
        recording = Recording()
        recording.sound.begin(10.0)
        recording.now = 11.0
        recording.sound.finish()

        assert recording.sound.take_warning() is None

    def test_a_device_changing_over_is_given_a_moment(self):
        recording = Recording()
        recording.listener.deaf_seconds = 1.0

        assert recording.sound.take_warning() is None

    def test_one_that_stays_gone_is_said_once(self):
        recording = Recording()
        recording.listener.deaf_seconds = 3.0

        assert recording.sound.take_warning() == system_sound.SOME_WARNING
        assert recording.sound.take_warning() is None

    def test_one_that_was_never_there_is_said_as_that(self):
        recording = Recording()
        recording.listener.has_heard = False
        recording.listener.deaf_seconds = 3.0

        assert recording.sound.take_warning() == system_sound.NONE_WARNING

    def test_a_recording_too_short_for_the_moment_still_says_so(self):
        recording = Recording()
        recording.listener.has_heard = False
        recording.listener.deaf_seconds = 0.5
        recording.sound.finish()

        assert recording.sound.take_warning() == system_sound.NONE_WARNING

    def test_a_listener_that_got_stuck_is_noticed_at_the_end(self):
        recording = Recording()
        recording.sound.begin(10.0)
        recording.now = 40.0  # and nothing written since
        recording.sound.finish()

        assert recording.sound.take_warning() == system_sound.SOME_WARNING

    def test_so_is_a_recorder_that_would_not_take_the_rest(self, monkeypatch):
        monkeypatch.setattr(system_sound, "_DRAIN_SECONDS", 0.02)
        recording = Recording(room=0)
        recording.sound.begin(10.0)
        recording.now = 11.0
        recording.sound.finish()

        assert recording.sound.take_warning() == system_sound.SOME_WARNING


class TestWithARealListener:
    def test_no_output_device_leaves_a_silent_track_and_says_so(self):
        def nothing():
            raise SoundLost("0x80070490")

        taken = FakeInput()
        sound = SystemSound(open_source=nothing, input_factory=lambda: taken)
        sound.start()
        sound.begin(sound._clock())
        sound.finish()

        assert sound.take_warning() == system_sound.NONE_WARNING
        assert not any(any(pcm) for pcm in taken.sent)

    def test_one_that_works_is_opened_and_closed(self):
        closed = []

        class Source:
            format = SoundFormat(RATE, 2, 32, True)

            def read(self):
                return []

            def moved(self):
                return False

            def close(self):
                closed.append(1)

        sound = SystemSound(open_source=Source, input_factory=FakeInput)
        sound.start()
        deadline = sound._clock() + 5
        while not sound._listener.has_heard and sound._clock() < deadline:
            pass
        sound._listener.stop(5.0)
        sound.finish()

        assert closed == [1]
        assert sound.take_warning() is None
