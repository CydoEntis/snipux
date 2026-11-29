"""The GDI structures and the one-rect blit the Windows backends grab with."""

from __future__ import annotations

import ctypes


class BitmapInfoHeader(ctypes.Structure):
    """Win32 `BITMAPINFOHEADER`, just enough of it for `GetDIBits()` below
    -- ctypes has no symbolic version of this struct built in."""

    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


# SRCCOPY | CAPTUREBLT -- what Qt's own grabWindow passes, so layered
# windows are in the picture exactly as they are for qt-native.
_GDI_SRCCOPY_CAPTUREBLT = 0x40CC0020


def _gdi_libraries():
    """`(user32, gdi32)` with the prototypes `grab_rect` needs.

    Declared on private `WinDLL` instances because a handle is pointer-sized
    and ctypes' default `c_int` conversion truncates one on 64-bit Windows.
    """
    user32 = ctypes.WinDLL("user32")
    gdi32 = ctypes.WinDLL("gdi32")
    handle = ctypes.c_void_p
    user32.GetDC.restype, user32.GetDC.argtypes = handle, [handle]
    user32.ReleaseDC.argtypes = [handle, handle]
    gdi32.CreateCompatibleDC.restype, gdi32.CreateCompatibleDC.argtypes = handle, [handle]
    gdi32.CreateDIBSection.restype = handle
    gdi32.CreateDIBSection.argtypes = [
        handle, ctypes.c_void_p, ctypes.c_uint,
        ctypes.POINTER(ctypes.c_void_p), handle, ctypes.c_uint32,
    ]
    gdi32.SelectObject.restype, gdi32.SelectObject.argtypes = handle, [handle, handle]
    gdi32.BitBlt.argtypes = [
        handle, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        handle, ctypes.c_int, ctypes.c_int, ctypes.c_uint32,
    ]
    gdi32.DeleteObject.argtypes = [handle]
    gdi32.DeleteDC.argtypes = [handle]
    return user32, gdi32


def top_down_header(width: int, height: int) -> BitmapInfoHeader:
    """A 32-bit uncompressed header for rows in QImage's own order."""
    header = BitmapInfoHeader()
    header.biSize = ctypes.sizeof(BitmapInfoHeader)
    header.biWidth = width
    # Negative: a top-down DIB, matching QImage's own row order -- without
    # this the image comes back upside down.
    header.biHeight = -height
    header.biPlanes = 1
    header.biBitCount = 32
    header.biCompression = 0  # BI_RGB
    return header


def grab_rect(x: int, y: int, width: int, height: int) -> bytes:
    """One `BitBlt` of a physical-pixel screen rect, as top-down BGRX bytes.

    Safe to call from several threads at once: every handle here is made
    and released inside the call, and ctypes drops the GIL for the blit.
    """
    user32, gdi32 = _gdi_libraries()
    screen_dc = user32.GetDC(None)
    if not screen_dc:
        raise RuntimeError("win32-monitors: GetDC(0) failed")
    mem_dc = bitmap = None
    try:
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        header = top_down_header(width, height)
        bits = ctypes.c_void_p()
        # A DIB section rather than CreateCompatibleBitmap + GetDIBits: the
        # blit lands straight in memory this process can read, which is one
        # full copy of the monitor fewer.
        bitmap = gdi32.CreateDIBSection(
            screen_dc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0
        )
        if not mem_dc or not bitmap or not bits:
            raise RuntimeError("win32-monitors: could not create a bitmap to grab into")
        old_bitmap = gdi32.SelectObject(mem_dc, bitmap)
        try:
            if not gdi32.BitBlt(
                mem_dc, 0, 0, width, height, screen_dc, x, y, _GDI_SRCCOPY_CAPTUREBLT
            ):
                raise RuntimeError("win32-monitors: BitBlt failed")
            return ctypes.string_at(bits, width * height * 4)
        finally:
            gdi32.SelectObject(mem_dc, old_bitmap)
    finally:
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if mem_dc:
            gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)
