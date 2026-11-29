"""The running session's watermark, and the overlay's controls for it."""

from __future__ import annotations

from snipux.watermark import WatermarkChoice

# The module's rather than a window's: every snip builds a new
# `OverlayWindow`, and this is what outlives them.
watermark_session = WatermarkChoice()
