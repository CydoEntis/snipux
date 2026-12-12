"""`copy_to_clipboard`: a file on the clipboard, as Snipux's own Copy puts it.

Through the running Snipux, never from this process. On Linux what is on the
clipboard is served by the program that put it there: on X11 a copy made here
would be gone the moment the AI tool lets this process go, and on Wayland a
program with no window of its own may not set the clipboard at all. The
resident lives on, and copies a file as its Recents do -- a picture as its
pixels, a recording as the file -- so the copy is on Snipux's list of them
too, and handed to `wl-copy` where there is one, as every copy it makes is.
"""

from __future__ import annotations

from ..toolbox import Tool, ToolError, text_content
from . import arguments as read
from .notes import tell
from .resident import OLDER_SNIPUX, Resident


def copy_to_clipboard(resident: Resident, arguments: dict) -> str:
    from snipux.app.openable import editor_for, unopenable_reason
    from snipux.app.transport import Delivery

    # Resolved, so absolute: the Snipux it goes to has a folder of its own.
    path = read.existing_file(arguments, "path")
    reason = unopenable_reason(path)
    if reason is not None:
        raise ToolError(reason)
    delivery = resident.copy(path)
    if delivery is Delivery.IGNORED:
        raise ToolError(OLDER_SNIPUX)
    if delivery is Delivery.UNREACHABLE:
        raise ToolError("Snipux stopped before it could copy it. Try again.")
    tell(f"copied {path} to the clipboard")
    if delivery is Delivery.NO_ANSWER:
        return f"Snipux is busy, and copies {path} to the clipboard as soon as it is free."
    if editor_for(path) == "video":
        return (
            f"Copied the file {path} to the clipboard. A recording is copied as a file: "
            "it pastes into a chat, an upload or a file manager, not into an image editor."
        )
    return f"Copied the picture in {path} to the clipboard, ready to paste."


def copy_to_clipboard_tool(resident: Resident) -> Tool:
    return Tool(
        "copy_to_clipboard",
        "Put a picture or a recording on the user's clipboard, the way Snipux's own "
        "Copy does: a picture as the picture, ready to paste into a chat or a document, "
        "and a recording as the file. Done by the Snipux the user runs, so the copy "
        "stays after this server stops; starts Snipux if it is not running.",
        {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "The picture (.png, .jpg ...) or recording (.mp4, .webm ...).",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        lambda arguments: [text_content(copy_to_clipboard(resident, arguments))],
    )
