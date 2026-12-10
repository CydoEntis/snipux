"""Win32's monitors matched to Qt's screens, and rects mapped from one's
physical pixels to the other's logical ones.
"""

from __future__ import annotations

import ctypes

from PySide6.QtCore import QRectF

from snipux import platform

from . import screens
from .win32_structs import MonitorInfoExW


def pair_monitors_with_screens(
    monitors: "list[tuple[QRectF, float]]", logical_rects: "list[QRectF]"
) -> "list[tuple[QRectF, QRectF, float]]":
    """Pair each Win32 monitor `(physical rect, scale)` with the logical
    rect of the Qt screen showing it, or `[]` when a pair fails to verify.

    Paired by **top-left corner** where every screen has a monitor at its
    own: Qt scales a screen's size but leaves its origin where Windows put
    it. That matters for two monitors of the same size, which pass the size
    check either way round -- and Qt lists the primary first while
    `EnumDisplayMonitors` uses the system's order, so paired by index their
    pixels could land on each other's screens. Where the corners do not
    line up for every screen, the lists are paired by index as before.

    Either way each pair is then verified by size, rounded: a 150% scale
    on an odd pixel count does not divide evenly and Qt rounds too, so a
    pixel of disagreement is arithmetic, not a mismatched monitor.
    """
    if not monitors or len(monitors) != len(logical_rects):
        return []
    by_corner = {
        (round(physical.x()), round(physical.y())): (physical, scale)
        for physical, scale in monitors
    }
    corners = [(round(screen.x()), round(screen.y())) for screen in logical_rects]
    if len(by_corner) == len(monitors) and all(c in by_corner for c in corners):
        ordered = [by_corner[corner] for corner in corners]
    else:
        ordered = monitors
    mapping: list[tuple[QRectF, QRectF, float]] = []
    for (physical, scale), logical in zip(ordered, logical_rects):
        if (
            round(physical.width() / scale) != round(logical.width())
            or round(physical.height() / scale) != round(logical.height())
        ):
            return []
        mapping.append((physical, logical, scale))
    return mapping


def monitor_map() -> "list[tuple[QRectF, QRectF, float]]":
    """`[(physical monitor rect, logical screen rect, scale)]`, or `[]`
    when the two cannot be matched up with confidence.

    Everything Win32 reports here -- `GetWindowRect`,
    `DwmGetWindowAttribute`, `GetMonitorInfoW` -- is in **physical**
    pixels, because Qt6 makes this process per-monitor DPI aware
    (measured: `GetProcessDpiAwareness` answers
    `PER_MONITOR_DPI_AWARE`). `GeometryProvider` promises **logical**
    rects. At 100% scaling the two are numerically identical, which is
    why this went unnoticed -- the development desk is three monitors
    at 96 DPI, so every rect was right by coincidence.

    The map is built rather than computed from a formula, and then
    checked. Qt's logical layout is not a simple global divide once
    monitors differ in scale, so each Win32 monitor is paired with a
    `QScreen` and the pair is *verified*: the monitor's physical size
    divided by its own DPI scale must equal that screen's logical size
    (`pair_monitors_with_screens`, which also says how they are
    paired).

    `[]` when any pair fails to verify, when the DPI cannot be read, or
    when the counts differ. `to_logical` then returns rects unchanged,
    which is exactly today's behaviour: a guess would be worse than the
    identity, and the identity is already correct everywhere the scales
    are 1.0.
    """
    if not platform.is_windows():
        return []
    try:
        user32 = ctypes.windll.user32
        shcore = ctypes.windll.shcore
    except (AttributeError, OSError):
        return []

    handles = _monitor_handles(user32)
    logical_rects = [QRectF(screen.geometry()) for screen in screens.all_screens()]
    if not handles or len(handles) != len(logical_rects):
        return []

    monitors: list[tuple[QRectF, float]] = []
    for handle in handles:
        monitor = _monitor_rect_and_scale(user32, shcore, handle)
        if monitor is None:
            return []
        monitors.append(monitor)
    return pair_monitors_with_screens(monitors, logical_rects)


def _monitor_handles(user32) -> list:
    handles: list = []

    def _visit(handle, _hdc, _rect, _lparam) -> bool:
        handles.append(handle)
        return True

    monitor_proc = ctypes.WINFUNCTYPE(
        ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p,
    )(_visit)
    user32.EnumDisplayMonitors(None, None, monitor_proc, 0)
    return handles


def _monitor_rect_and_scale(user32, shcore, handle) -> "tuple[QRectF, float] | None":
    """A monitor's rect in physical pixels and its scale, or None when
    Windows cannot say."""
    info = MonitorInfoExW()
    info.cbSize = ctypes.sizeof(MonitorInfoExW)
    if not user32.GetMonitorInfoW(handle, ctypes.byref(info)):
        return None
    dpi_x, dpi_y = ctypes.c_uint(), ctypes.c_uint()
    # MDT_EFFECTIVE_DPI (0): the scale the user actually set, which
    # is what Qt divides by -- not the panel's raw DPI.
    if shcore.GetDpiForMonitor(handle, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) != 0:
        return None
    if dpi_x.value <= 0:
        return None
    rect = info.rcMonitor
    return (
        QRectF(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top),
        dpi_x.value / 96.0,
    )


def to_logical(physical: QRectF, mapping=None) -> QRectF:
    """A physical-pixel rect -> the absolute logical rect this class
    promises. Unchanged when there is no verified map to use.

    Mapped against the monitor the rect's **centre** falls on, so a
    window straddling a bezel resolves to one monitor rather than being
    stretched between two scales. Straddling monitors at different
    scales has no single correct answer; the one the window is mostly
    on is the useful one.

    `mapping` is injectable so the conversion can be tested at scales
    this machine does not have -- the whole bug is that it is invisible
    at 1.0, so a test that could only run at 1.0 would prove nothing.
    """
    mapping = monitor_map() if mapping is None else mapping
    if not mapping:
        return physical
    centre = physical.center()
    for monitor, logical, scale in mapping:
        if monitor.contains(centre):
            return QRectF(
                logical.x() + (physical.x() - monitor.x()) / scale,
                logical.y() + (physical.y() - monitor.y()) / scale,
                physical.width() / scale,
                physical.height() / scale,
            )
    return physical
