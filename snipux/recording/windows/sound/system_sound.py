"""The computer's own sound, as a pipeline records it."""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtMultimedia import QAudioBufferInput

from snipux import platform
from snipux.i18n import tr
from snipux.platform.base.sound import SoundSource

from .convert import RATE
from .feed import SoundFeed, audio_format
from .listener import Listener
from .track import SoundTrack

NONE_WARNING = tr("The computer's sound could not be recorded. The video is not affected.")
SOME_WARNING = tr(
    "Some of the computer's sound could not be recorded. The video is not affected."
)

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


class SystemSound:
    """Built, started, paused and finished on the window's thread.

    Nothing here raises for sound's sake: a recording goes on without it,
    and `take_warning` says so.
    """

    def __init__(
        self,
        open_source: Callable[[], SoundSource] = _default_output,
        input_factory: Callable = _buffer_input,
        clock: Callable[[], float] = time.perf_counter,
    ):
        self.buffer_input = input_factory()
        self._clock = clock
        self._track = SoundTrack()
        self._feed = SoundFeed(self.buffer_input)
        self._listener = Listener(open_source, self._track, self._feed.write, clock)
        self._paused_at: float | None = None
        self._finished = False
        self._warned = False
        self._cut_short = False

    def start(self) -> None:
        self._listener.start()

    def begin(self, at: float) -> None:
        """The first frame of the recording was at `at`, on `clock`. Called
        from whichever thread saw it."""
        self._track.begin(at)

    def pause(self) -> None:
        self._paused_at = self._clock()
        self._track.pause(self._paused_at)

    def resume(self, seconds_out: float | None = None) -> None:
        """Go on, with `seconds_out` left out of the picture -- as long as
        the pause lasted, if the picture does not say."""
        if self._paused_at is None:
            return
        if seconds_out is None:
            seconds_out = self._clock() - self._paused_at
        self._paused_at = None
        self._track.resume(seconds_out)

    def flush(self) -> None:
        """Everything up to now, handed over: what comes after is lost to a
        recorder that is about to be paused."""
        self._feed.write(self._track.silence_until(self._clock()))
        self._feed.drain(_LISTENER_SECONDS)

    def finish(self) -> None:
        """Stop listening and hand over the rest. Before the recorder stops."""
        if self._finished:
            return
        self._finished = True
        ended = self._clock()
        self._listener.stop(_LISTENER_SECONDS)
        rest = self._track.finish(ended)
        self._cut_short = sum(rest) > _GRACE_SECONDS * RATE
        self._feed.write(rest)
        if not self._feed.drain(_DRAIN_SECONDS):
            self._cut_short = True
        self._feed.close()

    def take_warning(self) -> str | None:
        """What the user should know about the sound, once."""
        grace = 0.0 if self._finished else _GRACE_SECONDS
        gone = self._listener.is_deaf() and self._listener.deaf_for() >= grace
        if self._warned or not (gone or self._cut_short):
            return None
        self._warned = True
        if self._listener.reason():
            print(f"Note: the computer's sound: {self._listener.reason()}")
        return SOME_WARNING if self._listener.has_heard else NONE_WARNING
