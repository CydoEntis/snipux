"""Marking up a document in a window: what the image editor and the recording
player share.

Two halves. `PictureCanvas` is a widget showing one picture -- a screenshot,
or whichever frame of a recording is on screen -- with a `MarkStore` drawn on
it, and the crop. `AnnotationTools` is the window around it: the overlay's own
floating bar over that canvas, and everything that opens off the bar. Neither knows what
the document is, which is what keeps a tool behaving the same on a
screenshot and on a recording.

Marks are in the document's own pixels, never the widget's, so a zoom or a
resize moves ink and picture together.
"""

from .footer import PageFooter
from .picture import PictureCanvas
from .rowbutton import RowButton
from .status import FooterStatus
from .tools import AnnotationTools

__all__ = [
    "AnnotationTools",
    "FooterStatus",
    "PageFooter",
    "PictureCanvas",
    "RowButton",
]
