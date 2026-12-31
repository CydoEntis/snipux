"""Snipux's windows, drawn with Entis (React) in Qt WebEngine.

The widgets of a window stay what they were: they hold its state and decide
what a click does. `dress(window)` lays a web view over them that draws the
same tree with Entis components and hands every press back to the widget it
belongs to. docs/design/entis/architecture.md has the whole of it.
"""

from .dressing import dress, is_available, is_new_here, let_it_draw, paint_with_entis, undress, wake

__all__ = [
    "dress", "is_available", "is_new_here", "let_it_draw", "paint_with_entis",
    "undress", "wake",
]
