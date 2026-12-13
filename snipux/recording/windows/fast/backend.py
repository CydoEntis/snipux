"""The fast Windows recorder: snipux's ffmpeg grabbing the screen with
Desktop Duplication and encoding it on the graphics card, nothing passing
through Python but the sound.

Tried before the Qt recorder, and only where ffmpeg is there and one of the
card's encoders really works (`probe.py`); anywhere else -- or when it fails
to start -- the registry goes on to the Qt recorder, which is unchanged.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QRectF

from snipux import ffmpeg, platform

from ... import lost_sound
from ..sound.wave_file import WaveFile
from ...backend import RecordingBackend, RecordingPartsError
from ...frame_rate import frame_rate_for
from . import mux, probe
from .area import Area, locate
from .command import Grab
from .sound import sound_for
from .take import Take

# How long a recording waits for the probe the app started at login.
_PROBE_SECONDS = 20.0


def _locate(rect: QRectF | None) -> Area:
    from snipux.capture import win32_screens
    from snipux.platform.windows import dxgi_outputs

    return locate(rect, dxgi_outputs.outputs(), win32_screens.monitor_map())


class FastWindowsRecorder(RecordingBackend):
    can_pause = True
    mixes_sound = True
    records_whole_desktop = False
    # A child process, files and sound threads: no Qt object to tie it to
    # the window's thread. Joining the pieces and putting the sound in can
    # take seconds, which the window need not wait out.
    stops_off_thread = True

    def __init__(self, *, popen=subprocess.Popen, run=subprocess.run, which=shutil.which,
                 find_area=_locate, clock=time.perf_counter, system_sound=None):
        self._popen = popen
        self._run = run
        self._which = which
        self._find_area = find_area
        self._clock = clock
        self._system_sound = system_sound
        self._take: Take | None = None
        self._path: str | None = None
        self._tracks: list = []
        self._binary = ""
        self._warning: str | None = None

    def name(self) -> str:
        return "ffmpeg-ddagrab"

    def is_available(self) -> bool:
        """Never waits: before the probe has answered, an ffmpeg -- the one
        this download carries, or one on the PATH -- is enough, and
        `start()` waits for the answer."""
        if not platform.is_windows():
            return False
        found = probe.result()
        if found is None:
            probe.start()
            return ffmpeg.find_binary(self._which) is not None
        return found.usable

    def unavailable_reason(self) -> str | None:
        if self.is_available():
            return None
        if not platform.is_windows():
            return "ffmpeg-ddagrab records on Windows only"
        return "no ffmpeg with a working graphics card encoder"

    def start(self, rect: QRectF | None, path: str) -> str:
        probe.start()
        found = probe.result(_PROBE_SECONDS)
        if found is None or not found.usable:
            raise RuntimeError("no ffmpeg with a working graphics card encoder")
        grab = Grab(
            self._find_area(rect),
            frame_rate_for(self.options.frame_rate, rect),
            self.options.draw_cursor,
        )
        sound, self._tracks = self._sound(path)
        take = Take(found.binary, found.encoders, grab, path, sound,
                    popen=self._popen, clock=self._clock)
        if sound is not None:
            sound.start()
        try:
            take.start_piece()
        except Exception:
            self._end_sound(sound)
            self._drop_tracks()
            raise
        self._take, self._path, self._binary = take, path, found.binary
        self._warning = None
        return path

    def _sound(self, path: str):
        kwargs = {} if self._system_sound is None else {"system_sound": self._system_sound}
        return sound_for(
            self.audio_source, self.options.microphone,
            lambda name: WaveFile(f"{path}.{name}.wav"), **kwargs,
        )

    def is_running(self) -> bool:
        return self._take is None or self._take.is_running

    def pause(self) -> bool:
        if self._take is None:
            return False
        self._take.end_piece()
        return True

    def resume(self) -> None:
        if self._take is not None:
            self._take.start_piece()

    def take_warning(self) -> str | None:
        warning, self._warning = self._warning, None
        if warning is not None or self._take is None or self._take.sound is None:
            return warning
        return self._take.sound.take_warning()

    def stop(self) -> None:
        take, path = self._take, self._path
        if take is None:
            return
        take.end_piece()
        self._end_sound(take.sound)
        try:
            self._finish(take, Path(path))
        finally:
            self._drop_tracks()
            self._take = None

    def discard(self) -> None:
        take = self._take
        self._take = None
        if take is None:
            return
        take.abandon()
        self._end_sound(take.sound)
        self._drop_tracks()

    def _finish(self, take: Take, output: Path) -> None:
        if not take.pieces:
            raise RuntimeError("ffmpeg-ddagrab: " + ("; ".join(take.problems) or "no video"))
        sounds = self._sound_entries(take)
        if not sounds and len(take.pieces) == 1:
            os.replace(take.pieces[0].path, output)
            return
        video = [piece.path for piece in take.pieces]
        failed = mux.join(self._binary, video, sounds, output, run=self._run)
        if failed and sounds:
            print(f"Note: could not put the sound in {output}: {failed}")
            self._warning = lost_sound.not_added()
            failed = mux.join(self._binary, video, [], output, run=self._run)
        if failed:
            raise RecordingPartsError(f"ffmpeg-ddagrab: {failed}", [str(p) for p in video])
        for piece in take.pieces:
            piece.path.unlink(missing_ok=True)

    def _sound_entries(self, take: Take) -> list[list]:
        """Each whole track, as the stretches of it that go with the video:
        none if the mix is not whole, the mix alone if one apart is not."""
        tracks = self._tracks
        if tracks and not tracks[0].whole:
            self._warning, tracks = lost_sound.not_added(), []
        elif not all(track.whole for track in tracks):
            self._warning, tracks = lost_sound.not_apart(), tracks[:1]
        kept = mux.kept_sound(take.pieces)
        return [[(track.path, start, end) for start, end in kept] for track in tracks]

    @staticmethod
    def _end_sound(sound) -> None:
        if sound is not None:
            sound.finish()

    def _drop_tracks(self) -> None:
        for track in self._tracks:
            Path(track.path).unlink(missing_ok=True)
        self._tracks = []
