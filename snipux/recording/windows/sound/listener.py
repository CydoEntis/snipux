"""Hearing the computer, on a thread of its own."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from snipux.platform.base.sound import SoundSource

from .convert import converter
from .track import Chunk, SoundTrack

_POLL_SECONDS = 0.02
# Silence is written this far behind the clock, so sound that is merely on
# its way is never taken for none.
_HOLD_BACK_SECONDS = 0.15
# How often the default output is checked, and a lost one tried again.
_DEVICE_SECONDS = 1.0


class Listener:
    """Opens the output, reads it into the track, and moves with it.

    The thread is a daemon and is never joined for long: opening a device
    can block for as long as its driver likes. Everything the source needs
    is opened, used and closed on it.
    """

    def __init__(
        self,
        open_source: Callable[[], SoundSource],
        track: SoundTrack,
        write: Callable[[list[Chunk]], None],
        clock: Callable[[], float] = time.perf_counter,
    ):
        self._open_source = open_source
        self._track = track
        self._write = write
        self._clock = clock
        self._stopping = threading.Event()
        self._stopped = threading.Event()
        self._source: SoundSource | None = None
        self._convert: Callable[[bytes], bytes] | None = None
        self._next_device_check = 0.0
        self._opened_at = 0.0
        # Whether an output was ever listened to.
        self.has_heard = False
        # When there began to be no output to listen to.
        self._deaf_since: float | None = None
        self._reason = ""

    def start(self) -> None:
        self._deaf_since = self._clock()
        threading.Thread(target=self._run, name="snipux-sound", daemon=True).start()

    def stop(self, wait_seconds: float) -> None:
        """Have it read what is left and finish, waiting no longer than that.
        Nothing it reads later is written."""
        self._stopping.set()
        self._stopped.wait(wait_seconds)
        # Let go of `write` on this thread: it is a Qt object's, and one whose
        # last reference a thread drops is destroyed on that thread.
        self._write = _written_nowhere

    def deaf_for(self) -> float:
        """Seconds there has been no output to listen to."""
        since = self._deaf_since
        return 0.0 if since is None else self._clock() - since

    def is_deaf(self) -> bool:
        return self._deaf_since is not None

    def reason(self) -> str:
        """Why there is no output, for the log."""
        return self._reason

    def _run(self) -> None:
        try:
            self.step()
            while not self._stopping.wait(_POLL_SECONDS):
                self.step()
            self._read()
        finally:
            self._let_go()
            self._stopped.set()

    def step(self) -> None:
        self._mind_device()
        self._read()
        self._write(self._track.silence_until(self._clock() - _HOLD_BACK_SECONDS))

    def _mind_device(self) -> None:
        """Open the output if there is none open, and follow it if it moved."""
        now = self._clock()
        if now < self._next_device_check:
            return
        self._next_device_check = now + _DEVICE_SECONDS
        try:
            if self._source is not None and self._source.moved():
                self._let_go()
            if self._source is None:
                self._opened_at = now
                self._open()
        except Exception as exc:  # noqa: BLE001 - no sound must never end a recording
            self._lose(exc)

    def _open(self) -> None:
        self._source = self._open_source()
        self._convert = converter(self._source.format)

    def _read(self) -> None:
        if self._source is None:
            return
        try:
            for packet in self._source.read():
                data = packet.data
                if data is None:
                    data = bytes(packet.frames * self._source.format.frame_bytes)
                self._write(self._track.add(packet.at, self._convert(data)))
            self._deaf_since = None
            self.has_heard = True
        except Exception as exc:  # noqa: BLE001 - see _mind_device
            self._lose(exc)
            # The default has usually moved already, so it is tried at once
            # -- but an output that only ever fails is not tried all day.
            self._next_device_check = self._opened_at + _DEVICE_SECONDS

    def _lose(self, exc: Exception) -> None:
        self._let_go()
        if self._deaf_since is None:
            self._deaf_since = self._clock()
        self._reason = str(exc)

    def _let_go(self) -> None:
        source, self._source = self._source, None
        if source is not None:
            source.close()


def _written_nowhere(_chunks: list[Chunk]) -> None:
    pass
