"""The computer's own sound, as a pipeline records it -- with the microphone
mixed in, where both are recorded."""

from __future__ import annotations

import time
from collections.abc import Callable
from functools import partial

from PySide6.QtMultimedia import QAudioBufferInput

from snipux import platform
from snipux.platform.base.sound import SoundSource

from ... import lost_sound
from ...options import AUDIO_MIC, AUDIO_SYSTEM
from .convert import RATE
from .feed import SoundFeed, audio_format
from .listener import Listener
from .mix import Mixer
from .track import SoundTrack
from .wave_file import WaveFeed, WaveFile

# An output with no device behind it is given this long to come back before
# anything is said, and a listener this far behind is as good as deaf.
_GRACE_SECONDS = 2.5
# How long the end waits for the last packets, and for a recorder that is
# slow to take them.
_LISTENER_SECONDS = 0.25
_DRAIN_SECONDS = 2.0


def _default_output() -> SoundSource:
    return platform.current.open_computer_sound()


def _buffer_input() -> QAudioBufferInput:
    return QAudioBufferInput(audio_format())


def _writer(where):
    return WaveFile(where) if isinstance(where, str) else where


class _Heard:
    """One device listened to, laid out in the recording's time. `source`
    is which ("system" or "mic"), for what is said when it is lost."""

    def __init__(self, source: str, open_source, write, clock):
        self.source = source
        self.track = SoundTrack()
        self.listener = Listener(open_source, self.track, write, clock)
        self.cut_short = False

    def problem(self, grace: float) -> str | None:
        """What to say of it, or None while it is fine."""
        listener = self.listener
        gone = listener.is_deaf() and listener.deaf_for() >= grace
        if not (gone or self.cut_short):
            return None
        if listener.reason():
            print(f"Note: the {self.source} sound: {listener.reason()}")
        if listener.has_heard:
            return lost_sound.some_of(self.source)
        return lost_sound.none_of(self.source)


class SystemSound:
    """Built, started, paused and finished on the window's thread.

    Given `open_microphone`, the microphone too: each is listened to on a
    thread of its own and the two are mixed (`Mixer`), since the recorder
    takes one sound; `apart` is where each is written alone besides, the
    computer's first, for the editor to take them apart (`windows/apart.py`).

    Given `mix_into` -- something with `write`, `close` and `whole`, as a
    `WaveFile` has -- the sound goes there rather than to Qt's recorder:
    the fast recorder (`windows/fast/`) puts it in the video afterwards.
    `source` is what the first device is, for what is said when it is lost.
    `apart` may be paths or such writers.

    Nothing here raises for sound's sake: a recording goes on without it,
    and `take_warning` says so.
    """

    def __init__(
        self,
        open_source: Callable[[], SoundSource] = _default_output,
        input_factory: Callable = _buffer_input,
        clock: Callable[[], float] = time.perf_counter,
        *,
        open_microphone: Callable[[], SoundSource] | None = None,
        apart: tuple | None = None,
        mix_into=None,
        source: str = AUDIO_SYSTEM,
    ):
        self.buffer_input = input_factory() if mix_into is None else None
        self._clock = clock
        self._feed = SoundFeed(self.buffer_input) if mix_into is None else WaveFeed(mix_into)
        opens = [(source, open_source)]
        if open_microphone is not None:
            opens.append((AUDIO_MIC, open_microphone))
        self.apart = [_writer(each) for each in apart] if apart else []
        self._mixer = Mixer(len(opens), self._feed.write, self.apart)
        self._heard = [
            _Heard(source, opened, partial(self._mixer.add, index), clock)
            for index, (source, opened) in enumerate(opens)
        ]
        self._paused_at: float | None = None
        self._finished = False
        self._warned = False

    def start(self) -> None:
        for heard in self._heard:
            heard.listener.start()

    def begin(self, at: float) -> None:
        """The first frame of the recording was at `at`, on `clock`. Called
        from whichever thread saw it."""
        for heard in self._heard:
            heard.track.begin(at)

    def pause(self) -> None:
        self._paused_at = self._clock()
        for heard in self._heard:
            heard.track.pause(self._paused_at)

    def resume(self, seconds_out: float | None = None) -> None:
        """Go on, with `seconds_out` left out of the picture -- as long as
        the pause lasted, if the picture does not say."""
        if self._paused_at is None:
            return
        if seconds_out is None:
            seconds_out = self._clock() - self._paused_at
        self._paused_at = None
        for heard in self._heard:
            heard.track.resume(seconds_out)

    def flush(self) -> None:
        """Everything up to now, handed over: what comes after is lost to a
        recorder that is about to be paused."""
        now = self._clock()
        for index, heard in enumerate(self._heard):
            self._mixer.add(index, heard.track.silence_until(now))
        self._feed.drain(_LISTENER_SECONDS)

    def finish(self) -> None:
        """Stop listening and hand over the rest. Before the recorder stops."""
        if self._finished:
            return
        self._finished = True
        ended = self._clock()
        for heard in self._heard:
            heard.listener.stop(_LISTENER_SECONDS)
        for index, heard in enumerate(self._heard):
            rest = heard.track.finish(ended)
            heard.cut_short = sum(rest) > _GRACE_SECONDS * RATE
            self._mixer.add(index, rest)
        self._mixer.finish()
        if not self._feed.drain(_DRAIN_SECONDS):
            for heard in self._heard:
                heard.cut_short = True
        self._feed.close()

    def take_warning(self) -> str | None:
        """What the user should know about the sound, once."""
        if self._warned:
            return None
        grace = 0.0 if self._finished else _GRACE_SECONDS
        for heard in self._heard:
            problem = heard.problem(grace)
            if problem is not None:
                self._warned = True
                return problem
        return None
