"""The geometry of the selection's frame: its eight handles, the corner
squares and edge pills drawn for them, the hit targets under them, and
where the two chips above the selection go.

Everything here is a function of a selection rectangle -- a `QRectF` in
whatever space the caller keeps it in, which for `OverlayWindow` is its own
window-local logical pixels -- and returns a path, a rect or a `Handle` in
that same space. Nothing here holds state, paints, or knows about a window.

Separate from the overlay's window because it is the one part of selection that is
pure arithmetic: `OverlayWindow` decides what the selection *is* and what a
press on a handle means, and asks this module only where things are.
Nothing in this module imports the overlay's window.
"""

from __future__ import annotations

from enum import Enum

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt

from snipux import design


class Handle(Enum):
    """The eight drag handles around an `OverlayWindow` selection. Cursor
    shapes and paint geometry are both keyed off these same names so the two
    can never drift apart from each other.
    """

    TOP_LEFT = "top_left"
    TOP_RIGHT = "top_right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_RIGHT = "bottom_right"
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"


CORNER_HANDLES = (
    Handle.TOP_LEFT,
    Handle.TOP_RIGHT,
    Handle.BOTTOM_LEFT,
    Handle.BOTTOM_RIGHT,
)
EDGE_HANDLES = (Handle.TOP, Handle.BOTTOM, Handle.LEFT, Handle.RIGHT)

# Which edge(s) a handle drags. A corner handle frees the two perpendicular
# edges that meet at it; an edge handle frees just its own. Every other edge
# is the anchor for that handle's drag and is never written during it -- this
# is what "the opposite edge/corner stays anchored" (the re-framing
# acceptance criteria) reduces to in _resize_selection below.
LEFT_HANDLES = (Handle.TOP_LEFT, Handle.BOTTOM_LEFT, Handle.LEFT)
RIGHT_HANDLES = (Handle.TOP_RIGHT, Handle.BOTTOM_RIGHT, Handle.RIGHT)
TOP_HANDLES = (Handle.TOP_LEFT, Handle.TOP_RIGHT, Handle.TOP)
BOTTOM_HANDLES = (Handle.BOTTOM_LEFT, Handle.BOTTOM_RIGHT, Handle.BOTTOM)

# nwse-resize / nesw-resize on corners, ns-resize / ew-resize on edges, per
# the README's "Selection frame" section.
HANDLE_CURSORS = {
    Handle.TOP_LEFT: Qt.CursorShape.SizeFDiagCursor,
    Handle.BOTTOM_RIGHT: Qt.CursorShape.SizeFDiagCursor,
    Handle.TOP_RIGHT: Qt.CursorShape.SizeBDiagCursor,
    Handle.BOTTOM_LEFT: Qt.CursorShape.SizeBDiagCursor,
    Handle.TOP: Qt.CursorShape.SizeVerCursor,
    Handle.BOTTOM: Qt.CursorShape.SizeVerCursor,
    Handle.LEFT: Qt.CursorShape.SizeHorCursor,
    Handle.RIGHT: Qt.CursorShape.SizeHorCursor,
}


# What is drawn, logical pixels.
HANDLE_LONG = 18          # an edge pill, along its edge
HANDLE_SHORT = 4          # and across it
CORNER_SIZE = 6
# What takes a press is larger than what is drawn.
CORNER_HIT_OFFSET = 7     # how far a corner's target reaches outside it
EDGE_HIT_MARGIN_ALONG = 7     # past each end of an edge pill
EDGE_HIT_MARGIN_ACROSS = 4    # and to each side of it
# From the selection's top edge up to a chip's, and the chips' inset when
# they have to go inside it.
CHIP_ABOVE = 30
CHIP_INSET = 6
# The least space between the two chips, and what separates them once
# the Frozen one has to sit beside the size chip instead of at the far corner.
CHIP_GAP = 6


def corner_handle_rect(selection: QRectF, handle: Handle) -> QRectF:
    """The square drawn on one corner of `selection`, in the selection's own
    coordinates."""
    if handle not in CORNER_HANDLES:
        raise ValueError(f"not a corner handle: {handle!r}")
    x = selection.right() if handle in RIGHT_HANDLES else selection.left()
    y = selection.bottom() if handle in BOTTOM_HANDLES else selection.top()
    half = CORNER_SIZE / 2
    return QRectF(x - half, y - half, CORNER_SIZE, CORNER_SIZE)


