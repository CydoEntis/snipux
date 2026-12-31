"""The recording player / trim editor -- `docs/design/player` (LOCKED 2026-08-27).

The video counterpart of `review`, and the window a recording opens into
when Record mode's destination is `Open`. It does five things and
deliberately nothing else: play a recording back, trim it (cut it, play
stretches faster, cut its silences), draw on it, drop the audio, export it.

Chrome is the review window's, not the overlay's glass, so this builds on
`WinWindow` and only the middle of the window is new: a canvas with a
floating transport over it, and a timeline panel under it.

Three decisions worth knowing before reading:

**The frame is painted, not surfaced.** `QVideoWidget` is a native video
surface, and the design floats a transport bar, two corner badges and a
pause overlay *on top of* the picture; widgets stacked over a native
surface do not composite reliably. Feeding a `QVideoSink` and painting the
frame ourselves in `paintEvent` puts the video in the ordinary widget
stack, where the zoom transform, the 28% pause dim and the play badge are
just more drawing.

**Nothing is decoded during a paint.** The filmstrip's thumbnails and the
waveform's peaks are each read once when the file opens, off their own
media objects, and cached; the rail paints whatever has arrived so far and
placeholders for the rest. Decoding on paint would make scrubbing -- the
one interaction this window exists for -- stutter.

**`muted` drops the audio track on export.** It is not `setVolume(0)`.
Those are two different promises and the greyed-out waveform is making the
first one, so the export path must honour it.
"""

from .export import ApartExport, FfmpegExporter, Job, system_ffmpeg
from .trim import TrimState
from .window import PlayerWindow

__all__ = [
    "ApartExport",
    "FfmpegExporter",
    "Job",
    "PlayerWindow",
    "TrimState",
    "system_ffmpeg",
]
