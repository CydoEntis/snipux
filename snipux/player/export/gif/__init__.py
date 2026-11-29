"""Exporting a GIF without ffmpeg.

Neither Qt nor the FFmpeg it bundles can write one, and a dependency for it
is not worth having: the format is small, and the two things that would be
slow in Python -- reducing a picture to 256 colours and finding what changed
-- are done by Qt and by comparing bytes.

Not as good as ffmpeg's: no dithering, so a gradient shows bands. Screen
recordings are mostly flat colour, which comes out exact.
"""

from .exporter import GifExporter

__all__ = ["GifExporter"]
