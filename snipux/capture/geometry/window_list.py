"""What every window geometry provider shares: the short-lived cache."""

from __future__ import annotations

import time

from PyQt6.QtCore import QPointF, QRectF


class WindowList:
    """The windows on screen, asked for at most once per `_CACHE_SECONDS`.

    Duck-types `overlay.GeometryProvider`'s shape (`is_available()`,
    `window_at()`) without importing it, since `overlay.py` already imports
    `Frame` from this package and importing back would create a cycle.
    """

    # overlay.py's window mode calls window_at() from mouseMoveEvent, i.e.
    # at mouse-move frequency (easily 100+/s) while the user hovers looking
    # for a window to click. Re-running a query that often would make the
    # hover-highlight stutter behind the cursor, so results are cached for
    # a short interval instead. The window list changing
    # (opened/closed/moved) mid-hover a few hundred milliseconds late is not
    # something a user can perceive; a stale cursor is.
    _CACHE_SECONDS = 0.2

    def __init__(self):
        self._cache: list[tuple[str, QRectF]] | None = None
        self._cache_time: float | None = None

    def list_windows(self) -> list[tuple[str, QRectF]]:
        """`(title, absolute logical rect)` for every on-screen window,
        topmost first where the source knows the order. `[]` -- not an
        exception -- when it cannot be asked."""
        now = time.monotonic()
        if (
            self._cache is not None
            and self._cache_time is not None
            and now - self._cache_time < self._CACHE_SECONDS
        ):
            return self._cache
        windows = self._list_windows_uncached()
        self._cache = windows
        self._cache_time = now
        return windows

    def _list_windows_uncached(self) -> list[tuple[str, QRectF]]:
        raise NotImplementedError

    def window_at(self, point: QPointF) -> QRectF | None:
        for _title, rect in self.list_windows():
            if rect.contains(point):
                return rect
        return None

    def window_named_at(self, point: QPointF):
        """`(title, rect)` for the window under `point` -- the hover
        preview names what it is about to take.
        """
        for title, rect in self.list_windows():
            if rect.contains(point):
                return title, rect
        return None

    def browser_viewport(self) -> "tuple[str, QRectF] | None":
        """No browser page this list can point at, unless a provider says
        otherwise.

        Spelled out because `OverlayWindow.__init__` calls this
        unconditionally on every capture and `GeometryProvider`'s own
        default never reaches a class that only duck-types it.

        None is the honest answer as well as the safe one. A window list
        reports whole windows, and the viewport is a window minus its tab
        strip and toolbars -- nothing in it says where the chrome stops.
        Only the Windows provider can answer this. Browser mode greys itself
        out here, which is exactly what `GeometryProvider.browser_viewport`
        documents for a provider that cannot tell.
        """
        return None
