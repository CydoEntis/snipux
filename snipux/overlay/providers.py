"""Where window geometry comes from, for the modes that take a window."""

from __future__ import annotations

from abc import ABC, abstractmethod

from PyQt6.QtCore import QPointF, QRectF


class GeometryProvider(ABC):
    """Source of per-window geometry for window-selection mode.

    X11 can answer this; Wayland compositors generally cannot, per
    CLAUDE.md's platform note. `is_available()` mirrors
    `CaptureBackend.is_available()` in capture.py so the two "can this
    platform do X" checks look the same everywhere they appear. It isn't
    load-bearing for the mode-3 fallback itself — a per-point `window_at()
    is None` already covers "no provider" and "no window here" alike — it's
    exposed so a future mode picker can grey out window mode instead of
    offering a dead option.
    """

    @abstractmethod
    def is_available(self) -> bool:
        """Whether this platform can report window geometry at all."""

    @abstractmethod
    def window_at(self, point: QPointF) -> QRectF | None:
        """Absolute logical rect of the window under `point`, or None."""

    def browser_viewport(self) -> "tuple[str, QRectF] | None":
        """`(tab title, absolute logical rect)` of the frontmost browser's
        page area -- everything below the tab strip and toolbars -- or None
        when there is not one to capture.

        Defaulted to None rather than abstract, the same way
        `window_named_at` is defaulted: a provider that only knows window
        geometry keeps working, and "no browser" and "this platform cannot
        tell" are the same answer to the one caller. Wayland is permanently
        the second case, since a client there cannot enumerate other
        applications' windows at all -- which is why the mode greys itself
        out rather than failing.
        """
        return None

    def active_window(self) -> "tuple[str, QRectF] | None":
        """`(title, absolute logical rect)` of the window the user is in, or
        None when there is not one this platform can name.

        The rect is the frame as the compositor draws it: no drop shadow, no
        invisible resize border, and a maximised window's whole frame.

        Never one of snipux's own windows. That is part of the contract, not
        a filter a caller could apply afterwards: once the chooser is up it
        *is* the focused window. So `OverlayWindow` asks once, before it is
        shown, and a provider asked at any other moment answers None rather
        than naming a window of this process.

        Defaulted to None for `browser_viewport`'s reasons. Wayland cannot
        name another application's window at all, and the mode greys itself
        out there rather than failing.
        """
        return None

    def window_named_at(self, point: QPointF) -> "tuple[str, QRectF] | None":
        """The window under `point` as `(title, rect)`, or None.

        The hover preview names what it is about to take -- "snipux --
        notes -- 1433 x 892" in the handoff -- and a rect alone cannot say
        which of two same-sized windows is under the pointer.

        Defaulted rather than abstract so a provider that only knows
        geometry keeps working: it answers with an empty title, and the
        chip degrades to the size it does know.
        """
        rect = self.window_at(point)
        return None if rect is None else ("", rect)


class UnsupportedGeometryProvider(GeometryProvider):
    """Default provider: reports no windows anywhere.

    This is what makes window mode degrade to plain rectangle dragging
    everywhere until a platform-specific provider (the X11 backend ticket)
    is wired in.
    """

    def is_available(self) -> bool:
        return False

    def window_at(self, point: QPointF) -> QRectF | None:
        return None
