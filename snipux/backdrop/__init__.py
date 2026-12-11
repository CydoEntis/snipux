"""A picture put on a background to look good when shared: room around it,
rounded corners and a shadow. Below the views, and knows no widget."""

from .grounds import GROUNDS, gist, paint_ground
from .painting import corner, margin, paint_around, put_on, rounded
from .style import MOST_PADDING, MOST_ROUNDING, Backdrop

__all__ = [
    "GROUNDS",
    "MOST_PADDING",
    "MOST_ROUNDING",
    "Backdrop",
    "corner",
    "gist",
    "margin",
    "paint_around",
    "paint_ground",
    "put_on",
    "rounded",
]
