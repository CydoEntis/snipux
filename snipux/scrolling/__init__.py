"""Scrolling screenshots: one tall picture of a region the user scrolls.

`joining` makes the picture and knows nothing of where its frames come from;
`watching` grabs them. The overlay frames the region and `app.scrolling` puts
up what is on screen meanwhile -- neither is needed here.
"""

from .grabbing import RegionGrabber
from .joining import Joiner, Progress
from .request import ScrollRequest
from .watching import ScrollWatch
from .worker import Worker

__all__ = [
    "Joiner",
    "Progress",
    "RegionGrabber",
    "ScrollRequest",
    "ScrollWatch",
    "Worker",
]
