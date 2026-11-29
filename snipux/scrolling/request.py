"""What was asked for when a region was framed to be scrolled."""

from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtCore import QRectF

from snipux.shapes import Watermark


@dataclass(frozen=True)
class ScrollRequest:
    # Absolute logical virtual-desktop coordinates.
    region: QRectF
    # The chooser's answer to what happens afterwards.
    outcome: str
    hide_sensitive: bool = False
    watermark: Watermark | None = None
