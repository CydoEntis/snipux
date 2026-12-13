"""One fast recording in progress: its pieces of video, one ffmpeg each, and
the sound heard across all of them.

A pause ends the piece -- ffmpeg is told `q` and finishes its file -- and a
resume starts the next, the way Linux pauses GNOME's screencast (pieces,
joined on stop). ffmpeg has no pause of its own to ask for.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from .command import Grab, record_command
from .encoders import Encoder
from .mux import Piece
from .process import FfmpegRun

# How long a piece's ffmpeg has to start writing video before the next
# encoder is tried; and to finish its file once told to stop.
START_SECONDS = 10.0
STOP_SECONDS = 20.0


def first_that_writes(encoders: list[Encoder], make_run, clean_up) -> FfmpegRun:
    """The run of the first of `encoders` whose ffmpeg starts writing video.
    One that does not is dropped from `encoders`, for the rest of the
    recording, after `clean_up()` has removed what it left; raises with
    every failure when none does."""
    failures = []
    for encoder in list(encoders):
        run = make_run(encoder)
        try:
            run.start()
            run.wait_until_writing(START_SECONDS)
        except (OSError, RuntimeError) as exc:
            run.kill()
            run.forget_files()
            clean_up()
            encoders.remove(encoder)
            failures.append(f"{encoder.codec}: {exc}")
            continue
        return run
    raise RuntimeError("; ".join(failures) or "no graphics card encoder works")


class Take:
    """`encoders` are tried in order for the first piece; the one that works
    records the rest. `sound` is a `SystemSound` writing to files, or None.
    `popen` and `clock` are the tests' to swap."""

    def __init__(self, binary: str, encoders: tuple[Encoder, ...], grab: Grab, path: str,
                 sound=None, *, popen=subprocess.Popen, clock=time.perf_counter):
        self._binary = binary
        self._encoders = list(encoders)
        self._grab = grab
        self._path = path
        self.sound = sound
        self._popen = popen
        self._clock = clock
        self.pieces: list[Piece] = []
        self.problems: list[str] = []
        self._current: tuple[FfmpegRun, Path, float] | None = None
        self._began = False

    @property
    def is_running(self) -> bool:
        return self._current is None or self._current[0].is_running()

    def start_piece(self) -> None:
        """The next piece, or raise with every encoder's failure."""
        path = Path(f"{self._path}.piece{len(self.pieces) + 1}.mp4")
        began = self._clock()
        self._sound_goes_on(began)
        run = first_that_writes(
            self._encoders, lambda encoder: self._run(encoder, path),
            lambda: path.unlink(missing_ok=True),
        )
        self._current = (run, path, began)

    def end_piece(self) -> None:
        """Stop the piece in progress, with its file finished."""
        if self._current is None:
            return
        run, path, began = self._current
        self._current = None
        ended = self._clock()
        if self.sound is not None:
            self.sound.pause()
        finished = run.stop(STOP_SECONDS)
        written = run.seconds_written()
        if not finished or written is None:
            self.problems.append(run.said() or "ffmpeg did not finish the video")
        run.forget_files()
        if written is not None and path.is_file():
            # `out_time` is where the last frame starts; it lasts one more.
            video = written + 1 / self._grab.frame_rate
            self.pieces.append(Piece(path, ended - began, video))

    def abandon(self) -> None:
        """Stop without keeping anything: every piece and file goes."""
        if self._current is not None:
            run, path, _began = self._current
            self._current = None
            run.kill()
            run.forget_files()
            path.unlink(missing_ok=True)
        for piece in self.pieces:
            piece.path.unlink(missing_ok=True)
        self.pieces = []

    def _sound_goes_on(self, began: float) -> None:
        if self.sound is None:
            return
        if self._began:
            self.sound.resume()
            return
        self._began = True
        self.sound.begin(began)

    def _run(self, encoder: Encoder, path: Path) -> FfmpegRun:
        progress = Path(f"{path}.progress.txt")
        log = Path(f"{path}.log.txt")
        command = record_command(self._binary, self._grab, encoder, str(path), str(progress))
        return FfmpegRun(command, progress, log, popen=self._popen)
