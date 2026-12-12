"""`ask_user_to_snip`: the user shows the AI tool something, by picking it with
Snipux's own snipping overlay.

The overlay is the running Snipux's, which grabs the desktop once and has the
user select on that frozen frame, as every snip does. The snip is the user's
own and goes where their snips go; the file it is in comes back here.
"""

from __future__ import annotations

from ..toolbox import Tool, ToolError, text_content
from . import arguments as read
from . import pictures
from .notes import tell
from .resident import OLDER_SNIPUX, Resident

# Long enough to find the thing and frame it, short enough that the AI tool
# is not left waiting on a user who has walked away.
ASK_SECONDS = 180
LONGEST_PROMPT = 200


def _prompt(arguments: dict) -> str:
    # One line: it is shown in a bar across the top of the screen.
    prompt = " ".join((read.text(arguments, "prompt", "") or "").split())
    if len(prompt) > LONGEST_PROMPT:
        raise ToolError(
            f"'prompt' must be at most {LONGEST_PROMPT} characters: it is shown in one "
            "line across the top of the user's screen."
        )
    return prompt


def ask_user_to_snip(resident: Resident, arguments: dict) -> list[dict]:
    from snipux.app import ask_line

    prompt = _prompt(arguments)
    widest = pictures.max_width(arguments)
    tell(f"asked the user for a snip{': ' + prompt if prompt else ''}")
    asked = resident.ask(prompt, ASK_SECONDS)
    if asked.outcome == ask_line.TAKEN:
        return _shown(asked.path, widest)
    if asked.outcome == ask_line.CANCELLED:
        tell("the user closed the snip without picking anything")
        return [text_content(
            "The user cancelled: they closed the snip without picking anything. "
            "Ask them what they meant to show, or go on without it."
        )]
    raise ToolError(_why_not(asked))


def _shown(path, widest: int) -> list[dict]:
    image = pictures.load(path)
    tell(f"the user snipped {path}")
    block, sent = pictures.shown(image, widest)
    said = (
        f"The user picked this ({pictures.size_words(image.size())}), saved at {path}."
        + pictures.reply_note(image.size(), sent)
    )
    return [block, text_content(said)]


def _why_not(asked) -> str:
    from snipux.app import ask_line

    if asked.outcome == ask_line.FAILED:
        return asked.reason
    if asked.outcome == ask_line.OLD:
        return OLDER_SNIPUX
    if asked.outcome == ask_line.TIMED_OUT and asked.acked:
        return (
            f"The user did not finish the snip within {ASK_SECONDS // 60} minutes. Its "
            "overlay may still be open: ask them to finish it or press Esc, then try again."
        )
    if asked.outcome == ask_line.TIMED_OUT:
        return "Snipux is busy and did not answer. Try again in a moment."
    return "Snipux could not be reached. Ask the user to start it, then try again."


def ask_user_to_snip_tool(resident: Resident) -> Tool:
    return Tool(
        "ask_user_to_snip",
        "Ask the user to show you something: Snipux's snipping overlay comes up on "
        "their screen, they pick an area, a window or the whole screen, and you get "
        "that picture and the path of the file it was saved to. Use it when you need "
        "to see something only the user can point at -- an error, a part of a page, "
        "a setting. The snip is theirs as well: it goes where their snips go and on "
        "Snipux's Recent list. Waits for the user, up to "
        f"{ASK_SECONDS // 60} minutes; if they close the overlay instead, the reply "
        "says they cancelled, which is not an error. Starts Snipux if it is not running.",
        {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "maxLength": LONGEST_PROMPT,
                    "description": (
                        "A short line shown to the user across the top of the overlay, "
                        "saying what to pick, e.g. \"Show me the error\". In the user's "
                        "language."
                    ),
                },
                "max_width": pictures.MAX_WIDTH_PROPERTY,
            },
            "additionalProperties": False,
        },
        lambda arguments: ask_user_to_snip(resident, arguments),
    )
