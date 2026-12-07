"""Making the first snip after launch as quick as every later one."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QSizeF
from PySide6.QtGui import QImage

from snipux.capture import BackendRegistry, Frame, GeometryProvider
from snipux.overlay import OverlayWindow


def build_an_unseen_overlay(
    registry: BackendRegistry, geometry_provider: GeometryProvider
) -> None:
    """The first overlay of a process pays for things the rest reuse: the
    first native window Qt creates on this platform, the toolbar's
    icons, the stylesheets every bar parses. Measured on Windows, the
    first snip after launch took about 250 ms to open and the ones
    after it about 120; with this done at startup the first matches
    the rest. It costs about 100 ms once, when nothing is waiting.

    Nothing is captured for it -- the overlay is built over a blank
    frame, never shown, and closed.
    """
    blank = QImage(64, 64, QImage.Format.Format_RGB32)
    blank.fill(0)
    overlay = OverlayWindow(
        Frame(image=blank, logical_origin=QPointF(0, 0), logical_size=QSizeF(64, 64)),
        hints_enabled=False,
        geometry_provider=geometry_provider,
        registry=registry,
    )
    # The native window and one full paint are what the first real
    # overlay would otherwise be the one to wait for.
    overlay.winId()
    overlay.grab()
    overlay.close()
    overlay.deleteLater()
