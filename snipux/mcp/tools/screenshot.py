"""`take_screenshot`: the whole desktop grabbed once, as every snip is, then cut
to the screen, region or window asked for."""

from __future__ import annotations

from PySide6.QtGui import QImage

from snipux.backdrop import put_on

from ..toolbox import Tool, ToolError, text_content
from . import arguments as read
from . import pictures
from .beautify import BEAUTIFY_PROPERTY, backdrop_for, backdrop_words
from .machine import Machine
from .notes import tell
from .recent import SHOWN_WITH_OPEN_IN_EDITOR
from .targets import TARGET_PROPERTIES, Area, chosen_area, describe


def grab(machine: Machine, area: Area) -> QImage:
    """The pixels of `area`, at the screen's own resolution."""
    frame = machine.capture()
    image = frame.image if area.rect is None else frame.crop(area.rect).image
    if image.isNull():
        raise ToolError(f"Nothing was captured of {area.name}.")
    # A copy that says it is in physical pixels, so what is drawn on it later
    # lands on the pixel it names.
    image = QImage(image)
    image.setDevicePixelRatio(1.0)
    return image


def take_screenshot(machine: Machine, arguments: dict) -> list[dict]:
    # Arguments first: a mistake in one should cost no capture.
    area = chosen_area(arguments, machine)
    widest = pictures.max_width(arguments)
    save_path = read.text(arguments, "save_path")
    backdrop = backdrop_for(arguments.get("beautify"))
    image = grab(machine, area)
    if backdrop is not None:
        image = put_on(image, backdrop)
    path = pictures.save(image, save_path, pictures.capture_path)
    tell(f"took a screenshot of {area.name} and saved it to {path}")
    block, sent = pictures.shown(image, widest)
    return [block, text_content(_summary(area, path, image, backdrop, sent))]


def _summary(area: Area, path, image: QImage, backdrop, sent) -> str:
    where = "" if area.rect is None else f" (logical {describe(area.rect)})"
    size = pictures.size_words(image.size())
    summary = f"Saved a screenshot of {area.name}{where} to {path}, {size}"
    if backdrop is not None:
        summary += f", {backdrop_words(backdrop)}"
    return summary + "." + pictures.reply_note(image.size(), sent)


def screenshot_tool(machine: Machine) -> Tool:
    return Tool(
        "take_screenshot",
        "Take a screenshot and save it, the way Snipux does: the whole desktop, or "
        "only one screen, region or window (give at most one). Screen positions are "
        "logical pixels in virtual-desktop coordinates; the picture is in the "
        "screen's physical pixels, so on a scaled screen it is larger than the "
        "region by the screen's scale. Saved where Snipux saves snips unless "
        "save_path says where. Replies with the picture and where it was saved. "
        f"{SHOWN_WITH_OPEN_IN_EDITOR}",
        {
            "type": "object",
            "properties": {
                **TARGET_PROPERTIES,
                "beautify": BEAUTIFY_PROPERTY,
                "save_path": pictures.SAVE_PATH_PROPERTY,
                "max_width": pictures.MAX_WIDTH_PROPERTY,
            },
            "additionalProperties": False,
        },
        lambda arguments: take_screenshot(machine, arguments),
    )
