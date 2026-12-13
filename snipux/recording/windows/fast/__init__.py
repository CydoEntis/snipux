"""The fast Windows recorder: a system ffmpeg grabbing with Desktop
Duplication (`ddagrab`) and encoding on the graphics card.

`probe.py` finds which of the card's encoders work, `area.py` where to grab,
`command.py` the command lines, `take.py` the pieces one ffmpeg each,
`sound.py` the sound beside them and `mux.py` the finished file;
`backend.py` is all of them as a `RecordingBackend`. See
docs/design/fast-windows-recorder.md.
"""

from .backend import FastWindowsRecorder

__all__ = ["FastWindowsRecorder"]
