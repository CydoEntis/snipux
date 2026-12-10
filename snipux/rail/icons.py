"""The redesign's glyphs: stroked paths on a 24px grid, as the design drew
them. A name it has none for falls back to `design/icons`."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF
from PySide6.QtGui import QColor, QPainter
from PySide6.QtSvg import QSvgRenderer

from snipux import design

PATHS = {
    # top bar
    "shot": "M4 8h3l2-3h6l2 3h3v11H4zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8",
    "video": "M3 7h12v10H3zM15 10l6-3v10l-6-3",
    "videoOff": "M3 3l18 18M15 10l6-3v10l-2-1M15 13v4H5M3 7h2M9 7h6v3",
    "region": "M6 2v14a2 2 0 0 0 2 2h14M2 6h14a2 2 0 0 1 2 2v14",
    "window": "M3 5h18v14H3zM3 9h18",
    "full": "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5",
    "last": "M9 14L4 9l5-5M4 9h11a5 5 0 0 1 0 10h-4",
    # annotate rail
    "move": "M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3"
            "M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3",
    "pen": "M15 5l4 4M4 20l4-1L19 8l-3-3L5 16z",
    "highlighter": "M9 11l-5 5v4h4l5-5M9 11l6-6 4 4-6 6M9 11l4 4M14 21h7",
    "arrow": "M5 19L19 5M10 5h9v9",
    "rect": "M4 6h16v12H4z",
    "ellipse": "M3 12a9 6 0 1 0 18 0 9 6 0 0 0-18 0",
    "line": "M5 19L19 5",
    "callout": "M4 5h16v11H10l-5 4v-4H4z",
    "text": "M5 7V5h14v2M12 5v14M9 19h6",
    "step": "M3 12a9 9 0 1 0 18 0 9 9 0 0 0-18 0M10.5 9.5l2-1.5v8",
    "pixelate": "M4 4h6v6H4zM14 14h6v6h-6zM14 4h6v6h-6M4 14h6v6H4",
    "blur": "M4 4h4v4H4zM10 4h4v4h-4zM16 4h4v4h-4zM4 10h4v4H4zM16 10h4v4h-4z"
            "M4 16h4v4H4zM10 16h4v4h-4zM16 16h4v4h-4z",
    "eraser": "M8 20h12M4.5 14.5l9-9a2 2 0 0 1 3 0l2 2a2 2 0 0 1 0 3l-8.5 8.5H8z",
    "eyedropper": "M2 22l1-4 9-9M14 4l6 6M13 5.5l5.5 5.5-2.5 2.5-5.5-5.5zM11.5 9.5L4 17",
    "hide": "M3 3l18 18M10.6 6.1A9.7 9.7 0 0 1 12 6c5 0 9 6 9 6a15 15 0 0 1-2.6 3.2"
            "M6.6 7.6C4.3 9.2 3 12 3 12s4 6 9 6c1.5 0 2.9-.4 4.1-1M9.9 10a3 3 0 0 0 4.1 4.1",
    "undo": "M9 14L4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3",
    "trash": "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13",
    "close": "M6 6l12 12M18 6L6 18",
    "check": "M5 12l5 5L20 7",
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
    "mic": "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3",
    "micOff": "M3 3l18 18M9 9v3a3 3 0 0 0 5 2.2M15 9.3V6a3 3 0 0 0-5.7-1.3"
              "M5 11a7 7 0 0 0 11.5 5.3M19 11a7 7 0 0 1-.6 2.8M12 18v3",
    "speaker": "M4 9h4l5-4v14l-5-4H4zM17 9a4 4 0 0 1 0 6M19.5 6.5a8 8 0 0 1 0 11",
    "speakerOff": "M4 9h4l5-4v14l-5-4H4zM17 9l5 6M22 9l-5 6",
    "cursor": "M5 3l14 8-6 2-2 6z",
    "timer": "M12 13V9M9 2h6M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16",
    "pause": "M8 5v14M16 5v14",
    "play": "M7 5l12 7-12 7z",
    "person": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
}


def paint(
    painter: QPainter, name: str, colour: QColor, rect: QRectF, *, weight: float = 1.8
) -> None:
    """Draw glyph `name` into `rect`. A name neither set has raises
    `ValueError`."""
    path = PATHS.get(name)
    if path is None:
        design.paint_icon(painter, name, colour, rect)
        return
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{colour.name()}" stroke-width="{weight}" stroke-linecap="round" '
        f'stroke-linejoin="round"><path d="{path}"/></svg>'
    )
    painter.save()
    painter.setOpacity(painter.opacity() * colour.alphaF())
    QSvgRenderer(QByteArray(svg.encode())).render(painter, rect)
    painter.restore()
