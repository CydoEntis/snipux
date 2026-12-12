"""`beautify_image`, and the backdrop options `take_screenshot` shares: a
picture on a background with room round it, round corners and a shadow --
`snipux.backdrop`, as the editor's Backdrop puts it."""

from __future__ import annotations

from dataclasses import replace

from snipux import config
from snipux.backdrop import GROUNDS, MOST_PADDING, MOST_ROUNDING, Backdrop, put_on

from ..toolbox import Tool, ToolError, text_content
from . import arguments as read
from . import pictures
from .recent import SHOWN_WITH_OPEN_IN_EDITOR

BACKDROP_PROPERTIES = {
    "background": {
        "type": "string",
        "enum": list(GROUNDS),
        "description": (
            "What the picture sits on: a colour or gradient by name, 'picture' for the "
            "picture itself blurred, or 'none' for see-through."
        ),
    },
    "padding": {
        "type": "integer",
        "minimum": 0,
        "maximum": MOST_PADDING,
        "description": "Room round the picture, in the picture's own pixels.",
    },
    "corner_radius": {
        "type": "integer",
        "minimum": 0,
        "maximum": MOST_ROUNDING,
        "description": "How round the picture's corners are, in its own pixels.",
    },
    "shadow": {"type": "boolean", "description": "Whether the picture casts a shadow."},
}

_DEFAULTS_NOTE = "Anything left out is as the user last set it in Snipux's editor."


def backdrop_from(options: dict) -> Backdrop:
    """The user's own backdrop, with what `options` names changed."""
    backdrop = config.load_backdrop()
    if not isinstance(options, dict):
        raise ToolError("The backdrop options must be an object.")
    unknown = sorted(set(options) - set(BACKDROP_PROPERTIES))
    if unknown:
        raise ToolError(f"Unknown backdrop option {', '.join(map(repr, unknown))}.")
    return replace(
        backdrop,
        ground=read.choice(options, "background", backdrop.ground, list(GROUNDS)),
        padding=read.whole_number(options, "padding", backdrop.padding, 0, MOST_PADDING),
        rounding=read.whole_number(options, "corner_radius", backdrop.rounding, 0, MOST_ROUNDING),
        shadow=read.flag(options, "shadow", backdrop.shadow),
    )


def backdrop_for(asked: object) -> Backdrop | None:
    """The backdrop `take_screenshot`'s `beautify` asks for: true, or an
    object of options. None for nothing, false or null."""
    if asked is None or asked is False:
        return None
    return backdrop_from({} if asked is True else asked)


def backdrop_words(backdrop: Backdrop) -> str:
    return (
        f"on a '{backdrop.ground}' background with {backdrop.padding}px padding, "
        f"{backdrop.rounding}px corners{' and a shadow' if backdrop.shadow else ''}"
    )


def beautify_image(arguments: dict) -> list[dict]:
    source = read.existing_file(arguments, "path")
    options = {name: arguments[name] for name in BACKDROP_PROPERTIES if name in arguments}
    backdrop = backdrop_from(options)
    image = put_on(pictures.load(source), backdrop)
    path = pictures.save(
        image, read.text(arguments, "save_path"), lambda: pictures.beside(source, "beautified")
    )
    block, sent = pictures.shown(image, pictures.max_width(arguments))
    note = (
        f"Saved {source.name} {backdrop_words(backdrop)} to {path} "
        f"({pictures.size_words(image.size())}).{pictures.reply_note(image.size(), sent)}"
    )
    return [block, text_content(note)]


BEAUTIFY_TOOL = Tool(
    "beautify_image",
    "Put a picture on a background to share it: room round it, rounded corners and "
    f"a shadow, the way Snipux's editor does. {_DEFAULTS_NOTE} Writes a new PNG "
    "beside the original unless save_path says where, and shows it. "
    f"{SHOWN_WITH_OPEN_IN_EDITOR}",
    {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "The picture to beautify."},
            **BACKDROP_PROPERTIES,
            "save_path": pictures.SAVE_PATH_PROPERTY,
            "max_width": pictures.MAX_WIDTH_PROPERTY,
        },
        "required": ["path"],
        "additionalProperties": False,
    },
    beautify_image,
)

BEAUTIFY_PROPERTY = {
    "type": ["boolean", "object"],
    "properties": BACKDROP_PROPERTIES,
    "additionalProperties": False,
    "description": (
        "Put the screenshot on a background, as beautify_image does: true for the "
        f"look the user last chose, or an object of options. {_DEFAULTS_NOTE}"
    ),
}
