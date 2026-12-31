"""Having Entis draw the overlay's chrome. Not the window itself: a web view
in it makes every move of the mouse slower (`webui.studio`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from snipux.webui import paint_with_entis

if TYPE_CHECKING:
    from snipux.overlay.window import OverlayWindow


def dress_chrome(window: OverlayWindow) -> None:
    """Before `window` is shown. Its menus follow as they are opened."""
    notices = window.notices
    for widget in (
        window.chooser.row, window.bar, window.tool_options.drawer,
        notices.hud, notices.close_button,
    ):
        paint_with_entis(widget, looks_the_same=True)
    paint_with_entis(notices.toast)
    popups = window.popups
    popups.changed.connect(
        lambda: popups.current and paint_with_entis(popups.current, looks_the_same=True)
    )
