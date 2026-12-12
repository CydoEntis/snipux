"""The pieces a paused GNOME recording is in, and joining them into one file."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from snipux import ffmpeg
from snipux.i18n import tr

from .. import lost_sound
from ..backend import RecordingPartsError
from ..options import AUDIO_MIC, AUDIO_SYSTEM
from .mux import sound_arguments
from .pulse_audio import PulseAudioCapture

# `ffmpeg -i`'s own report of a file's length, read without ffprobe, which
# is not always installed beside it.
_DURATION = re.compile(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)")


@dataclass
class Piece:
    """One stretch of a GNOME recording between a start or resume and the
    next pause or stop: Shell's video file, when it began, and its sound --
    a capture for each source recorded, the computer's sound first."""

    video: str
    started_at: float
    sounds: list[PulseAudioCapture] = field(default_factory=list)

    @property
    def heard(self) -> list[PulseAudioCapture]:
        """The captures that wrote sound and said when it began."""
        return [
            sound for sound in self.sounds
            if sound.started_at() is not None and _written(sound.path)
        ]

    def heard_of(self, source: str) -> PulseAudioCapture | None:
        return next((sound for sound in self.heard if sound.source == source), None)


def parts_error(message: str, pieces: list[Piece]) -> RecordingPartsError:
    return RecordingPartsError(
        message,
        [piece.video for piece in pieces],
        [sound.path for piece in pieces for sound in piece.sounds],
    )


class PieceJoin:
    """Puts each piece's sound on it, joins the pieces in order, and puts
    the result where the first piece was.

    Every step copies streams rather than re-encoding, so this takes a
    moment even for a long recording. The pieces go only once the joined
    file is checked -- ffmpeg exited cleanly and it is no more than half a
    second shorter than they are -- and if anything fails they are all
    kept and handed back in `RecordingPartsError`.

    `warn` is told, in a sentence, about sound that did not make it.
    """

    def __init__(self, pieces: list[Piece], *, run, warn: Callable[[str], None]):
        self._pieces = pieces
        # The sources any piece has sound of: the file has one track for
        # one, and three for two (`mux.sound_arguments`).
        self._sources = [
            source for source in (AUDIO_SYSTEM, AUDIO_MIC)
            if any(piece.heard_of(source) for piece in pieces)
        ]
        self._run = run
        self._warn = warn
        self._binary = ""
        # Files written on the way, to be removed whatever happens.
        self._made: list[str] = []

    def write(self) -> None:
        final = self._pieces[0].video
        try:
            joined = self._joined()
            os.replace(joined, final)
        except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
            for path in self._made:
                Path(path).unlink(missing_ok=True)
            raise parts_error(
                f"gnome-screencast: could not join the recording's pieces: {exc}",
                self._pieces,
            ) from exc
        for path in self._made:
            if path != joined:
                Path(path).unlink(missing_ok=True)
        self._remove_pieces(final)

    def _joined(self) -> str:
        """The finished file, checked, under whatever name it was made."""
        capabilities = ffmpeg.probe()
        if capabilities is None:
            raise RuntimeError("ffmpeg is no longer installed")
        self._binary = capabilities.binary
        expected, parts = self._parts()
        self._warn_of_missing_sound()
        joined = parts[0] if len(parts) == 1 else self._concatenated(parts)
        self._check_length(joined, expected)
        return joined

    def _parts(self) -> tuple[float, list[str]]:
        """How long the pieces are together, and what to join: the pieces
        themselves, or each with its sound on it."""
        expected = 0.0
        parts = []
        for piece in self._pieces:
            length = self._duration(piece.video)
            if length is None:
                raise RuntimeError(f"could not read the length of {piece.video}")
            expected += length
            parts.append(self._with_sound(piece, length) if self._sources else piece.video)
        return expected, parts

    def _with_sound(self, piece: Piece, length: float) -> str:
        muxed = f"{piece.video}.av.webm"
        self._made.append(muxed)
        captures = [piece.heard_of(source) for source in self._sources]
        self._ffmpeg(sound_arguments(piece.video, piece.started_at, captures, length, muxed))
        return muxed

    def _warn_of_missing_sound(self) -> None:
        asked = [sound.source for piece in self._pieces for sound in piece.sounds]
        heard = [sound.source for piece in self._pieces for sound in piece.heard]
        if len(heard) == len(asked):
            return
        lost = [source for source in dict.fromkeys(asked) if source not in heard]
        if not heard:
            self._warn(tr("The sound could not be recorded, so the recording is silent."))
        elif lost:
            self._warn(lost_sound.none_of(lost[0]))
        else:
            self._warn(tr("The sound of part of this recording could not be recorded."))

    def _concatenated(self, parts: list[str]) -> str:
        final = self._pieces[0].video
        listing = f"{final}.pieces.txt"
        joined = f"{final}.joined.webm"
        self._made += [listing, joined]
        Path(listing).write_text(
            "".join(f"file '{_concat_quoted(part)}'\n" for part in parts)
        )
        # Every stream: left to choose, ffmpeg keeps one sound of three.
        self._ffmpeg([
            "-f", "concat", "-safe", "0", "-i", listing,
            "-map", "0", "-c", "copy", joined,
        ])
        return joined

    def _check_length(self, joined: str, expected: float) -> None:
        """Only "not shorter": a piece lost or cut short is what the check
        is for, since the pieces go next. Longer is harmless and routine.
        Shell sends a frame only when the screen changes, so a still one
        runs at a frame or two a second, and the length a file reports
        counts its last frame as lasting that long -- measured: two 2.01s
        pieces of a static screen joined to a file reporting 5.06s, with
        4.05s of sound and video in it.
        """
        length = self._duration(joined)
        if length is None or length < expected - 0.5:
            raise RuntimeError(
                f"the joined recording is {length}s long, not the {expected:.2f}s "
                "its pieces add up to"
            )

    def _remove_pieces(self, final: str) -> None:
        for piece in self._pieces:
            if piece.video != final:
                Path(piece.video).unlink(missing_ok=True)
            # Sound that could not be lined up is not in the result, so it is
            # left for the next launch to recover.
            for sound in piece.sounds:
                if sound in piece.heard or not _written(sound.path):
                    Path(sound.path).unlink(missing_ok=True)

    def _ffmpeg(self, arguments: list[str]) -> None:
        result = self._run(
            [self._binary, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *arguments],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg failed: {result.stderr.strip()[-300:]}")

    def _duration(self, path: str) -> float | None:
        """A file's length in seconds, from `ffmpeg -i`'s report, or None."""
        result = self._run(
            [self._binary, "-hide_banner", "-nostdin", "-i", path],
            capture_output=True, text=True, timeout=30,
        )
        match = _DURATION.search(result.stderr or "")
        if match is None:
            return None
        hours, minutes, seconds = match.groups()
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _written(path: str) -> bool:
    try:
        return Path(path).stat().st_size > 0
    except OSError:
        return False


def _concat_quoted(path: str) -> str:
    """`path` for a line of ffmpeg's concat list, which quotes with single
    quotes and escapes one as `'\''`."""
    return path.replace("'", "'\\''")
