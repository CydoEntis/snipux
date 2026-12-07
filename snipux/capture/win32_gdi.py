"""Capturing on Windows with one GDI blit of the whole virtual screen."""

from __future__ import annotations

import ctypes

from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage

from snipux import platform

from . import screens, win32_screens
from .composite import frame_from_screen_images
from .frame import Frame
from .registry import CaptureBackend
from .win32_blit import top_down_header


class Win32GdiBackend(CaptureBackend):
    """Fallback for Windows when Qt's own `grabWindow` doesn't cover the
    whole virtual desktop -- goes straight to the Win32 GDI API via
    `ctypes` instead. Stdlib, not a new dependency; see CLAUDE.md on why
    that distinction matters here.

    One `BitBlt` from the desktop DC, sized and positioned by
    `GetSystemMetrics(SM_*VIRTUALSCREEN)`, grabs every monitor's pixels in
    a single call -- the OS handing back the whole virtual desktop at
    once, rather than one grab per monitor composited afterwards
    client-side the way the qt-native backend does.

    The resulting image's *physical* pixel size can differ from Qt's own
    logical geometry under display scaling; `Frame.crop()` already
    tolerates exactly that mismatch (see its own docstring), so logical
    origin/size here are still taken from `screens.virtual_desktop_geometry()`,
    same as every shell-out backend in this file — not trusted from GDI's
    own physical-pixel numbers, which have no notion of Qt's logical space.
    """

    _SM_XVIRTUALSCREEN = 76
    _SM_YVIRTUALSCREEN = 77
    _SM_CXVIRTUALSCREEN = 78
    _SM_CYVIRTUALSCREEN = 79
    _SRCCOPY = 0x00CC0020

    def name(self) -> str:
        return "win32-gdi"

    def is_available(self) -> bool:
        return platform.is_windows()

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else "not running on Windows"

    def is_unnoticed(self) -> bool:
        return True

    def needs_ui_thread(self) -> bool:
        return False

    def capture(self) -> Frame:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32

        width = user32.GetSystemMetrics(self._SM_CXVIRTUALSCREEN)
        height = user32.GetSystemMetrics(self._SM_CYVIRTUALSCREEN)
        phys_x = user32.GetSystemMetrics(self._SM_XVIRTUALSCREEN)
        phys_y = user32.GetSystemMetrics(self._SM_YVIRTUALSCREEN)
        if width <= 0 or height <= 0:
            raise RuntimeError("win32-gdi: GetSystemMetrics reported an empty virtual screen")

        screen_dc = user32.GetDC(0)
        if not screen_dc:
            raise RuntimeError("win32-gdi: GetDC(0) failed")
        try:
            image = self._blit_to_image(gdi32, screen_dc, phys_x, phys_y, width, height)
        finally:
            # Ours to release: GetDC(0) hands back a shared DC to the whole
            # screen, not one this call owns, and leaking it degrades every
            # other app's drawing until the process exits.
            user32.ReleaseDC(0, screen_dc)

        if image.isNull():
            raise RuntimeError("win32-gdi: produced an unreadable image")

        if screens.differ_in_scale():
            return self._split_by_monitor(image, QPointF(phys_x, phys_y))

        virtual_rect = screens.virtual_desktop_geometry()
        return Frame(
            image=image,
            logical_origin=virtual_rect.topLeft(),
            logical_size=virtual_rect.size(),
        )

    def _split_by_monitor(self, image: QImage, image_origin_physical: QPointF) -> Frame:
        """Cut the one physical-pixel blit into each monitor's native image
        and pair it with that screen's logical rect.

        Needed only when screens differ in scale: the blit is physical
        pixels throughout, and Qt's logical union is no uniform division of
        it then (screens keep their native top-left, sizes shrink by each
        one's own scale), so pairing the whole blit with that union -- as
        the uniform case does -- would put every crop in the wrong place.
        Raises when the monitors cannot be matched to Qt's screens with
        confidence, so the registry reports this backend as failed rather
        than handing back a frame that looks right and crops wrong.
        """
        mapping = win32_screens.monitor_map()
        if not mapping:
            raise RuntimeError(
                "win32-gdi: screens differ in scale and the monitors could not be "
                "matched to Qt's screens"
            )
        shots = []
        for physical, logical, _scale in mapping:
            # Physical virtual-screen coords -> pixels of this blit.
            in_image = physical.translated(-image_origin_physical).toRect()
            shots.append((logical, image.copy(in_image)))
        return frame_from_screen_images(shots)

    def _blit_to_image(self, gdi32, screen_dc, x, y, width, height) -> QImage:
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
        old_bitmap = gdi32.SelectObject(mem_dc, bitmap)
        try:
            if not gdi32.BitBlt(mem_dc, 0, 0, width, height, screen_dc, x, y, self._SRCCOPY):
                raise RuntimeError("win32-gdi: BitBlt failed")

            header = top_down_header(width, height)
            buffer = ctypes.create_string_buffer(width * height * 4)
            if not gdi32.GetDIBits(mem_dc, bitmap, 0, height, buffer, ctypes.byref(header), 0):
                raise RuntimeError("win32-gdi: GetDIBits failed")

            # .copy(): QImage(buffer, ...) only aliases the buffer, which
            # goes out of scope (and can be freed) once this method
            # returns -- the Frame this builds must own its own pixels.
            return QImage(
                buffer, width, height, width * 4, QImage.Format.Format_RGB32
            ).copy()
        finally:
            gdi32.SelectObject(mem_dc, old_bitmap)
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(mem_dc)
