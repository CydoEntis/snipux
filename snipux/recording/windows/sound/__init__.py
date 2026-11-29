"""Recording the computer's own sound beside the picture.

`listener.py` hears it on a thread of its own, `convert.py` makes it one kind
of sample, `track.py` lays it out in the recording's time and `feed.py` hands
it to Qt. `system_sound.py` is all four, and all a pipeline sees.
"""

from .system_sound import SystemSound

__all__ = ["SystemSound"]
