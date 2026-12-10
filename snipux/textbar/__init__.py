"""The floating bar over a label: its typeface, size, weight, box and colour.

Views only: it shows a `ToolStyle` and says what was asked of it.
"""

from .bar import TextBar
from .placement import text_bar_position

__all__ = ["TextBar", "text_bar_position"]
