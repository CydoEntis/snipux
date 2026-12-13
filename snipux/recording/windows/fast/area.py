"""Where on which monitor `ddagrab` is to grab, for a rect snipux records.

Three spaces meet here, and every name says which it is in:

* the rect, in absolute **logical** virtual-desktop coordinates
  (`RecordingBackend.start()`);
* each monitor, in **physical** virtual-desktop pixels, as DXGI lists them
  (`platform/windows/dxgi_outputs.py`) -- what picks `output_idx`;
* the grab, in **physical pixels from the monitor's own top-left corner** --
  `ddagrab`'s `offset_x`, `offset_y` and `video_size`.

Qt scales a screen's size by its scale but leaves its corner where Windows
put it (`capture/win32_screens.py`), so the screen's physical corner is the
one Win32 pairs with it, or its logical corner where there is no pairing.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF
from PySide6.QtGui import QGuiApplication

from ..crop import rect_to_screen_pixels, screen_for_rect


@dataclass(frozen=True)
class Area:
    """`output` is `ddagrab`'s `output_idx`; the rest is in physical pixels
    from that monitor's top-left corner."""

    output: int
    x: int
    y: int
    width: int
    height: int
    # The whole monitor, so neither offsets nor a size need be given.
    whole: bool = False


def output_index(outputs, corner_px: tuple[int, int]) -> int | None:
    """Which of `outputs` (physical virtual-desktop rects, `ddagrab`'s
    order) has its top-left corner at `corner_px`; None for none."""
    for index, output in enumerate(outputs):
        if (output.left, output.top) == corner_px:
            return index
    return None


def area_on_monitor(
    rect_logical: QRectF, screen_logical: QRectF, ratio: float, monitor_px: tuple[int, int]
) -> tuple[int, int, int, int]:
    """`rect_logical` as (x, y, width, height) in the monitor's own physical
    pixels: inside it, and with even sides, as an H.264 encoder wants --
    the odd pixel is dropped from the right and the bottom."""
    pixels = rect_to_screen_pixels(rect_logical, screen_logical, ratio)
    left = min(max(0, pixels.left()), monitor_px[0] - 2)
    top = min(max(0, pixels.top()), monitor_px[1] - 2)
    right = min(pixels.left() + pixels.width(), monitor_px[0])
    bottom = min(pixels.top() + pixels.height(), monitor_px[1])
    width = max(2, right - left)
    height = max(2, bottom - top)
    return left, top, width - width % 2, height - height % 2


def area_for(
    rect_logical: QRectF, screen_logical: QRectF, ratio: float,
    corner_px: tuple[int, int], outputs,
) -> Area:
    """The grab for `rect_logical`, on the screen at `screen_logical` whose
    scale is `ratio` and whose physical corner is `corner_px`. Raises where
    DXGI lists no monitor there."""
    index = output_index(outputs, corner_px)
    if index is None:
        raise RuntimeError(
            f"no DXGI output of the first graphics card is at {corner_px}"
        )
    monitor_px = outputs[index].size
    x, y, width, height = area_on_monitor(rect_logical, screen_logical, ratio, monitor_px)
    whole = (x, y) == (0, 0) and (width, height) == monitor_px
    return Area(index, x, y, width, height, whole)


def locate(rect_logical: QRectF | None, outputs, monitor_map) -> Area:
    """`area_for` the screen `rect_logical` lies on, or the whole primary
    screen for None. `monitor_map` is `capture.win32_screens.monitor_map()`'s
    answer: (physical, logical, scale) per screen, or []."""
    screen = (
        QGuiApplication.primaryScreen() if rect_logical is None
        else screen_for_rect(rect_logical)
    )
    if screen is None:
        raise RuntimeError("there is no screen to record")
    screen_logical = QRectF(screen.geometry())
    return area_for(
        rect_logical if rect_logical is not None else screen_logical,
        screen_logical, screen.devicePixelRatio(),
        physical_corner(screen_logical, monitor_map), outputs,
    )


def physical_corner(screen_logical: QRectF, monitor_map) -> tuple[int, int]:
    for physical, logical, _scale in monitor_map:
        if logical == screen_logical:
            return round(physical.x()), round(physical.y())
    return round(screen_logical.x()), round(screen_logical.y())
