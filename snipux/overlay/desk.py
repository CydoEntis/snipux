"""The frozen frame, the monitors it was taken of, and the two coordinate
spaces: the window's own logical pixels, and absolute logical
virtual-desktop ones. They differ by the frame's origin alone -- never by
where the window says it is, which a Wayland client is never told.
"""

from __future__ import annotations

from PySide6.QtCore import QMargins, QMarginsF, QPointF, QRect, QRectF
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from snipux import platform
from snipux.capture import Frame


class Desk:
    """What one window is a picture of. `monitors` are absolute logical.

    Where each monitor has a window of its own, `monitors` still lists them
    all; `covered_monitors` are the ones in this picture.
    """

    def __init__(self, frame: Frame, monitors: list[QRectF] | None = None):
        self.frame = frame
        self.monitors = (
            list(monitors)
            if monitors
            else [QRectF(frame.logical_origin, frame.logical_size)]
        )
        # Asked once per monitor: chrome is placed at mouse-move frequency
        # and the Linux answer shells out. A desktop's panels do not move in
        # the seconds a snip lasts.
        self._reserved: dict[tuple[int, int], QMargins] = {}

    @property
    def span(self) -> QRectF:
        """What the frame pictures, absolute."""
        return QRectF(self.frame.logical_origin, self.frame.logical_size)

    @property
    def pictured(self) -> QRect:
        """What the frame pictures, window-local."""
        size = self.frame.logical_size
        return QRect(0, 0, round(size.width()), round(size.height()))

    def covered_monitors(self) -> list[QRectF]:
        span = self.span
        return [each for each in self.monitors if span.contains(each.center())]

    def replace_frame(self, frame: Frame) -> bool:
        """Adopt a newer frame, and the desk as it is now when the frame's
        span says a monitor came, went or changed size. True when it did.
        """
        before = self.span
        self.frame = frame
        span = self.span
        if span == before:
            return False
        # Monitors outside a window's own span are listed only in a
        # one-window-per-screen group; see `opening.open_overlay`.
        grouped = any(not before.contains(each) for each in self.monitors)
        live = [QRectF(screen.geometry()) for screen in QApplication.screens()]
        here = [each for each in live if span.contains(each)]
        self.monitors = (live if grouped else here) if here else [span]
        self._reserved.clear()
        return True

    # -- coordinates -----------------------------------------------------------

    def to_absolute(self, local_point: QPointF) -> QPointF:
        return local_point + self.frame.logical_origin

    def to_local_point(self, absolute_point: QPointF) -> QPointF:
        return QPointF(absolute_point) - self.frame.logical_origin

    def to_local_rect(self, absolute_rect: QRectF) -> QRectF:
        return QRectF(absolute_rect.topLeft() - self.frame.logical_origin, absolute_rect.size())

    def to_absolute_rect(self, rect: QRectF) -> QRectF:
        return QRectF(rect).translated(self.frame.logical_origin)

    def frame_scale(self, window_rect: QRect) -> tuple[float, float]:
        """Frame pixels per window logical pixel along each axis, above 1 on
        a display with a device pixel ratio above one.

        Measured against the window's own rect, not the frame's equal
        logical size: the rect is what painting scales the frame to, and an
        obscuring mark's sampled rect has to agree with exactly that.
        """
        if window_rect.width() <= 0 or window_rect.height() <= 0:
            return 1.0, 1.0
        image = self.frame.image
        return image.width() / window_rect.width(), image.height() / window_rect.height()

    # -- monitors, all in absolute coordinates -----------------------------------

    def monitor_at(self, absolute_point: QPointF) -> QRectF:
        """The monitor holding `absolute_point`, or the frame's whole span
        when none does: the only sane rect left to offer."""
        found = self.monitor_containing(absolute_point)
        return self.span if found is None else found

    def monitor_containing(self, absolute_point: QPointF) -> QRectF | None:
        """The monitor holding `absolute_point`, or None in a gap of a
        staggered desk or off the desk entirely."""
        for geometry in self.monitors:
            if geometry.contains(absolute_point):
                return geometry
        return None

    def usable_area(self, monitor: QRectF) -> QRectF:
        """`monitor` minus what the desktop's own chrome reserves on it.

        GNOME paints its top bar and its dock over an always-on-top window,
        so chrome outside this is drawn where it cannot be clicked.
        """
        margins = self._reserved_margins(monitor)
        return monitor.marginsRemoved(
            QMarginsF(margins.left(), margins.top(), margins.right(), margins.bottom())
        )

    def _reserved_margins(self, monitor: QRectF) -> QMargins:
        key = (round(monitor.x()), round(monitor.y()))
        if key not in self._reserved:
            screen = QGuiApplication.screenAt(monitor.center().toPoint())
            self._reserved[key] = (
                platform.current.reserved_margins(screen)
                if screen is not None
                else QMargins()
            )
        return self._reserved[key]