def edge_handle_rect(selection: QRectF, handle: Handle) -> QRectF:
    """The pill drawn on the middle of one edge of `selection`, in the
    selection's own coordinates."""
    sel = selection
    center = sel.center()
    if handle in (Handle.TOP, Handle.BOTTOM):
        y = sel.top() if handle is Handle.TOP else sel.bottom()
        return QRectF(
            center.x() - HANDLE_LONG / 2, y - HANDLE_SHORT / 2, HANDLE_LONG, HANDLE_SHORT
        )
    if handle in (Handle.LEFT, Handle.RIGHT):
        x = sel.left() if handle is Handle.LEFT else sel.right()
        return QRectF(
            x - HANDLE_SHORT / 2, center.y() - HANDLE_LONG / 2, HANDLE_SHORT, HANDLE_LONG
        )
    raise ValueError(f"not an edge handle: {handle!r}")


def corner_hit_rect(selection: QRectF, handle: Handle) -> QRectF:
    """The invisible `HANDLE_HIT`-square hit target for one corner of
    `selection`, in the selection's own coordinates, reaching
    `CORNER_HIT_OFFSET` outside it.
    """
    sel = selection
    size = design.tokens.Metric.HANDLE_HIT
    off = CORNER_HIT_OFFSET

    if handle is Handle.TOP_LEFT:
        return QRectF(sel.left() - off, sel.top() - off, size, size)
    if handle is Handle.TOP_RIGHT:
        return QRectF(sel.right() - size + off, sel.top() - off, size, size)
    if handle is Handle.BOTTOM_LEFT:
        return QRectF(sel.left() - off, sel.bottom() - size + off, size, size)
    if handle is Handle.BOTTOM_RIGHT:
        return QRectF(sel.right() - size + off, sel.bottom() - size + off, size, size)
    raise ValueError(f"not a corner handle: {handle!r}")


def handle_at(selection: QRectF, pos: QPointF) -> Handle | None:
    """Which handle of `selection` (if any) a point in the selection's own
    coordinates falls in.

    Corners checked first: a very small selection could bring a corner's
    target and an edge's into overlap, and the corner is the more specific
    of the two.
    """
    for handle in CORNER_HANDLES:
        if corner_hit_rect(selection, handle).contains(pos):
            return handle
    along, across = EDGE_HIT_MARGIN_ALONG, EDGE_HIT_MARGIN_ACROSS
    for handle in EDGE_HANDLES:
        flat = handle in (Handle.TOP, Handle.BOTTOM)
        x, y = (along, across) if flat else (across, along)
        target = edge_handle_rect(selection, handle).adjusted(-x, -y, x, y)
        if target.contains(pos):
            return handle
    return None


def chip_rects(
    selection: QRectF, bounds: QRectF, chip_size: QSizeF, pill_size: QSizeF,
    *, inside: bool = False,
) -> tuple[QRectF, QRectF]:
    """Where the size chip and the Frozen chip go, in the selection's own
    coordinates (logical): above the selection's two top corners, or just
    inside them when it touches the top of its monitor, or when `inside`
    says the room above is taken.

    On a selection too narrow to hold them apart, Frozen goes beside the
    size chip. Either way the pair is held inside `bounds`, the usable area
    of the selection's monitor.
    """
    sel = selection
    top, left, right = sel.top() - CHIP_ABOVE, sel.left(), sel.right()
    if inside or top < bounds.top():
        top = max(sel.top(), bounds.top()) + CHIP_INSET
        left, right = left + CHIP_INSET, right - CHIP_INSET
    left = max(bounds.left(), min(left, bounds.right() - chip_size.width()))
    chip = QRectF(QPointF(left, top), chip_size)
    pill = QRectF(QPointF(right - pill_size.width(), top), pill_size)
    pill.moveRight(min(pill.right(), bounds.right()))
    if pill.left() >= chip.right() + CHIP_GAP:
        return chip, pill

    pill.moveLeft(chip.right() + CHIP_GAP)
    overhang = max(0.0, pill.right() - bounds.right())
    chip.translate(-overhang, 0)
    pill.translate(-overhang, 0)
    return chip, pill
