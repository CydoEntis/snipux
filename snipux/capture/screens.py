"""The screens Qt reports, in absolute logical coordinates.

The one place in this package that asks Qt, so every backend reports the
same virtual desktop and a test replaces it once.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QGuiApplication


def all_screens() -> list:
    return QGuiApplication.screens()


def primary_ratio() -> float:
    """The primary screen's physical pixels per logical one."""
    return QGuiApplication.primaryScreen().devicePixelRatio()


def virtual_desktop_geometry() -> QRectF:
    """Union of every screen's logical geometry, in absolute logical coords."""
    union: QRectF | None = None
    for screen in all_screens():
        geometry = QRectF(screen.geometry())
        union = geometry if union is None else union.united(geometry)
    return union if union is not None else QRectF()


def differ_in_scale() -> bool:
    """Whether the screens Qt reports do not all share one devicePixelRatio
    -- the case a single composited image at one ratio cannot represent."""
    return len({screen.devicePixelRatio() for screen in all_screens()}) > 1
