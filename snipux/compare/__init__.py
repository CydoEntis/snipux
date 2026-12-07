"""Spotting the difference between two pictures: where the newer one changed,
as boxes, and a picture showing them. Knows no widget, so it can run off
the UI thread.

The pictures are compared from their top left corners, in image pixels. Qt
does the per-pixel work (see `mask`); what is left for Python is a grid of
8 × 8 cells (`cells`), grouping those near each other (`grouping`) and
fitting a box to each group (`boxes`).
"""

from .drawing import WAYS, Way, picture_of_changes
from .finding import Differences, compare

__all__ = ["WAYS", "Differences", "Way", "compare", "picture_of_changes"]
