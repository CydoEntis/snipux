"""An export without ffmpeg, in a process of its own.

Qt hands every frame it decodes to Python, which draws on it and copies it to
the recorder: 14 MB each for a 2560x1440 recording. Done by the window's own
process that left the window dead for the length of the export, and neither
the progress nor Cancel was ever drawn.
"""

from .exporter import ApartExport
from .job import Job

__all__ = ["ApartExport", "Job"]
