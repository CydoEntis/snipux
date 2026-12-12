"""The image editor's tool rail, what the pop-up over the tool in hand shows
and does, and the ⋯ menu (docs/design/editor-v2.md). The pop-up itself is
`popovers.options`, which the overlay's rail shows too."""

from .styles import EditorStyles, editor_styles
from .tools import EditorTools

__all__ = ["EditorStyles", "EditorTools", "editor_styles"]
