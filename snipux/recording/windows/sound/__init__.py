"""Recording the computer's own sound beside the picture.

`listener.py` hears it on a thread of its own, `convert.py` makes it one kind
of sample, `track.py` lays it out in the recording's time and `feed.py` hands
it to Qt. With the microphone as well, each is heard and laid out alone,
`mix.py` adds them together and `wave_file.py` keeps each apart besides.
`system_sound.py` is all of them, and all a pipeline sees.
"""

from .system_sound import SystemSound

__all__ = ["SystemSound"]
