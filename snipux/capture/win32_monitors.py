"""Capturing on Windows with every monitor grabbed at the same time."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QPointF, QRect, QRectF
from PySide6.QtGui import QImage, QPainter

from snipux import platform

from . import screens, win32_blit, win32_screens
from .composite import frame_from_screen_images
from .frame import Frame
from .registry import CaptureBackend


class Win32MonitorsBackend(CaptureBackend):
    """Every monitor grabbed at the same time, one `BitBlt` per thread.

    Reading a monitor back from the compositor is the whole cost of a
    Windows capture, and it is paid per monitor. Measured on a desk of three
    2560x1440 monitors: qt-native's three `grabWindow` calls, one after the
    other, 75-87 ms; one `BitBlt` of the whole virtual screen, 68 ms; three
    blits on three threads, 34 ms. That is most of the wait between the
    shortcut and the overlay, so this is tried first.

    The grab is still one instant, before any selection -- the threads are
    how it is taken, not when.

    Needs each monitor's physical rect paired with its logical one, which
    `win32_screens.monitor_map` builds and verifies. When
    that map is not available this raises, and the registry moves on to
    qt-native rather than guessing.
    """

    def name(self) -> str:
        return "win32-monitors"

    def is_available(self) -> bool:
        return platform.is_windows()

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "not running on Windows"

    def is_unnoticed(self) -> bool:
        return True

    def needs_ui_thread(self) -> bool:
        return False

    def capture(self) -> Frame:
        mapping = win32_screens.monitor_map()
        if not mapping:
            raise RuntimeError(
                "win32-monitors: the monitors could not be matched to Qt's screens"
            )
        physical_rects = [physical.toRect() for physical, _logical, _scale in mapping]
        # Held until the frame is built: each QImage below only aliases its
        # bytes, which saves copying every monitor a second time.
        grabbed = self._grab_all(physical_rects)
        shots = [
            (
                logical,
                QImage(
                    pixels, rect.width(), rect.height(), rect.width() * 4,
                    QImage.Format.Format_RGB32,
                ),
            )
            for (_physical, logical, _scale), rect, pixels in zip(
                mapping, physical_rects, grabbed
            )
        ]
        if screens.differ_in_scale():
            # .copy(): these images outlive `grabbed` as the screen frames.
            return frame_from_screen_images(
                [(logical, image.copy()) for logical, image in shots]
            )
        return self._composite(shots)

    def _grab_all(self, physical_rects: "list[QRect]") -> list[bytes]:
        def grab(rect: QRect) -> bytes:
            return win32_blit.grab_rect(rect.x(), rect.y(), rect.width(), rect.height())

        if len(physical_rects) == 1:
            return [grab(physical_rects[0])]
        with ThreadPoolExecutor(max_workers=len(physical_rects)) as pool:
            return list(pool.map(grab, physical_rects))

    @staticmethod
    def _composite(shots: "list[tuple[QRectF, QImage]]") -> Frame:
        """One image of the whole virtual desktop, each monitor's physical
        pixels placed at its logical rect times the one scale they share."""
        virtual_rect = screens.virtual_desktop_geometry()
        origin = virtual_rect.topLeft()
        ratio = screens.primary_ratio()
        image = QImage(
            round(virtual_rect.width() * ratio),
            round(virtual_rect.height() * ratio),
            QImage.Format.Format_RGB32,
        )
        # Monitors need not tile the union; what none covers stays black.
        image.fill(0)
        painter = QPainter(image)
        for logical, shot in shots:
            painter.drawImage(
                QPointF(
                    (logical.x() - origin.x()) * ratio,
                    (logical.y() - origin.y()) * ratio,
                ),
                shot,
            )
        # Closed before the Frame is built, per CLAUDE.md.
        painter.end()
        return Frame(image=image, logical_origin=origin, logical_size=virtual_rect.size())
