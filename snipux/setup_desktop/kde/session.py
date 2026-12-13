"""Whether this is a KDE Plasma session, read from the environment each time."""

from __future__ import annotations

import os


def is_kde_session() -> bool:
    """Plasma names itself `KDE` in `XDG_CURRENT_DESKTOP`, on Wayland and X11
    alike, and has set `KDE_FULL_SESSION` since KDE 3 for whatever reads
    only that."""
    desktops = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
    return "kde" in desktops or os.environ.get("KDE_FULL_SESSION", "").lower() == "true"
