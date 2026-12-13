"""Window geometry from KWin, on Plasma's Wayland session, through a script
KWin runs for us (`kwin_script`)."""

from __future__ import annotations

import os
import time

from PySide6.QtCore import QRectF

from snipux import log

from ..session import detect_session_type, on_kde_plasma
from . import kwin_script
from .window_list import WindowList

# Every window a person could mean, topmost first, and the active one. KWin
# 6 names the active window `activeWindow` and its windows' desktops
# `desktops`; KWin 5 said `activeClient` and `desktop`, and both are read so
# a Plasma 5 Wayland session answers too. Coordinates are KWin's logical
# ones, the space Qt reports screens in.
_SCRIPT = """
var snipuxPid = %(pid)d;
function snipuxSame(a, b) {
    return a === b || (a && b && a.id !== undefined && a.id === b.id);
}
function snipuxOnThisDesktop(w) {
    if (w.onAllDesktops) return true;
    if (w.desktops !== undefined) {
        for (var i = 0; i < w.desktops.length; i++)
            if (snipuxSame(w.desktops[i], workspace.currentDesktop)) return true;
        return false;
    }
    return w.desktop === workspace.currentDesktop || w.desktop === -1;
}
function snipuxOnThisActivity(w) {
    var activities = w.activities || [];
    return activities.length === 0 || activities.indexOf(workspace.currentActivity) >= 0;
}
function snipuxShown(w) {
    return !!w && (w.normalWindow || w.dialog) && !w.minimized && !w.hidden
        && w.pid !== snipuxPid && w.resourceClass !== "snipux"
        && snipuxOnThisDesktop(w) && snipuxOnThisActivity(w);
}
function snipuxEntry(w) {
    var g = w.frameGeometry || w.geometry;
    return {title: String(w.caption || w.resourceClass || ""),
            x: g.x, y: g.y, width: g.width, height: g.height};
}
var snipuxWindows = [];
var snipuxOrder = workspace.stackingOrder;
for (var i = snipuxOrder.length - 1; i >= 0; i--)
    if (snipuxShown(snipuxOrder[i])) snipuxWindows.push(snipuxEntry(snipuxOrder[i]));
var snipuxActive = workspace.activeWindow !== undefined
    ? workspace.activeWindow : workspace.activeClient;
"""
_ANSWER = (
    "{windows: snipuxWindows, "
    "active: snipuxShown(snipuxActive) ? snipuxEntry(snipuxActive) : null}"
)


def _window(entry) -> tuple[str, QRectF] | None:
    try:
        width, height = float(entry["width"]), float(entry["height"])
        if width <= 0 or height <= 0:
            return None
        rect = QRectF(float(entry["x"]), float(entry["y"]), width, height)
        return str(entry.get("title") or "Window"), rect
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


class KWinWindowGeometryProvider(WindowList):
    """The windows KWin knows of, asked once for both the list and the
    active window."""

    # A snip's windows cannot move: the frozen frame covers them. One
    # answer serves the whole hover, and the next snip asks again.
    _CACHE_SECONDS = 1.0

    def __init__(self, run=kwin_script.run):
        super().__init__()
        self._run = run
        self._asked: tuple[float, dict] | None = None
        self._told_why = False

    def is_available(self) -> bool:
        return detect_session_type() == "wayland" and on_kde_plasma()

    def _answer(self) -> dict:
        now = time.monotonic()
        if self._asked is not None and now - self._asked[0] < self._CACHE_SECONDS:
            return self._asked[1]
        answer = self._ask()
        self._asked = (now, answer)
        return answer

    def _ask(self) -> dict:
        try:
            answer = self._run(_SCRIPT % {"pid": os.getpid()}, _ANSWER)
        except kwin_script.KWinScriptError as problem:
            self._say_why(problem)
            return {}
        return answer if isinstance(answer, dict) else {}

    def _say_why(self, problem: Exception) -> None:
        if not self._told_why:
            self._told_why = True
            log.note(f"Note: KWin could not be asked where the windows are: {problem}")

    def _list_windows_uncached(self) -> list[tuple[str, QRectF]]:
        entries = self._answer().get("windows")
        if not isinstance(entries, list):
            return []
        return [found for entry in entries if (found := _window(entry)) is not None]

    def active_window(self) -> tuple[str, QRectF] | None:
        entry = self._answer().get("active")
        return _window(entry) if isinstance(entry, dict) else None
