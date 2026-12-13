"""Instant replay: keeping the last few minutes of the screen, and saving them
when asked.

A backend, beside `recording/`: `buffer.py` says what a buffer is, `gsr.py`
is gpu-screen-recorder's own replay mode, `fast_ring.py` the fast Windows
recorder's ffmpeg writing its own pieces (`ring_takes.py`), `segmented.py`
short pieces from any other recorder, joined by `join.py`. `choices.py` is the settings and the
disk they take; `crop.py` cuts a window out of the result. Knows nothing of
config, the tray or any window: `app/replay/` drives it.
"""

from .buffer import Joined, ReplayBuffer, ReplayError, ReplayTarget, Snapshot
from .choose import buffer_for
from .choices import ReplaySettings, estimate_bytes
from .crop import window_in_video

__all__ = [
    "Joined",
    "ReplayBuffer",
    "ReplayError",
    "ReplaySettings",
    "ReplayTarget",
    "Snapshot",
    "buffer_for",
    "estimate_bytes",
    "window_in_video",
]
