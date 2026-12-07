"""The monitors, in absolute logical virtual-desktop coordinates."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QGuiApplication


class Screens:
    """`fixed` is for tests, which inject synthetic rects rather than depend
    on real screens under an offscreen platform."""

    def __init__(self, fixed: list[QRectF] | None = None):
        self._fixed = fixed

    def geometries(self) -> list[QRectF]:
        if self._fixed is not None:
            return self._fixed
        return [QRectF(screen.geometry()) for screen in QGuiApplication.screens()]
