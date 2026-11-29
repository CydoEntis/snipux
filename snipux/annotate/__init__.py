"""Marking up a document in a window: what the image editor and the recording
player share.

Two halves. `InkCanvas` is a widget showing one picture -- a screenshot, or
whichever frame of a recording is on screen -- with a `MarkStore` drawn on
it. `AnnotationTools` is the window around it: the overlay's own floating bar
over that canvas, and everything that opens off the bar. Neither knows what
the document is, which is what keeps a tool behaving the same on a
screenshot and on a recording.

Marks are in the document's own pixels, never the widget's, so a zoom or a
resize moves ink and picture together.
"""

from .canvas import InkCanvas
from .tools import AnnotationTools
from .workspace import paint_workspace

__all__ = ["AnnotationTools", "InkCanvas", "paint_workspace"]
