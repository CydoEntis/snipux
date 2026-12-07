"""The pieces a paused GNOME recording is in, and joining them into one file."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from snipux import ffmpeg
from snipux.i18n import tr

from ..backend import RecordingPartsError
from .pulse_audio import PulseAudioCapture

# `ffmpeg -i`'s own report of a file's length, read without ffprobe, which
# is not always installed beside it.
_DURATION = re.compile(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)")


@dataclass
class Piece:
    """One stretch of a GNOME recording between a start or resume and the
    next pause or stop: Shell's video file, when it began, and its sound."""

    video: str
    started_at: float
    audio: PulseAudioCapture | None = None

    @property
    def has_sound(self) -> bool:
        return (
            self.audio is not None
            and self.audio.started_at() is not None
            and _written(self.audio.path)
        )


def parts_error(message: str, pieces: list[Piece]) -> RecordingPartsError:
    return RecordingPartsError(
        message,
        [piece.video for piece in pieces],
        [piece.audio.path for piece in pieces if piece.audio is not None],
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
        self._sounding = [piece for piece in pieces if piece.has_sound]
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
            parts.append(self._with_sound(piece, length) if self._sounding else piece.video)
        return expected, parts

    def _with_sound(self, piece: Piece, length: float) -> str:
        muxed = f"{piece.video}.av.webm"
        self._made.append(muxed)
        if piece in self._sounding:
            arguments = _mux_arguments(piece, piece.audio.started_at(), length, muxed)
        else:
            arguments = _silence_arguments(piece, length, muxed)
        self._ffmpeg(arguments)
        return muxed

    def _warn_of_missing_sound(self) -> None:
        if all(piece.audio is None for piece in self._pieces):
            return
        if len(self._sounding) == len(self._pieces):
            return
        self._warn(
            tr("The sound could not be recorded, so the recording is silent.")
            if not self._sounding else
            tr("The sound of part of this recording could not be recorded.")
        )

    def _concatenated(self, parts: list[str]) -> str:
        final = self._pieces[0].video
        listing = f"{final}.pieces.txt"
        joined = f"{final}.joined.webm"
        self._made += [listing, joined]
        Path(listing).write_text(
            "".join(f"file '{_concat_quoted(part)}'\n" for part in parts)
        )
        self._ffmpeg(
            ["-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", joined]
        )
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
            if piece.audio is not None and (
                piece in self._sounding or not _written(piece.audio.path)
            ):
                Path(piece.audio.path).unlink(missing_ok=True)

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


def _silence_arguments(piece: Piece, length: float, output: str) -> list[str]:
    """The video as it is, with silence for its sound. The join copies
    streams, and takes which ones there are from the first piece: one
    piece without a track among others that have one lost the sound of
    all of them, or the join."""
    return [
        "-i", piece.video, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
        "-c:a", "libopus", "-b:a", "128k", "-t", f"{length:.3f}", output,
    ]


def _mux_arguments(
    piece: Piece, audio_start: float, length: float, output: str
) -> list[str]:
    """The video as it is, with its sound lined up: trimmed by however
    long it ran before the video started, or delayed by however long it
    started after, and cut at the video's own `length` -- the sound
    stops after the video does.
    """
    lead = piece.started_at - audio_start
    audio_input = (
        ["-ss", f"{lead:.3f}"] if lead >= 0 else ["-itsoffset", f"{-lead:.3f}"]
    )
    return [
        "-i", piece.video, *audio_input, "-i", piece.audio.path,
        "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-t", f"{length:.3f}", output,
    ]


def _concat_quoted(path: str) -> str:
    """`path` for a line of ffmpeg's concat list, which quotes with single
    quotes and escapes one as `'\''`."""
    return path.replace("'", "'\\''")
