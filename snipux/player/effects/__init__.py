"""The effects on a recording: cuts, speed, slow motion, zoom and hiding, as
one row of the timeline.

None of them is a new thing to the export: a cut and a speed are the trim's,
a zoom and a hide are marks with a span.
"""

from .editing import Effects
from .kinds import KINDS, Kind, kind_of
from .model import Segment, segments

__all__ = ["KINDS", "Effects", "Kind", "Segment", "kind_of", "segments"]
