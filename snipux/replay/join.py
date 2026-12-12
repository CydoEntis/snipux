"""Joining a buffer's pieces into one file with the system ffmpeg, copying
the streams as they are: a moment's work however long the replay."""

from __future__ import annotations

import subprocess
from pathlib import Path

from snipux.i18n import tr

from .buffer import ReplayError
from .ring import Tail

# Joining copies; this only bounds one that has hung.
_JOIN_SECONDS = 300


def concat_list(tail: Tail) -> str:
    """ffmpeg's concat demuxer's list: each piece, the first from
    `tail.inpoint`. ffmpeg starts a copied stream at the keyframe before an
    inpoint, so the result may be a second or so longer than asked."""
    lines = []
    for index, segment in enumerate(tail.segments):
        quoted = str(Path(segment.path).resolve()).replace("'", "'\\''")
        lines.append(f"file '{quoted}'")
        if index == 0 and tail.inpoint > 0:
            lines.append(f"inpoint {tail.inpoint:.3f}")
    return "\n".join(lines) + "\n"


def join_command(binary: str, listing: Path, output: Path) -> list[str]:
    return [
        binary, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", str(listing),
        # Every stream: a recording with both sounds has three tracks.
        "-map", "0", "-c", "copy", str(output),
    ]


def join_pieces(binary: str, tail: Tail, output: Path, run=subprocess.run) -> Path:
    if not tail.segments:
        raise ReplayError(tr("Nothing has been recorded yet."))
    listing = output.with_name(output.name + ".pieces.txt")
    listing.write_text(concat_list(tail), encoding="utf-8")
    try:
        result = run(
            join_command(binary, listing, output),
            capture_output=True, text=True, timeout=_JOIN_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ReplayError(tr("Could not join the replay: {problem}", problem=exc)) from exc
    finally:
        listing.unlink(missing_ok=True)
    if result.returncode != 0 or not output.is_file():
        said = (result.stderr or "").strip()[-300:]
        raise ReplayError(tr("Could not join the replay: {problem}", problem=said))
    return output
