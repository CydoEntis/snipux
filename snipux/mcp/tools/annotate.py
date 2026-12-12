"""`annotate_image`: marks drawn on a picture with the renderer the editor
flattens its own with, so they look as they would drawn by hand."""

from __future__ import annotations

from snipux.marks import TEXT_FONTS, TEXT_SIZE_RANGE
from snipux.shapes import render

from ..toolbox import Tool, text_content
from . import arguments as read
from . import pictures
from .marks import (
    DASHES, DEFAULT_COLOUR, FILLS, HIGHLIGHT_COLOUR, MARK_TYPES, STRENGTH, build_marks,
)
from .recent import SHOWN_WITH_OPEN_IN_EDITOR


def annotate_image(arguments: dict) -> list[dict]:
    source = read.existing_file(arguments, "path")
    shapes = build_marks(arguments.get("marks"))
    widest = pictures.max_width(arguments)
    image = render(pictures.load(source), shapes)
    path = pictures.save(
        image, read.text(arguments, "save_path"), lambda: pictures.beside(source, "annotated")
    )
    block, sent = pictures.shown(image, widest)
    note = (
        f"Drew {len(shapes)} mark{'s' if len(shapes) != 1 else ''} on {source.name} and "
        f"saved it to {path} ({pictures.size_words(image.size())})."
        f"{pictures.reply_note(image.size(), sent)}"
    )
    return [block, text_content(note)]


def _property(kind: str, description: str, **more) -> dict:
    return {"type": kind, "description": description, **more}


_MARK_SCHEMA = {
    "type": "object",
    "properties": {
        "type": _property(
            "string",
            "What to draw. arrow, line: 'from' and 'to'. rectangle, ellipse, highlight, "
            "blur, pixelate, redact (solid black), spotlight (dims everything else): "
            "x, y, width, height. text: top-left x, y and 'text'. step (a numbered "
            "badge, counted 1, 2, 3... in the order given): centre x, y. callout (a "
            "label with a tail): 'from' is what it points at, 'to' where the label "
            "goes, and 'text'.",
            enum=list(MARK_TYPES),
        ),
        "from": _property("array", "Start point [x, y].", items={"type": "number"}),
        "to": _property("array", "End point [x, y].", items={"type": "number"}),
        "x": _property("number", "Left edge, or a step's centre."),
        "y": _property("number", "Top edge, or a step's centre."),
        "width": _property("number", "A box's width."),
        "height": _property("number", "A box's height."),
        "thickness": _property(
            "number", "arrow, line, rectangle, ellipse: the line's thickness. Default 5."
        ),
        "text": _property("string", "The words of a text or callout mark."),
        "color": _property(
            "string",
            f"'#rrggbb' or a colour name. Default {DEFAULT_COLOUR} (red); a "
            f"highlight's is {HIGHLIGHT_COLOUR} (yellow).",
        ),
        "size": _property(
            "number",
            f"Text and callout: type size, {TEXT_SIZE_RANGE[0]}-{TEXT_SIZE_RANGE[1]} "
            "for text. Step: the badge's diameter.",
        ),
        "fill": _property("string", "rectangle, ellipse.", enum=list(FILLS)),
        "dash": _property("string", "arrow, line, rectangle, ellipse.", enum=list(DASHES)),
        "both_ends": _property("boolean", "arrow: a head at each end."),
        "box": _property("boolean", "text: on a contrasting box (default) or bare."),
        "bold": _property("boolean", "text: bold (default)."),
        "font": _property("string", "text.", enum=list(TEXT_FONTS)),
        "strength": _property(
            "integer", "blur, pixelate: how strong.", minimum=STRENGTH[0], maximum=STRENGTH[1]
        ),
        "dim": _property(
            "number", "spotlight: how dark the rest goes, 0-1.", minimum=0, maximum=1
        ),
        "number": _property("integer", "step: the number on it, if not its place in order."),
    },
    "required": ["type"],
    "additionalProperties": False,
}

ANNOTATE_TOOL = Tool(
    "annotate_image",
    "Draw marks on a picture -- arrows, lines, boxes, ellipses, text, callouts, "
    "highlights, numbered steps, blur, pixelate, black redaction, a spotlight -- "
    "with the same renderer as Snipux's editor. Every position and length is in "
    "the picture's own pixels, from its top-left corner: for a screenshot from "
    "take_screenshot, the size it says it saved, not the scaled-down copy shown. "
    "Marks are drawn in the order given. Writes a new PNG beside the original "
    "unless save_path says where, and shows it. "
    f"{SHOWN_WITH_OPEN_IN_EDITOR}",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "The picture to draw on."},
            "marks": {"type": "array", "items": _MARK_SCHEMA, "minItems": 1},
            "save_path": pictures.SAVE_PATH_PROPERTY,
            "max_width": pictures.MAX_WIDTH_PROPERTY,
        },
        "required": ["path", "marks"],
        "additionalProperties": False,
    },
    annotate_image,
)
