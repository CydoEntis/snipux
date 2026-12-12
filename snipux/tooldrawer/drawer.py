"""The drawer: one row of the tool in hand's options that slides out from
behind a bar.

It is tucked a little under the bar, square where the two meet and round on
its far side, and is one width for every tool, so switching tools changes
what is in it and never its size. A group that can show the next tool's
choice in its place does, so a highlight glides rather than the row being
built again.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QWidget

from snipux.rail import style

from . import groups, parts, sliders
from .model import Group
from .slide import Slide

WIDTH = 500
TUCK = 10               # how far it reaches in under the bar
_PAD_SIDE, _PAD_FAR, _PAD_NEAR = 8, 6, 6
HEIGHT = TUCK + _PAD_NEAR + parts.ROW_H + _PAD_FAR
_RADIUS = 12
_VIEWS = (
    groups.IconsGroup, groups.SegmentsGroup, groups.TogglesGroup, groups.StepperGroup,
    groups.ButtonGroup, groups.NoteGroup, groups.ColourChip,
    sliders.WidthGroup, sliders.SliderGroup,
)


class Drawer(QWidget):
    """A view of a tuple of `model` groups. `picked` is (key, value); the
    colour button's is ("picker", None), and `chip` is where it is."""

    picked = Signal(str, object)
    # Its slider is down for the first time since it was let go.
    sliderPressed = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFixedSize(WIDTH, HEIGHT)
        self.side = "down"
        self.tip_side = "below"
        self.views: list[QWidget] = []
        self._dividers: list[parts.Divider] = []
        self._row = QHBoxLayout(self)
        self._row.setSpacing(0)
        self._set_margins()
        self.slide = Slide(self)
        self.hide()

    # -- what it shows -------------------------------------------------------

    @property
    def chip(self) -> groups.ColourChip | None:
        return next((v for v in self.views if isinstance(v, groups.ColourChip)), None)

    def show_groups(self, wanted: tuple[Group, ...]) -> None:
        """Show `wanted`, keeping each group that can show its new self."""
        kept = []
        for at, group in enumerate(wanted):
            view = self.views[at] if at < len(self.views) else None
            if view is not None and view.fits(group):
                view.show_group(group)
            else:
                view = self._made(group)
            kept.append(view)
        for view in self.views:
            if view not in kept:
                view.hide()
                view.deleteLater()
        if kept != self.views:
            self.views = kept
            self._lay_out()

    def _made(self, group: Group) -> QWidget:
        view = next(kind for kind in _VIEWS if kind.kind is type(group))(group, self)
        view.picked.connect(self.picked)
        track = getattr(view, "track", None)
        if track is not None:
            track.sliderPressed.connect(self.sliderPressed)
        return view

    def _lay_out(self) -> None:
        while self._row.count():
            self._row.takeAt(0)
        for divider in self._dividers:
            # Hidden now: a deferred delete can wait past the next paint.
            divider.hide()
            divider.deleteLater()
        self._dividers = []
        for at, view in enumerate(self.views):
            if at:
                divider = parts.Divider(self)
                divider.show()
                self._dividers.append(divider)
                self._row.addWidget(divider)
            self._row.addWidget(view)
            view.show()
        # Left-aligned: the room left over stays at its end.
        self._row.addStretch(1)
        self._row.activate()

    @property
    def is_dragging(self) -> bool:
        return any(getattr(view, "track", None) is not None and view.track.down
                   for view in self.views)

    # -- where it goes -------------------------------------------------------

    def place(self, bar: QRect, bounds: QRectF, side: str) -> None:
        """Under `bar` ("down") or over it ("up"), centred on it and inside
        `bounds`, all in the parent's coordinates."""
        if side != self.side:
            self.side = side
            self.tip_side = "below" if side == "down" else "above"
            self._set_margins()
        self.slide.place(self.open_position(bar, bounds), self.tucked_offset())

    def open_position(self, bar: QRect, bounds: QRectF) -> QPoint:
        left = bar.center().x() + 1 - WIDTH // 2
        left = round(max(bounds.left(), min(left, bounds.right() + 1 - WIDTH)))
        if self.side == "down":
            return QPoint(left, bar.bottom() + 1 - TUCK)
        return QPoint(left, bar.top() - HEIGHT + TUCK)

    def tucked_offset(self) -> int:
        """How far it moves to be all but out of sight behind the bar."""
        travel = HEIGHT - TUCK - 2
        return -travel if self.side == "down" else travel

    def _set_margins(self) -> None:
        near, far = TUCK + _PAD_NEAR, _PAD_FAR
        top, bottom = (near, far) if self.side == "down" else (far, near)
        self._row.setContentsMargins(_PAD_SIDE, top, _PAD_SIDE, bottom)

    # -- painting ------------------------------------------------------------

    def outline(self) -> QPainterPath:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, _RADIUS, _RADIUS)
        square = QRectF(rect)
        if self.side == "down":
            square.setBottom(rect.top() + _RADIUS)
        else:
            square.setTop(rect.bottom() - _RADIUS)
        corners = QPainterPath()
        corners.addRect(square)
        return path.united(corners)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(style.colour("bar"))
        painter.setPen(QPen(style.colour("ring"), 1))
        painter.drawPath(self.outline())
        painter.end()

    # A press between two controls is not a press on the picture under it.
    def mousePressEvent(self, event) -> None:
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        event.accept()
