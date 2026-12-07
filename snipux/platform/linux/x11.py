"""What the X11 window manager knows that Qt does not pass on."""

from __future__ import annotations

import subprocess

from PySide6.QtCore import QMargins


def _work_area() -> tuple[int, int, int, int] | None:
    """`_NET_WORKAREA`'s left, top, width and height, or None."""
    try:
        result = subprocess.run(
            ["xprop", "-root", "_NET_WORKAREA"],
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    _, _, values = result.stdout.partition("=")
    numbers = []
    for field in values.split(",")[:4]:
        try:
            numbers.append(int(field.strip()))
        except ValueError:
            return None
    if len(numbers) < 4:
        return None
    return tuple(numbers)


def reserved_margins(screen) -> QMargins:
    """`_NET_WORKAREA`'s insets, as they apply to `screen`.

    The property is a single rect for the whole virtual desktop, so it can
    say how much of each of the desktop's edges is spoken for but not which
    monitor shows the bar or the dock. A monitor whose own edge sits on the
    desktop's edge gets that side's inset; one whose edge lies inside the
    work area is already clear of it and gets nothing on that side.

    Two monitors both flush with the desktop's bottom edge would both be
    inset, even though only one carries the dock. That is the harmless
    direction to be wrong in -- chrome drawn a dock's height higher on one
    monitor, against chrome that cannot be clicked at all -- and beats
    guessing from which monitor is primary, since a dock can be moved.

    Shells out to `xprop` and reserves nothing if anything at all goes
    wrong, the same "degrade, never raise" rule `X11WindowGeometryProvider`
    already follows around `wmctrl`.
    """
    area = _work_area()
    if area is None:
        return QMargins()

    # Right and bottom are compared as exclusive edges (x + width), on both
    # sides, so a monitor that ends exactly where the work area ends is
    # inset by nothing rather than by one pixel.
    area_left, area_top, area_width, area_height = area
    geometry = screen.geometry()
    return QMargins(
        max(0, area_left - geometry.x()),
        max(0, area_top - geometry.y()),
        max(0, (geometry.x() + geometry.width()) - (area_left + area_width)),
        max(0, (geometry.y() + geometry.height()) - (area_top + area_height)),
    )
