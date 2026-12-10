"""Window geometry from `xwininfo`, for X11 sessions without `wmctrl`."""

from __future__ import annotations

import re
import shutil

from PySide6.QtCore import QRectF

from .. import screens
from ..session import detect_session_type
from .furniture import is_furniture
from .window_list import WindowList
from .x11_active import active_window
from .x11_query import run_x11_query


class XwininfoWindowGeometryProvider(WindowList):
    """Window geometry from `xwininfo`, for X11 sessions without `wmctrl`.

    Same duck-typed shape as `X11WindowGeometryProvider`, and used only when
    that one cannot run. `wmctrl` is not installed by default on Ubuntu, so
    without this fallback Window mode silently reverted to Region on a stock
    desktop -- the mode was in the menu, picking it did nothing visible, and
    the only clue was a toast. `xwininfo` ships in x11-utils, which a GNOME
    session already pulls in.

    One `xwininfo -root -children` call lists the root's direct children
    with their geometry, which is what a window picker needs. Its output is
    less curated than `wmctrl -lG`: panels, docks and 1x1 helper windows are
    in it too, so anything unmapped or implausibly small is dropped here
    rather than offered as something to capture.
    """

    # Below this, in either axis, a "window" is a helper or an input proxy,
    # not something a user meant to capture.
    _MIN_SIDE = 80

    # Windows that exist but are nobody's idea of a capture target. The
    # compositor's backdrop is the one that actually matters: it spans the
    # whole desktop and sits above everything, so left in the list it would
    # be the answer to every hover.
    _NOT_WINDOWS = frozenset({"mutter guard window"})

    # "     0x3400011 "snipux": ("snipux" "Snipux")  1200x800+100+50  +100+50"
    _LINE_RE = re.compile(
        r'^\s*(0x[0-9a-f]+)\s+(?:"([^"]*)")?.*?'
        r"\s(\d+)x(\d+)\+(-?\d+)\+(-?\d+)\s+\+(-?\d+)\+(-?\d+)\s*$"
    )

    def __init__(self):
        super().__init__()
        # id -> is-it-furniture. A window's type never changes, so this is
        # answered once per window rather than once per pointer move.
        self._furniture_cache: dict[str, bool] = {}

    def is_available(self) -> bool:
        return detect_session_type() == "x11" and shutil.which("xwininfo") is not None

    def _is_furniture(self, win_id: str) -> bool:
        """Whether `win_id` is a desktop or a dock, per `_NET_WM_WINDOW_TYPE`.

        Cached per window id for the life of this provider rather than
        re-asked on every refresh: a window's *type* does not change, and
        `list_windows()` is called on every pointer move in Window mode, so
        an uncached `xprop` per window would be a dozen subprocesses a
        frame.

        Not gated on the window's size, which is what the first attempt at
        this did -- "only ask about windows big enough to be a desktop"
        compares against `screens.all_screens()`, and under
        `QT_QPA_PLATFORM=offscreen` that is a single fake 800x800 screen.
        The guard silently never matched, so the filter it guarded never
        ran, and the check that proved it worked was run offscreen too.
        """
        cached = self._furniture_cache.get(win_id)
        if cached is not None:
            return cached
        answer = self._query_is_furniture(win_id)
        self._furniture_cache[win_id] = answer
        return answer

    @staticmethod
    def _query_is_furniture(win_id: str) -> bool:
        if shutil.which("xprop") is None:
            return False
        output = run_x11_query(["xprop", "-id", win_id, "_NET_WM_WINDOW_TYPE"])
        return output is not None and is_furniture(output)

    @staticmethod
    def _managed_window_ids() -> set[str] | None:
        """Window ids the window manager considers *applications*, from
        EWMH's `_NET_CLIENT_LIST`, or None if it cannot be read.

        `xwininfo -root -children` lists every direct child of the root,
        which is a far wider net than "windows a user might capture": on a
        stock GNOME desktop it returns the three `Desktop Icons` windows
        (one per monitor, each covering its whole monitor -- so hovering
        empty desktop offered the desktop itself, top bar included), 200x200
        helper windows named after their app, and windows that are not
        currently on screen at all. Reported as "why is it showing this
        region as a window? its not a window".

        None, not an empty set, when the property is missing: a window
        manager that does not publish it is not one where every window is
        unmanaged, so the caller keeps its own weaker filtering rather than
        concluding there is nothing to pick.
        """
        if shutil.which("xprop") is None:
            return None
        output = run_x11_query(["xprop", "-root", "_NET_CLIENT_LIST"])
        if output is None:
            return None
        ids = set(re.findall(r"0x[0-9a-f]+", output))
        # Normalised: xprop pads to 0x0240011e where xwininfo prints
        # 0x240011e, and comparing the two spellings finds nothing at all.
        found = {f"0x{int(value, 16):x}" for value in ids}
        return found or None

    def _list_windows_uncached(self) -> list[tuple[str, QRectF]]:
        if shutil.which("xwininfo") is None:
            return []
        output = run_x11_query(["xwininfo", "-root", "-children"])
        if output is None:
            return []

        desktop = screens.virtual_desktop_geometry()
        managed = self._managed_window_ids()
        windows = [
            window
            for line in output.splitlines()
            if (window := self._pickable(line, managed, desktop)) is not None
        ]
        # Reversed: xwininfo lists children bottom-of-stack first, and
        # `window_at` takes the first match, which must be the topmost.
        windows.reverse()
        return windows

    def _pickable(
        self, line: str, managed: "set[str] | None", desktop: QRectF
    ) -> "tuple[str, QRectF] | None":
        """`(title, rect)` for one line of the listing, where it is a window
        somebody could mean to capture."""
        match = self._LINE_RE.match(line)
        if match is None:
            return None
        win_id, title, width, height, _x, _y, abs_x, abs_y = match.groups()
        if managed is not None and f"0x{int(win_id, 16):x}" not in managed:
            return None
        rect = QRectF(float(abs_x), float(abs_y), float(width), float(height))
        if rect.width() < self._MIN_SIDE or rect.height() < self._MIN_SIDE:
            return None
        if (title or "") in self._NOT_WINDOWS:
            return None
        # A window the exact size of the whole virtual desktop is the
        # compositor's own backdrop, not something anybody meant to
        # capture -- and offered as a pick it would swallow every real
        # window behind it, since it is on top of all of them.
        if rect.contains(desktop) or rect == desktop:
            return None
        if self._is_furniture(win_id):
            return None
        return title or "", rect

    def active_window(self) -> "tuple[str, QRectF] | None":
        """The focused window, from `x11_active`. Spelled out for
        `browser_viewport`'s reason: the ABC's default never reaches a class
        that duck-types it.
        """
        return active_window()
