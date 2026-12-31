"""The redesign's glyphs: stroked paths on a 24px grid, as the design drew
them. A name it has none for falls back to `design/icons`."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF
from PySide6.QtGui import QColor, QPainter
from PySide6.QtSvg import QSvgRenderer

from snipux import design

_CIRCLE = "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z"
_CAMERA = "M3 7h12v10H3zM15 10l6-3v10l-6-3"
_MIC = "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3"
_SPEAKER = "M4 9h4l5-4v14l-5-4H4z"
_POINTER = "M5 3l14 7-6 2-2 6z"
_BRACKETS = "M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4"

PATHS = {
    # top bar
    "shot": "M4 8h3l2-3h6l2 3h3v11H4zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8",
    "video": _CAMERA,
    "videoOff": _CAMERA + "M2 2l20 20",
    "region": _BRACKETS,
    "window": "M3 5h18v14H3zM3 9h18",
    "full": "M3 4h18v12H3zM8 20h8M12 16v4",
    "last": _BRACKETS + "M10 12h4",
    # annotate rail
    "move": "M12 3v18M3 12h18M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3",
    "pen": "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z",
    "highlighter": "M15 4l5 5-8 8H7v-5zM7 17l-3 3h6M12 9l3 3",
    "arrow": "M5 19L19 5M10 5h9v9",
    "rect": "M4 6h16v12H4z",
    "ellipse": "M12 5c4.4 0 8 3.1 8 7s-3.6 7-8 7-8-3.1-8-7 3.6-7 8-7z",
    "line": "M5 19L19 5",
    "callout": "M4 5h16v11H10l-5 4v-4H4z",
    "text": "M5 7V5h14v2M12 5v14M9 19h6",
    "step": _CIRCLE + "M10.5 9l2-1.2V16",
    "markCheck": _CIRCLE + "M8 12.5l2.7 2.7L16 9.8",
    "markCross": _CIRCLE + "M9 9l6 6M15 9l-6 6",
    "markAlert": _CIRCLE + "M12 7.5v6M12 16.5v.01",
    "stamp": "M9.5 4h5l-1 7h4.5v4h-13v-4H10zM5 20h14",
    "pixelate": "M4 4h16v16H4zM4 9.3h16M4 14.6h16M9.3 4v16M14.6 4v16",
    "blur": "M12 3c3 4 6 7.5 6 11a6 6 0 0 1-12 0c0-3.5 3-7 6-11z",
    "eraser": "M8 20h12M4.5 14.5l9-9a2 2 0 0 1 2.8 0l2.2 2.2a2 2 0 0 1 0 2.8L12 17H7z",
    # A loop with its tail, drawn as one closed path.
    "lasso": "M8 20.5C6.2 21.8 3.6 21.6 2.8 19.8M3.5 9.6C1.8 7.6 2.5 4.6 5 3.2C8.2 1.4 13.6 1.4 17.2 2.7C21.4 4.2 22.6 7.9 21 11.2C19.2 14.8 13.8 16.1 9.8 15.6C5.9 15.1 4.2 12.6 3.5 9.6Z",
    # Lucide's "pipette", as one path in absolute coordinates.
    "eyedropper": "M2 22L3 21H6L15 12M3 21V18L12 9M15 6L18.4 2.6A2.1 2.1 0 1 1 21.4 5.6"
                  "L18 9L18.4 9.4A2.1 2.1 0 1 1 15.4 12.4L11.6 8.6A2.1 2.1 0 1 1 14.6 5.6L15 6Z",
    "hide": "M3 3l18 18M10.6 6.1A9.7 9.7 0 0 1 12 6c5 0 9 6 9 6a15 15 0 0 1-3 3.5"
            "M6.6 6.6C4.3 8 3 12 3 12s4 6 9 6a9 9 0 0 0 4.4-1.1",
    "show": "M3 12s4-6 9-6 9 6 9 6-4 6-9 6-9-6-9-6zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
    "shield": "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
    "watermark": "M12 3l9 5-9 5-9-5zM3 13l9 5 9-5",
    "corner": "M4 4h16v16H4zM12 16h4v-3",
    "more": "M5 12h.01M12 12h.01M19 12h.01",
    "undo": "M9 14L4 9l5-5M4 9h11a5 5 0 0 1 0 10h-3",
    "trash": "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13",
    "close": "M6 6l12 12M18 6L6 18",
    "check": "M5 12.5l4.5 4.5L19 7.5",
    "plus": "M12 5v14M5 12h14",
    "minus": "M5 12h14",
    # finishing, and the result card
    "copy": "M8 8h12v12H8zM16 8V4H4v12h4",
    "save": "M12 4v11M7 10l5 5 5-5M5 20h14",
    "edit": "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z",
    "pin": "M12 17v5M8 3h8l-1 6 3 3H6l3-3z",
    "folder": "M3 6h6l2 2h10v11H3z",
    "trim": "M6 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6z"
            "M20 4L8.1 15.9M14.5 14.5L20 20M8.1 8.1L12 12",
    # record rail
    "mic": _MIC,
    "micOff": _MIC + "M3 3l18 18",
    "speaker": _SPEAKER + "M17 9a4 4 0 0 1 0 6M19.5 6.5a8 8 0 0 1 0 11",
    "speakerOff": _SPEAKER + "M17 9l5 6M22 9l-5 6",
    "mouse": _POINTER,
    # The other way from the rest: along the arrow the stroke is lost in it.
    "mouseOff": _POINTER + "M21 3L3 21",
    "timer": "M12 9v4l2.5 1.5M9 2h6M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16z",
    "pause": "M8 5v14M16 5v14",
    "play": "M8 5l11 7-11 7z",
    "person": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
    # the drawer under the annotate rail
    "pencil": "M4.5 19.5l.9-4.1L15.6 5.2a2 2 0 0 1 2.9 2.9L8.3 18.3zM5.4 15.4l3 3M14 6.8l3 3"
              "M4.5 19.5l1.6-.4",
    "marker": "M8.5 15.5l7.4-7.4 3.2 3.2-7.4 7.4H8.5zM8.5 15.5L5 19h4.2l2.5-.3"
              "M15.9 8.1l1.5-1.5a1.6 1.6 0 0 1 2.3 2.3l-1.5 1.5",
    "cross": "M6 6l12 12M18 6L6 18",
    "star": "M12 3.8l2.5 5.2 5.7.7-4.2 3.9 1.1 5.6L12 16.4l-5.1 2.8 1.1-5.6-4.2-3.9 5.7-.7z",
    "stamps": "M5 5h4v4H5zM15 5h4v4h-4zM5 15h4v4H5zM15 15h4v4h-4z",
    "headOne": "M4 12h16M15 7l5 5-5 5",
    "headBoth": "M4 12h16M15 7l5 5-5 5M9 7l-5 5 5 5",
    "fillBox": "M5 7h14v10H5z",
    "dash": "M4 12h16",
    "blackout": "M4.2 6.2h15.6v11.6H4.2z",
    "spotlight": "M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6z"
                 "M12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
    "duplicate": "M8.5 8.5h11v11h-11zM15.8 8.5V4.5h-11v11h4",
    "toFront": "M5 9h10v10H5zM9 5h10v10",
    "toBack": "M9 5h10v10H9zM5 9h10v10H5z",
}


# Glyphs drawn heavier than the rest: dots, and two bare strokes.
_WEIGHTS = {"more": 3.0, "pause": 2.0, "play": 2.0}


def weight_of(name: str, weight: float = 1.75) -> float:
    return _WEIGHTS.get(name, weight)


def paint(
    painter: QPainter, name: str, colour: QColor, rect: QRectF, *,
    weight: float = 1.75, dash: str = "", fill: float = 0.0,
) -> None:
    """Draw glyph `name` into `rect`. A name neither set has raises
    `ValueError`. `dash` is an SVG dash array for its stroke, and `fill` how
    opaque its inside is painted."""
    path = PATHS.get(name)
    if path is None:
        design.paint_icon(painter, name, colour, rect)
        return
    weight = weight_of(name, weight)
    dashed = f' stroke-dasharray="{dash}"' if dash else ""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="{colour.name()}" fill-opacity="{fill}" '
        f'stroke="{colour.name()}" stroke-width="{weight}" stroke-linecap="round" '
        f'stroke-linejoin="round"{dashed}><path d="{path}"/></svg>'
    )
    painter.save()
    painter.setOpacity(painter.opacity() * colour.alphaF())
    QSvgRenderer(QByteArray(svg.encode())).render(painter, rect)
    painter.restore()
