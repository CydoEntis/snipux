"""Times in a recording: seconds, its frames, and how both are written."""

from __future__ import annotations

from ..design import tokens

# Past the end of anything recorded: what a mark that is on to the end has for
# the end of its time.
FOREVER_S = 1_000_000.0


def format_timecode(seconds: float, *, fps: int = tokens.PLAYER_FPS) -> str:
    """`mm:ss.ff` -- the frame-accurate form, for the playhead and in/out.

    Frames rather than hundredths because a trim lands on a frame boundary:
    "00:12.18" is a real position in the file, "00:12.60" would not be.
    """
    seconds = max(0.0, seconds)
    minutes = int(seconds // 60)
    whole = int(seconds % 60)
    frames = min(int(round((seconds % 1) * fps)), fps - 1)
    return f"{minutes:02d}:{whole:02d}.{frames:02d}"


def format_clock(seconds: float) -> str:
    """`mm:ss` -- durations, which are read at a glance rather than aimed at."""
    seconds = max(0.0, seconds)
    return f"{int(seconds // 60):02d}:{int(seconds % 60):02d}"


def frame_at(seconds: float, fps: float) -> int:
    """The number of the frame on screen at `seconds`. The slack is for a
    frame's own time, which is rarely a whole number of milliseconds."""
    return max(0, int(seconds * fps + 0.1))


def mid_frame_ms(frame: int, fps: float) -> int:
    """Where to seek to show `frame`. Its middle: a player counts whole
    milliseconds, so a seek to a frame's first instant rounds to just
    before it and shows the one ahead of it."""
    return round((frame + 0.5) / fps * 1000)


def format_tenths(seconds: float) -> str:
    """`m:ss.t`, the timeline's clock."""
    tenths = max(0, round(seconds * 10))
    return f"{tenths // 600}:{tenths % 600 // 10:02d}.{tenths % 10}"
