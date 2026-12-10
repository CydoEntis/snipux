"""Window geometry from Hyprland's IPC, on its Wayland session."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time

from PySide6.QtCore import QRectF

from ..session import detect_session_type
from .window_list import WindowList


class HyprlandWindowGeometryProvider(WindowList):
    """Window geometry from Hyprland's IPC on its Wayland session."""

    # One snip builds an overlay per screen and each asked for the active
    # window -- three identical `hyprctl activewindow` spawns. They all run
    # within a few tens of milliseconds, before snipux is on screen, so one
    # answer is shared for a moment; the next snip is seconds away.
    _ACTIVE_CACHE_SECONDS = 0.25

    def __init__(self):
        super().__init__()
        self._active_cache: tuple[float, object] | None = None

    def is_available(self) -> bool:
        desktops = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
        return (
            detect_session_type() == "wayland"
            and ("hyprland" in desktops or bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")))
            and shutil.which("hyprctl") is not None
        )

    @staticmethod
    def _query(command: str):
        try:
            result = subprocess.run(
                ["hyprctl", command, "-j"],
                check=True,
                capture_output=True,
                text=True,
                timeout=2,
            )
            return json.loads(result.stdout)
        except (OSError, ValueError, TypeError, subprocess.SubprocessError):
            return None

    @staticmethod
    def _entry(entry) -> tuple[str, QRectF] | None:
        try:
            if (
                not entry.get("mapped", True)
                or entry.get("hidden", False)
                or entry.get("visible") is False
                or entry.get("class") in {"snipux", "org.omarchy.screensaver"}
            ):
                return None
            x, y = entry["at"]
            width, height = entry["size"]
            if width <= 0 or height <= 0:
                return None
            return str(entry.get("title") or entry.get("class") or "Window"), QRectF(
                float(x), float(y), float(width), float(height)
            )
        except (KeyError, TypeError, ValueError):
            return None

    def _list_windows_uncached(self) -> list[tuple[str, QRectF]]:
        entries = self._query("clients")
        if not isinstance(entries, list):
            return []
        return [
            found
            for entry in sorted(entries, key=lambda item: item.get("focusHistoryID", 999999))
            if (found := self._entry(entry)) is not None
        ]

    def active_window(self) -> "tuple[str, QRectF] | None":
        now = time.monotonic()
        if (
            self._active_cache is not None
            and now - self._active_cache[0] < self._ACTIVE_CACHE_SECONDS
        ):
            return self._active_cache[1]
        entry = self._query("activewindow")
        found = self._entry(entry) if isinstance(entry, dict) and entry else None
        self._active_cache = (now, found)
        return found
