"""Scroll: framing a region here, and handing it over to be scrolled live.

This window's part ends with the frame. It grabs nothing more; what watches
the region while it is scrolled is `snipux.scrolling`, once this has closed.
"""

from __future__ import annotations

from typing import Callable

from snipux import design, platform
from snipux.overlay.part import OverlayPart
from snipux.scrolling import ScrollRequest


class Scrolling(OverlayPart):
    def __init__(self, window, on_requested: Callable[[ScrollRequest], str | None] | None):
        super().__init__(window)
        # Returns why it cannot be done, or None once it has been taken on.
        self.on_requested = on_requested

    @property
    def is_wanted(self) -> bool:
        """Asked of both: flipping to Record and back leaves the chooser on
        Region without a mode having been picked."""
        window, scroll = self.window, design.tokens.SCROLL_MODE
        return window.picking.mode == scroll and window.chooser.mode == scroll

    def begin(self) -> None:
        """The mode was chosen. The bar's popover has no greyed rows, so what
        the chooser would have greyed is said here."""
        window = self.window
        if not platform.current.follows_scrolling():
            window.notices.say(
                "scroll", platform.current.scrolling_unavailable_reason()
            )
            window.picking.fall_back_to_region()
            return
        window.set_selection(None)

    def hand_over(self) -> None:
        """The region is framed. Where it cannot be scrolled it stays
        selected, with the reason said over it."""
        window = self.window
        if self.on_requested is None:
            return
        refused = self.on_requested(self._request())
        if refused is not None:
            window.notices.say("scroll", refused)
            return
        window.last_region.remember()
        window.close()

    def _request(self) -> ScrollRequest:
        window = self.window
        return ScrollRequest(
            region=window.absolute_selection(),
            outcome=window.outcome,
            hide_sensitive=window.chooser.hide_sensitive
            and platform.current.recognizes_text(),
            watermark=window.watermark.mark(),
        )
