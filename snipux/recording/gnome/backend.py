"""Recording on GNOME, through Shell's own screencast."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QRectF

from snipux import ffmpeg
from snipux.i18n import tr
from snipux.platform import packages

from ..backend import RecordingBackend
from ..options import AUDIO_BOTH, AUDIO_MIC, AUDIO_SYSTEM
from .pieces import Piece, PieceJoin, parts_error
from .pulse_audio import PulseAudioCapture
from .shell import ShellScreencast

# What is captured beside the picture for each choice, in the order a
# recording with both has them as tracks (`player.tracks.SPLIT_LAYOUT`).
_SOURCES = {
    AUDIO_SYSTEM: (AUDIO_SYSTEM,),
    AUDIO_MIC: (AUDIO_MIC,),
    AUDIO_BOTH: (AUDIO_SYSTEM, AUDIO_MIC),
}

# How long Shell is waited for; shell.py says why there is a limit at all.
_STOP_TIMEOUT_S = 15.0
_PAUSE_TIMEOUT_S = 5.0


class GnomeScreencastBackend(RecordingBackend):
    """`org.gnome.Shell.Screencast`, following `GnomeShellHelperBackend` in
    `capture`: manual D-Bus calls over jeepney, no wrapper library.
    Records a region straight to a file and works on GNOME under both X11
    and Wayland -- the primary route, since it's the only one that answers
    "how do you record on Wayland at all" (docs/design/recording.md).

    Shell has no pause and no audio, so both are built beside it on the
    system ffmpeg (`snipux.ffmpeg`), and neither exists without one. A
    paused recording is **pieces**: pause stops Shell's screencast, resume
    starts another with the same area, and stop joins them into the file
    the first one wrote. Sound is recorded beside each piece and joined to
    it the same way -- with both sources, a capture of each, mixed at the
    join into the first of three tracks. A recording never paused and
    silent is one file, untouched by ffmpeg, exactly as before.
    """

    # Two captures beside each piece, and the join mixes them.
    mixes_sound = True

    def __init__(self, *, popen=subprocess.Popen, run=subprocess.run, clock=time.time):
        self._shell = ShellScreencast()
        # What each resume re-asks Shell for, and the pieces so far.
        self._rect: QRectF | None = None
        self._requested_path: str | None = None
        self._pieces: list[Piece] = []
        # What `take_warning` has to say, and whether it has said it: one
        # dead sound capture is one sentence however many pieces follow.
        self._warning: str | None = None
        self._warned_of_sound = False
        # Where ffmpeg is run from, swapped by the tests: none may run a
        # real one.
        self._popen = popen
        self._run = run
        self._clock = clock

    @property
    def can_pause(self) -> bool:
        return ffmpeg.probe() is not None

    def pause_unavailable_reason(self) -> str | None:
        if self.can_pause:
            return None
        return packages.with_ffmpeg_command(tr(
            "Pausing a recording on Linux needs ffmpeg installed, to join "
            "the pieces when it stops."
        ))

    # Nothing here is a QObject: jeepney's connection is a plain socket,
    # opened by start() and used by stop() strictly one thread at a time,
    # ordered by the completion signal. This is the backend the off-thread
    # start was measured for.
    starts_off_thread = True

    # stop() joins a paused recording's pieces and muxes its sound with
    # ffmpeg, each run allowed up to two minutes. The same socket-and-
    # subprocess reasoning holds: nothing in it belongs to a thread.
    stops_off_thread = True

    # Shell picks the container whatever the path asks for.
    extension = "webm"

    def name(self) -> str:
        return "gnome-screencast"

    def is_available(self) -> bool:
        return self._shell.supported() is True

    def unavailable_reason(self) -> str | None:
        result = self._shell.supported()
        return None if result is True else result

    def start(self, rect: QRectF | None, path: str) -> str:
        """Begin recording to `path` -- `rect` via `ScreencastArea`, or the
        whole virtual desktop via bare `Screencast` when `rect` is None --
        and return the path Shell reports it is actually writing.

        `path` is a request, not a guarantee: Shell picks the container and
        renames accordingly (see the class docstring), so the return value
        is the only path that will exist when `stop()` returns. It must be
        absolute; older Shell versions resolve a relative filename against
        their own videos directory rather than the caller's working
        directory, and every downstream consumer (stat, move, clipboard
        reference) needs a path it can find.

        `rect` is None specifically for "the whole screen", not a
        monitor-sized region: a monitor-sized rect isn't reliably
        distinguishable from a large region, especially on a multi-monitor
        desktop where "whole screen" is one display, not the union of all
        of them, so callers that mean the whole virtual desktop must say so
        by omitting `rect` rather than by passing its dimensions.
        """
        self._rect = rect
        self._requested_path = path
        self._pieces = []
        self._warning = None
        self._warned_of_sound = False
        return self._start_piece(path)

    def _start_piece(self, path: str) -> str:
        """Start Shell recording the area to `path`, and its sound beside
        it; return the file Shell is writing.

        The sound starts first. Shell's call blocks for ~400ms while it
        builds its pipeline, and sound that began inside that wait is
        trimmed off at the join, where sound that began after the video
        would leave a silent gap at the front.
        """
        sounds = self._start_sounds(path)
        try:
            written = self._shell.start(self._rect, path, self.options)
        except Exception:
            self._drop_sounds(sounds)
            raise
        self._pieces.append(Piece(written, self._clock(), sounds))
        return written

    def is_running(self) -> bool:
        """Reads what the bus has already delivered, and never waits."""
        return self._shell.still_running()

    def take_warning(self) -> str | None:
        piece = self._pieces[-1] if self._pieces else None
        if piece is not None and any(sound.ended_early for sound in piece.sounds):
            self._warn_of_sound(
                tr("The sound stopped being recorded. The video is still being recorded.")
            )
        warning, self._warning = self._warning, None
        return warning

    def _warn_of_sound(self, warning: str) -> None:
        if not self._warned_of_sound:
            self._warned_of_sound = True
            self._warning = warning

    def _start_sounds(self, path: str) -> list[PulseAudioCapture]:
        """A capture of each source asked for, the computer's sound first;
        one that will not start costs only itself."""
        sources = _SOURCES.get(self.audio_source, ())
        if not sources:
            return []
        capabilities = ffmpeg.probe()
        if capabilities is None or not capabilities.records_sound:
            # The bar greys a source this cannot record, and the controller
            # falls back to none (`Platform.audio_source_unavailable_reason`),
            # so this is ffmpeg gone mid-session: a silent recording beats
            # none at all.
            self._warn_of_sound(tr("The sound cannot be recorded: ffmpeg is missing."))
            return []
        started = []
        for source in sources:
            name = "" if len(sources) == 1 else f".{source}"
            sound = PulseAudioCapture(
                capabilities.binary,
                source,
                f"{path}.audio{len(self._pieces) + 1}{name}.mka",
                popen=self._popen,
                clock=self._clock,
                microphone=self.options.microphone,
            )
            try:
                sound.start()
            except OSError as exc:
                self._warn_of_sound(tr("The sound cannot be recorded: {problem}.", problem=exc))
                continue
            started.append(sound)
        return started

    @staticmethod
    def _drop_sounds(sounds: list[PulseAudioCapture]) -> None:
        for sound in sounds:
            sound.stop()
            Path(sound.path).unlink(missing_ok=True)

    def stop(self) -> None:
        """End the recording, and join its pieces and sound into the file
        the first piece wrote.

        A recording never paused and silent is left exactly as Shell wrote
        it; ffmpeg is never run for one.
        """
        if not self._shell.is_recording and not self._pieces:
            raise RuntimeError(
                "gnome-screencast: stop() called with no recording in progress"
            )
        try:
            if self._shell.is_recording:
                self._stop_piece()
        except Exception as exc:
            # Whatever Shell made of it, there are files: hand them over
            # rather than leave them where only a sweep would find them.
            pieces, self._pieces = self._pieces, []
            raise parts_error(str(exc), pieces) from exc
        pieces, self._pieces = self._pieces, []
        if len(pieces) == 1 and not pieces[0].sounds:
            return
        PieceJoin(pieces, run=self._run, warn=self._warn_of_sound).write()

    def pause(self) -> bool:
        """End the current piece. Shell has no pause call; the next piece
        starts on `resume()`, and `stop()` joins them."""
        if not self._shell.is_recording or not self.can_pause:
            return False
        # On the UI thread, unlike stop(), so it is not given as long.
        self._stop_piece(_PAUSE_TIMEOUT_S)
        return True

    def resume(self) -> None:
        """Start the next piece: the same area, frame rate and cursor, to a
        name of its own beside the first. Blocks for Shell's ~400ms start,
        as `start()` does."""
        if self._shell.is_recording:
            return
        self._start_piece(f"{self._requested_path}.part{len(self._pieces) + 1}")

    def discard(self) -> None:
        """Stop, and delete every piece and its sound -- nothing is joined."""
        try:
            if self._shell.is_recording:
                self._stop_piece()
        finally:
            pieces, self._pieces = self._pieces, []
            for piece in pieces:
                Path(piece.video).unlink(missing_ok=True)
                for sound in piece.sounds:
                    Path(sound.path).unlink(missing_ok=True)

    def _stop_piece(self, timeout: float = _STOP_TIMEOUT_S) -> None:
        """End the piece in progress, then its sound: it stops after the
        video, so it covers all of it; the join trims the end."""
        try:
            self._shell.stop(timeout)
        finally:
            if self._pieces:
                for sound in self._pieces[-1].sounds:
                    sound.stop()
