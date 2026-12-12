"""`read_text`: the words in a picture or on the screen, through the same text
recognition Hide sensitive uses -- Windows' own, or a system tesseract."""

from __future__ import annotations

import json

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from snipux.capture import screens as desktop
from snipux.sensitive import RecognitionFailed

from ..toolbox import Tool, ToolError, text_content
from . import arguments as read
from . import pictures
from .machine import Machine
from .notes import tell
from .screenshot import grab
from .targets import TARGET_PROPERTIES, chosen_area


def read_text(machine: Machine, arguments: dict) -> list[dict]:
    if not machine.system.recognizes_text():
        reason = machine.system.text_recognition_unavailable_reason()
        raise ToolError(f"Snipux cannot read text on this computer. {reason}".strip())
    positions = read.flag(arguments, "include_positions", False)
    image, shows, place = _picture(machine, arguments)
    try:
        lines = machine.system.recognize_text(image)
    except RecognitionFailed as exc:
        raise ToolError(f"The text could not be read: {exc}") from exc
    tell(f"read the text in {place}")
    content = [text_content(_words(lines) or f"No text was found in {place}.")]
    if positions and lines:
        content.append(text_content(json.dumps(_placed(lines, image, shows), indent=1)))
    return content


def _picture(machine: Machine, arguments: dict) -> tuple[QImage, QRectF | None, str]:
    """What to read, the logical desktop rect it shows if it is of the screen,
    and what to call it."""
    if arguments.get("path") is not None:
        if any(arguments.get(name) is not None for name in TARGET_PROPERTIES):
            raise ToolError("Give either 'path' or a part of the screen, not both.")
        path = read.existing_file(arguments, "path")
        return pictures.load(path), None, str(path)
    area = chosen_area(arguments, machine)
    shows = area.rect if area.rect is not None else desktop.virtual_desktop_geometry()
    return grab(machine, area), shows, area.name


def _words(lines: list) -> str:
    return "\n".join(" ".join(word.text for word in line) for line in lines)


def _placed(lines: list, image: QImage, shows: QRectF | None) -> dict:
    """Each line and the box round it: in the picture's pixels for a file, in
    logical virtual-desktop pixels for the screen, so a line can be pointed
    at with the tool it came from."""
    boxes = []
    for line in lines:
        box = QRectF()
        for word in line:
            box = box.united(word.image_rect)
        if shows is not None:
            box = _to_desktop(box, image, shows)
        boxes.append({"text": " ".join(word.text for word in line), **_numbers(box)})
    space = "picture pixels" if shows is None else "logical virtual-desktop pixels"
    return {"positions_in": space, "lines": boxes}


def _numbers(box: QRectF) -> dict:
    return {
        "x": round(box.x(), 1), "y": round(box.y(), 1),
        "width": round(box.width(), 1), "height": round(box.height(), 1),
    }


def _to_desktop(box: QRectF, image: QImage, shows: QRectF) -> QRectF:
    """`box`, in pixels of a grab of `shows`, in logical desktop pixels.
    Per axis, for the reason `Frame.crop` gives."""
    scale_x = image.width() / shows.width()
    scale_y = image.height() / shows.height()
    return QRectF(
        shows.x() + box.x() / scale_x, shows.y() + box.y() / scale_y,
        box.width() / scale_x, box.height() / scale_y,
    )


def read_text_tool(machine: Machine) -> Tool:
    return Tool(
        "read_text",
        "Read the text in a picture (give 'path') or on the screen (the whole "
        "desktop, or one screen, region or window, as take_screenshot takes them) "
        "with the text recognition on this computer. Replies with the text, a line "
        "of it per line. With include_positions, also each line's box: in the "
        "picture's pixels for a file, in logical virtual-desktop pixels for the "
        "screen. Fails with the reason where this computer has no text recognition.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "A picture to read."},
                **TARGET_PROPERTIES,
                "include_positions": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
        lambda arguments: read_text(machine, arguments),
    )
