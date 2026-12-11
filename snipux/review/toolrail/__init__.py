"""The image editor's tool rail, the pop-up over the tool in hand and the ⋯
menu (docs/design/editor-v2.md). The overlay and the player keep the floating
bar."""

from .styles import EditorStyles, editor_styles
from .tools import EditorTools

__all__ = ["EditorStyles", "EditorTools", "editor_styles"]
