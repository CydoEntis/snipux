"""The outputs, as Hyprland knows them."""

from __future__ import annotations

import json
import subprocess
import time

from PySide6.QtCore import QMargins, QRect
from PySide6.QtGui import QGuiApplication

_ByName = dict[str, QMargins]
_ByOrigin = dict[tuple[int, int], QMargins]


class Monitors:
    """What Hyprland says about each output, asked as rarely as the answer
    allows."""

    # Opening a snip builds one overlay per screen, and each asked Hyprland
    # which output has focus: five identical `hyprctl monitors -j` spawns
    # (~4ms each) before the first window could show. The answer cannot
    # change inside one open, but it must be fresh for the next snip, which
    # is seconds away at the soonest -- so a fraction of a second is the
    # whole lifetime.
    _MAX_AGE_S = 0.5

    # How long one `hyprctl monitors -j` answer is trusted. Long enough that
    # one snip asking for every monitor runs it once; short enough that the
    # next snip asks again. It was cached for the life of the process, and
    # Omarchy starts snipux at login alongside Waybar -- so a snipux that
    # asked before Waybar had reserved its strip kept "nothing reserved"
    # all day, and the chooser hung behind the bar.
    _RESERVED_TTL = 2.0

    def __init__(self):
        self._all: tuple[float, list] | None = None
        self._reserved: tuple[float, _ByName, _ByOrigin] | None = None

    def all(self) -> list:
        """``hyprctl monitors -j`` parsed, shared by every caller within
        `_MAX_AGE_S`. Raises nothing: any failure is an empty list, which every caller already treats as "no answer"."""
        now = time.monotonic()
        cached = self._all
        if cached is not None and now - cached[0] < self._MAX_AGE_S:
            return cached[1]
        monitors: list = []
        try:
            result = subprocess.run(
                ["hyprctl", "monitors", "-j"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if result.returncode == 0:
                parsed = json.loads(result.stdout)
                if isinstance(parsed, list):
                    monitors = parsed
        except (OSError, ValueError, TypeError, subprocess.SubprocessError):
            pass
        self._all = (now, monitors)
        return monitors

    def focused_geometry(self) -> QRect | None:
        """Qt's geometry for the output Hyprland says has focus."""
        try:
            focused_name = next(
                str(monitor["name"])
                for monitor in self.all()
                if monitor.get("focused") and monitor.get("name")
            )
        except (StopIteration, TypeError, AttributeError):
            return None

        for screen in QGuiApplication.screens():
            if screen.name() == focused_name:
                return QRect(screen.geometry())
        return None

    def reserved_margins(self, screen) -> QMargins:
        """Hyprland's ``left, top, right, bottom`` reservation for `screen`.

        Matched by output name, then by position: Qt only learns the
        compositor's name for an output from xdg-output or wl_output v4,
        and without either `screen.name()` matches nothing. Positions are
        both logical layout coordinates, so they agree whenever names do
        not.
        """
        now = time.monotonic()
        cached = self._reserved
        if cached is None or now - cached[0] > self._RESERVED_TTL:
            cached = (now, *self._read_reserved())
            self._reserved = cached
        _, by_name, by_origin = cached
        if screen.name() in by_name:
            return by_name[screen.name()]
        origin = screen.geometry().topLeft()
        return by_origin.get((origin.x(), origin.y()), QMargins())

    def _read_reserved(self) -> tuple[_ByName, _ByOrigin]:
        by_name: _ByName = {}
        by_origin: _ByOrigin = {}
        try:
            for monitor in self.all():
                reserved = monitor.get("reserved")
                if not (
                    isinstance(reserved, list)
                    and len(reserved) == 4
                    and all(isinstance(value, int) for value in reserved)
                ):
                    continue
                margins = QMargins(*reserved)
                if monitor.get("name"):
                    by_name[str(monitor["name"])] = margins
                x, y = monitor.get("x"), monitor.get("y")
                if isinstance(x, int) and isinstance(y, int):
                    by_origin[(x, y)] = margins
        except (ValueError, TypeError, AttributeError):
            pass
        return by_name, by_origin
