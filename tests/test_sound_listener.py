"""Following the computer's output from device to device."""

import threading

import pytest

from snipux.platform.base.sound import SoundFormat, SoundLost, SoundPacket
from snipux.recording.windows.sound.convert import FRAME_BYTES, RATE
from snipux.recording.windows.sound.listener import Listener
from snipux.recording.windows.sound.track import SoundTrack

TEN_MS = RATE // 100
STEREO = SoundFormat(RATE, 2, 32, True)


class FakeSource:
    def __init__(self, *reads, made_in=STEREO):
        self.format = made_in
        self.reads = list(reads)
        self.has_moved = False
        self.closed = 0

    def read(self):
        found = self.reads.pop(0) if self.reads else []
        if isinstance(found, Exception):
            raise found
        return found

    def moved(self):
        if isinstance(self.has_moved, Exception):
            raise self.has_moved
        return self.has_moved

    def close(self):
        self.closed += 1


class Machine:
    """A clock, the devices that will be found, and what got written."""

    def __init__(self, *outputs):
        self.now = 10.0
        self.outputs = list(outputs)
        self.opened = 0
        self.written = []
        self.track = SoundTrack()
        self.track.begin(10.0)
        self.listener = Listener(
            self._open, self.track, self.written.extend, clock=lambda: self.now
        )
        self.listener._deaf_since = self.now

    def _open(self):
        self.opened += 1
        found = self.outputs.pop(0) if self.outputs else SoundLost("no output")
        if isinstance(found, Exception):
            raise found
        return found

    def step(self, seconds=0.02, times=1):
        for _ in range(times):
            self.now += seconds
            self.listener.step()

    def sounds(self):
        return [chunk for chunk in self.written if isinstance(chunk, bytes)]

    def frames(self):
        return sum(
            chunk if isinstance(chunk, int) else len(chunk) // FRAME_BYTES
            for chunk in self.written
        )


def packet(at, mark=b"\x01"):
    return SoundPacket(at, TEN_MS, mark * (TEN_MS * FRAME_BYTES))


class TestHearing:
    def test_what_is_played_is_written(self):
        machine = Machine(FakeSource([packet(10.0), packet(10.01)]))

        machine.step()

        assert machine.sounds() == [packet(0).data] * 2
        assert not machine.listener.is_deaf()

    def test_a_device_in_another_format_is_converted(self):
        mono = SoundFormat(RATE, 1, 16, False)
        machine = Machine(FakeSource(
            [SoundPacket(10.0, TEN_MS, b"\x00\x40" * TEN_MS)], made_in=mono
        ))

        machine.step()

        assert len(machine.sounds()[0]) == TEN_MS * FRAME_BYTES

    def test_a_packet_of_silence_is_written_as_silence(self):
        machine = Machine(FakeSource([SoundPacket(10.0, TEN_MS, None)]))

        machine.step()

        assert machine.sounds() == [bytes(TEN_MS * FRAME_BYTES)]

    def test_nothing_playing_is_filled_in_a_little_behind_the_clock(self):
        machine = Machine(FakeSource())

        machine.step(0.02, times=50)

        assert machine.frames() / RATE == pytest.approx(1.0 - 0.15)
        assert not machine.listener.is_deaf()


class TestDevices:
    def test_the_sound_moving_to_another_device_is_followed(self):
        speakers, headphones = FakeSource(), FakeSource([packet(11.1)])
        machine = Machine(speakers, headphones)
        machine.step()
        speakers.has_moved = True

        machine.step(1.1)

        assert speakers.closed == 1
        assert len(machine.sounds()) == 1

    def test_the_device_is_not_asked_about_on_every_read(self):
        speakers = FakeSource()
        machine = Machine(speakers, FakeSource())
        machine.step()
        speakers.has_moved = True

        machine.step(0.02, times=10)

        assert machine.opened == 1

    def test_one_unplugged_is_replaced_by_the_new_default(self):
        speakers = FakeSource(*[[]] * 100, SoundLost("0x88890004"))
        machine = Machine(speakers, FakeSource(*[[]] * 1, [packet(12.1)]))

        machine.step(0.02, times=104)

        assert speakers.closed == 1 and machine.opened == 2
        assert not machine.listener.is_deaf()
        assert len(machine.sounds()) == 1

    def test_with_nothing_to_replace_it_the_recording_goes_on_silent(self):
        machine = Machine(FakeSource([packet(10.0)], SoundLost("gone")))

        machine.step(0.02, times=250)

        assert machine.frames() / RATE == pytest.approx(5.0 - 0.15)
        assert machine.listener.is_deaf()
        assert machine.listener.deaf_for() == pytest.approx(5.0, abs=0.1)
        assert machine.listener.reason() == "no output"

    def test_and_the_output_is_tried_again_now_and_then(self):
        machine = Machine(*[SoundLost("not yet")] * 3, FakeSource([packet(13.1)]))

        machine.step(0.02, times=200)

        assert machine.opened == 4
        assert machine.listener.has_heard and not machine.listener.is_deaf()

    def test_a_device_that_opens_but_never_reads_is_deaf_and_not_hammered(self):
        machine = Machine(*[FakeSource(SoundLost("broken")) for _ in range(50)])

        machine.step(0.02, times=150)

        assert machine.opened <= 4
        assert machine.listener.deaf_for() > 2.5
        assert not machine.listener.has_heard

    def test_sound_that_cannot_be_made_sense_of_is_not_heard(self):
        half_a_frame = SoundPacket(10.0, 1, b"\x01\x02\x03")
        machine = Machine(*[FakeSource([half_a_frame]) for _ in range(50)])

        machine.step(0.02, times=150)

        assert machine.listener.deaf_for() > 2.5
        assert not machine.listener.has_heard

    @pytest.mark.parametrize("failure", [OSError("access violation"), ValueError("a bug")])
    def test_no_failure_of_any_kind_ends_the_listening(self, failure):
        machine = Machine(FakeSource(failure), FakeSource([packet(11.1)]))

        machine.step(0.02, times=80)

        assert len(machine.sounds()) == 1

    def test_a_device_whose_format_cannot_be_read_is_let_go_of(self):
        odd = FakeSource(made_in=SoundFormat(RATE, 2, 8, False))
        machine = Machine(odd)

        machine.step()

        assert odd.closed == 1 and machine.listener.is_deaf()


class TestTheThread:
    def test_everything_about_the_device_happens_on_it(self):
        threads = set()

        class Watched(FakeSource):
            def read(self):
                threads.add(threading.current_thread().name)
                return []

            def close(self):
                threads.add(threading.current_thread().name)

        listener = Listener(Watched, SoundTrack(), lambda chunks: None)
        listener.start()
        listener.stop(5.0)

        assert threads == {"snipux-sound"}

    def test_a_device_that_will_not_open_does_not_hold_up_the_end(self):
        blocked = threading.Event()
        listener = Listener(
            lambda: blocked.wait(30) and FakeSource(), SoundTrack(), lambda chunks: None
        )
        listener.start()
        try:
            listener.stop(0.01)  # returns
        finally:
            blocked.set()

    def test_what_arrived_before_the_end_is_read(self):
        source = FakeSource()
        written = []
        track = SoundTrack()
        track.begin(0.0)
        listener = Listener(lambda: source, track, written.extend, clock=lambda: 0.1)
        listener._source, listener._convert = source, lambda data: data
        source.reads = [[], [packet(0.0)]]
        listener._stopping.set()

        listener._run()

        assert written == [packet(0.0).data]
        assert source.closed == 1
