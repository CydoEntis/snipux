"""The tools that need a screen, refused with a sentence that says why where
`snipux mcp` was started with none -- over SSH, say -- rather than failing
with advice to install a screenshot program that would not help."""

from __future__ import annotations

import dataclasses

from ..toolbox import Tool, ToolError

NO_SCREEN = (
    "This Snipux was started where there is no screen to see, such as over SSH "
    "(on Linux: neither DISPLAY nor WAYLAND_DISPLAY is set), so it cannot take "
    "screenshots, list screens or windows, or record. Pictures and recordings "
    "already on disk still work: annotate, beautify, read the text in a file, "
    "trim and export. To capture the screen, start the AI app from the "
    "computer's own desktop."
)

# Each tool that looks at the screen, whatever it is asked.
_ON_SCREEN = {"list_screens", "list_windows", "take_screenshot", "start_recording", "record_screen"}


def without_a_screen(tool: Tool) -> Tool:
    """`tool`, refusing whatever it would need the screen for."""
    if tool.name in _ON_SCREEN:
        return dataclasses.replace(tool, run=_refuse)
    if tool.name == "read_text":
        return dataclasses.replace(tool, run=lambda arguments: _from_a_file(tool, arguments))
    return tool


def _refuse(arguments: dict) -> list[dict]:
    raise ToolError(NO_SCREEN)


def _from_a_file(tool: Tool, arguments: dict) -> list[dict]:
    if arguments.get("path") is None:
        raise ToolError(NO_SCREEN)
    return tool.run(arguments)
