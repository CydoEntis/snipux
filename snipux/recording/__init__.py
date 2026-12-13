"""Recording the screen to a video file.

`registry.py` tries a platform's backends in order; which ones a platform has
is decided by the builders in `builders.py`. Linux tries
`GpuScreenRecorderBackend` and `GnomeScreencastBackend` (`gnome/`); Windows
registers `FastWindowsRecorder` (`windows/fast/`, a system ffmpeg encoding on
the graphics card) and then `WindowsRecorderBackend` (`windows/`) behind the
same platform seam.

Imported by the platform seam while this package is still loading (see
docs/ARCHITECTURE.md, "Rules that are easy to break"): it may take this
package as a module, and reach into it only when called.
"""

from .backend import RecordingBackend, RecordingPartsError
from .builders import build_linux_registry, build_windows_registry
from .mp4 import mp4_is_finalised
from .options import AUDIO_BOTH, AUDIO_MIC, AUDIO_OFF, AUDIO_SYSTEM, RecordingOptions
from .registry import RecorderRegistry, RecordingError

__all__ = [
    "AUDIO_BOTH",
    "AUDIO_MIC",
    "AUDIO_OFF",
    "AUDIO_SYSTEM",
    "RecorderRegistry",
    "RecordingBackend",
    "RecordingError",
    "RecordingOptions",
    "RecordingPartsError",
    "build_linux_registry",
    "build_windows_registry",
    "mp4_is_finalised",
]
