"""The finished recording: its pieces of video joined and its sound put in,
lined up, by one ffmpeg that copies the picture and encodes the sound.

Lining them up. The sound is heard from the moment each piece's ffmpeg is
started, but `ddagrab` takes a moment -- its D3D11 device, the encoder --
before its first frame, and that moment cannot be seen from outside. Its
end can: `q` stops the grab within a frame, and the sound is paused at the
same instant. So each piece's sound is lined up by its **end**: of `wall`
seconds heard and `video` seconds of picture (ffmpeg's own `out_time`, plus
the last frame), the first `wall - video` seconds are left out. What is left
is out by about a frame, under the 40 ms the sound track allows itself
(`sound/track.py`).
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from snipux import platform

_CREATE_NO_WINDOW = 0x08000000
# Copying hours of picture and encoding their sound; longer has hung.
_TIMEOUT_SECONDS = 900
AUDIO_BITRATE = "128k"


@dataclass(frozen=True)
class Piece:
    """One ffmpeg's video, and how long it ran against how long it came out."""

    path: Path
    wall_seconds: float
    video_seconds: float


def kept_sound(pieces: list[Piece]) -> list[tuple[float, float]]:
    """Which stretches of the sound, in its own time, go with `pieces`. The
    sound runs on from piece to piece, `wall_seconds` of it each."""
    kept, at = [], 0.0
    for piece in pieces:
        lead = min(max(0.0, piece.wall_seconds - piece.video_seconds), piece.wall_seconds)
        kept.append((at + lead, at + piece.wall_seconds))
        at += piece.wall_seconds
    return kept


def concat_text(entries) -> str:
    """ffmpeg's concat demuxer's list. `entries` are paths, or (path,
    from, to) seconds into it, `to` None for to its end."""
    lines = []
    for entry in entries:
        path, start, end = entry if isinstance(entry, tuple) else (entry, None, None)
        quoted = str(Path(path).resolve()).replace("'", "'\\''")
        lines.append(f"file '{quoted}'")
        if start is not None:
            lines.append(f"inpoint {start:.6f}")
        if end is not None:
            lines.append(f"outpoint {end:.6f}")
    return "\n".join(lines) + "\n"


def mux_command(binary: str, video_list: Path, sound_lists: list[Path], output: Path) -> list[str]:
    command = [
        binary, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-f", "concat", "-safe", "0", "-i", str(video_list),
    ]
    for listing in sound_lists:
        command += ["-f", "concat", "-safe", "0", "-i", str(listing)]
    command += ["-map", "0:v:0"]
    for index in range(len(sound_lists)):
        command += ["-map", f"{index + 1}:a:0"]
    command += ["-c:v", "copy"]
    if sound_lists:
        command += ["-c:a", "aac", "-b:a", AUDIO_BITRATE]
    return [*command, "-movflags", "+faststart", str(output)]


def join(binary: str, video: list, sounds: list[list], output: Path, run=subprocess.run) -> str | None:
    """`video` (concat entries) and each of `sounds` (one list of entries
    per track) into `output`. None once it is there; what went wrong if not."""
    work = output.with_name(output.name + ".joining.mp4")
    lists = [_written(output, "video", video)]
    lists += [_written(output, f"sound{n}", entries) for n, entries in enumerate(sounds)]
    try:
        result = run(
            mux_command(binary, lists[0], lists[1:], work),
            capture_output=True, text=True, timeout=_TIMEOUT_SECONDS,
            creationflags=_CREATE_NO_WINDOW if platform.is_windows() else 0,
        )
        if result.returncode != 0 or not work.is_file():
            return (result.stderr or "").strip()[-300:] or f"ffmpeg ended ({result.returncode})"
        os.replace(work, output)
        return None
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)
    finally:
        work.unlink(missing_ok=True)
        for listing in lists:
            listing.unlink(missing_ok=True)


def _written(output: Path, name: str, entries) -> Path:
    listing = output.with_name(f"{output.name}.{name}.txt")
    listing.write_text(concat_text(entries), encoding="utf-8")
    return listing
