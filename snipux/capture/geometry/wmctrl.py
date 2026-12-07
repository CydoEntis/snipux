"""Window geometry from `wmctrl`, for X11 sessions that have it."""

from __future__ import annotations

import shutil

from PySide6.QtCore import QRectF

from ..session import detect_session_type
from .window_list import WindowList
from .x11_active import active_window
from .x11_query import run_x11_query


class X11WindowGeometryProvider(WindowList):
    """Real per-window geometry source for X11's window-selection mode.

    wmctrl -lG's output order isn't a guaranteed stacking order, so
    `window_at()` is "first match" here, not "topmost match" — a real
    limitation, not a silent claim of correctness it can't back up.
    """

    def _list_windows_uncached(self) -> list[tuple[str, QRectF]]:
        """One shelled-out `wmctrl -lG` call, not one process per window.
        Returns `[]` — not an exception — when `wmctrl` is missing or fails,
        consistent with CLAUDE.md's "a backend that fails must not stop the
        next one" applied to this provider too.
        """
        if shutil.which("wmctrl") is None:
            return []
        output = run_x11_query(["wmctrl", "-lG"])
        if output is None:
            return []

        windows = []
        for line in output.splitlines():
            # Columns: id desktop x y width height host title... — capped
            # split count so a title containing spaces survives intact
            # instead of being chopped into extra fields.
            fields = line.split(None, 7)
            if len(fields) < 8:
                continue
            _win_id, _desktop, x, y, width, height, _host, title = fields
            try:
                rect = QRectF(float(x), float(y), float(width), float(height))
            except ValueError:
                continue
            windows.append((title, rect))
        return windows

    def is_available(self) -> bool:
        # Mirrors CaptureBackend.is_available()'s shape intentionally, per
        # overlay.GeometryProvider's docstring.
        return detect_session_type() == "x11" and shutil.which("wmctrl") is not None

    def active_window(self) -> "tuple[str, QRectF] | None":
        """The focused window, from `x11_active` rather than from
        `wmctrl -lG`. `wmctrl` reports the client window, which leaves out
        a server-side title bar and keeps a client-drawn shadow, and this
        mode promises the frame as the compositor draws it.
        """
        return active_window()
