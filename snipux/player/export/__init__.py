"""Writing an edited recording to a new file.

With the system ffmpeg where there is one (`FfmpegExporter`), and with what
Qt can encode where there is not (`ApartExport`, a process that runs `Mp4Exporter`
or `GifExporter`). Each reports with the same three signals and never touches
the source.
"""

from .apart import ApartExport, Job
from .copying import CopyExport
from .direct import export_frame
from .ffmpeg import FfmpegExporter
from .formats import export_availability, estimate_size_mb
from .gif import GifExporter
from .mp4 import Mp4Exporter
from .systemffmpeg import system_ffmpeg

__all__ = [
    "ApartExport",
    "CopyExport",
    "FfmpegExporter",
    "GifExporter",
    "Job",
    "Mp4Exporter",
    "estimate_size_mb",
    "export_availability",
    "export_frame",
    "system_ffmpeg",
]
