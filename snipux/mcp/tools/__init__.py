"""The tools `snipux mcp` offers, one file per kind, over the app's own
backends: `machine.Machine` is where each of them reaches the computer,
`resident.Resident` the Snipux the user runs, and `cutting.Cutter` the
recording editor's own cutting and exporting."""

from __future__ import annotations

from ... import pro
from ...pro import shop
from ..toolbox import ToolBox
from .annotate import ANNOTATE_TOOL
from .beautify import BEAUTIFY_TOOL
from .clipboard import copy_to_clipboard_tool
from .clips import clip_tools
from .cutting import Cutter
from .desktop import desktop_tools
from .machine import Machine
from .opening import EditorDoor, open_in_editor_tool
from .reading import read_text_tool
from .recorder import Recorder
from .recording import recording_tools
from .resident import Resident
from .screenless import without_a_screen
from .screenshot import screenshot_tool
from .showme import ask_user_to_snip_tool


def build_toolbox(
    machine: Machine | None = None,
    door: EditorDoor | None = None,
    resident: Resident | None = None,
    cutter: Cutter | None = None,
    *,
    screen: bool = True,
) -> ToolBox:
    """`screen` is False where this process has no screen to see, and the
    tools that need one refuse with a sentence that says so."""
    machine = machine if machine is not None else Machine()
    resident = resident if resident is not None else Resident()
    recorder = Recorder(machine)
    tools = [
        *desktop_tools(machine),
        screenshot_tool(machine),
        ask_user_to_snip_tool(resident),
        BEAUTIFY_TOOL,
        ANNOTATE_TOOL,
        read_text_tool(machine),
        *recording_tools(machine, recorder),
        *clip_tools(cutter if cutter is not None else Cutter()),
        copy_to_clipboard_tool(resident),
        open_in_editor_tool(door),
    ]
    if not screen:
        tools = [without_a_screen(tool) for tool in tools]
    return ToolBox(tools, closers=[recorder.close], refusal=needs_pro)


def needs_pro() -> str:
    """Listed either way, so a client can see what there would be; refused
    at the call while Snipux Pro is enforced and not unlocked here."""
    if pro.is_unlocked("ai_tool"):
        return ""
    return (
        "The Snipux AI tool needs Snipux Pro, and this computer has no active "
        f"Snipux Pro key. Tell the user: they can buy it at {shop.STORE_URL}, "
        "then enter the key in Snipux, Settings > Pro."
    )


__all__ = ["Cutter", "EditorDoor", "Machine", "Resident", "build_toolbox"]
