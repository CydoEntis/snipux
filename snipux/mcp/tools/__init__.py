"""The tools `snipux mcp` offers, one file per kind, over the app's own
backends: `machine.Machine` is where each of them reaches the computer."""

from __future__ import annotations

from ..toolbox import ToolBox
from .annotate import ANNOTATE_TOOL
from .beautify import BEAUTIFY_TOOL
from .desktop import desktop_tools
from .machine import Machine
from .opening import EditorDoor, open_in_editor_tool
from .reading import read_text_tool
from .recorder import Recorder
from .recording import recording_tools
from .screenshot import screenshot_tool


def build_toolbox(machine: Machine | None = None, door: EditorDoor | None = None) -> ToolBox:
    machine = machine if machine is not None else Machine()
    recorder = Recorder(machine)
    tools = [
        *desktop_tools(machine),
        screenshot_tool(machine),
        BEAUTIFY_TOOL,
        ANNOTATE_TOOL,
        read_text_tool(machine),
        *recording_tools(machine, recorder),
        open_in_editor_tool(door),
    ]
    return ToolBox(tools, closers=[recorder.close])


__all__ = ["EditorDoor", "Machine", "build_toolbox"]
