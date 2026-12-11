"""Clicks and shortcuts on Hyprland.

Wayland shows a program nothing done in others, but the compositor can be
asked to say when these happen: binds that pass the input on, each raising an
event on Hyprland's socket. Only shortcuts are bound, never a key by itself
that types something.
"""

from __future__ import annotations

import json
import os
import socket

from PySide6.QtCore import QPoint

from snipux import log

from ...base.inputwatch import LETTERS, TYPELESS, Button, Clicked, InputWatch, Pressed
from .ctl import evaluates, own_clients, query

_EVENT = "snipux-input"
_BUTTONS = {"mouse:272": Button.LEFT, "mouse:274": Button.MIDDLE, "mouse:273": Button.RIGHT}
_HELD_WITH_LETTERS = (
    "Ctrl", "Alt", "Super", "Ctrl+Shift", "Ctrl+Alt", "Alt+Shift", "Super+Shift",
)
_KEY_NAMES = {"Enter": "Return", "Esc": "Escape", "Page Up": "Prior", "Page Down": "Next"}

_REMOVE = (
    "if _G.snipux_input then for _, bind in ipairs(_G.snipux_input) do "
    "pcall(function() bind:remove() end) end _G.snipux_input = nil end\n"
)


def _shortcuts() -> list[str]:
    """Every one that is told of, as it is named: "Ctrl+Shift+S"."""
    with_letters = [f"{held}+{key}" for held in _HELD_WITH_LETTERS for key in LETTERS]
    typeless = [
        f"{held}{key}" for held in ("", *(f"{h}+" for h in _HELD_WITH_LETTERS))
        for key in TYPELESS
    ]
    return with_letters + typeless


def _hyprland_keys(shortcut: str) -> str:
    *held, key = shortcut.split("+")
    return " + ".join([*(name.upper() for name in held), _KEY_NAMES.get(key, key)])


def _bind_code() -> str:
    clicks = "".join(
        f"on({json.dumps(code)}, 'click,{button.name}', true)\n"
        for code, button in _BUTTONS.items()
    )
    keys = "".join(
        f"on({json.dumps(_hyprland_keys(each))}, {json.dumps('key,' + each)}, false)\n"
        for each in _shortcuts()
    )
    return (
        _REMOVE + "_G.snipux_input = {}\n"
        "local function on(keys, what, any_modifier) "
        "_G.snipux_input[#_G.snipux_input + 1] = hl.bind(keys, function() "
        "local at = hl.get_cursor_pos() if at then hl.dispatch(hl.dsp.event("
        f"string.format('{_EVENT},%s,%d,%d', what, math.floor(at.x), math.floor(at.y)))) "
        "end end, { non_consuming = true, ignore_mods = any_modifier }) end\n"
        + clicks + keys
    )


def _connect() -> socket.socket:
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    instance = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
    events = socket.socket(socket.AF_UNIX)
    try:
        events.connect(f"{runtime}/hypr/{instance}/.socket2.sock")
    except OSError:
        events.close()
        raise
    events.setblocking(False)
    return events


def _is_over_snipux(at: QPoint) -> bool:
    """Whether `at` is on a window of ours that is on screen. The recording's
    outline is not counted: it covers all of what is being recorded."""
    shown = {
        monitor.get("activeWorkspace", {}).get("id")
        for monitor in query("monitors") or []
    }
    for client in own_clients():
        if str(client.get("initialTitle", "")).startswith("snipux-recording-frame"):
            continue
        if not (client.get("pinned") or client.get("workspace", {}).get("id") in shown):
            continue
        (x, y), (width, height) = client.get("at", (0, 0)), client.get("size", (0, 0))
        if x <= at.x() < x + width and y <= at.y() < y + height:
            return True
    return False


def _told(line: str) -> Clicked | Pressed | None:
    """What one line of the event socket says, or None for anything else."""
    prefix = f"custom>>{_EVENT},"
    if not line.startswith(prefix):
        return None
    try:
        kind, what, x, y = line[len(prefix):].split(",")
        at = QPoint(int(x), int(y))
        if kind == "key":
            return Pressed(what)
        button = Button[what]
    except (ValueError, KeyError):
        return None
    return None if _is_over_snipux(at) else Clicked(button, at=(at.x(), at.y()))


class HyprlandInputWatch(InputWatch):
    """Raises OSError where Hyprland cannot be asked."""

    def __init__(self):
        self._events: socket.socket | None = _connect()
        self._unfinished = b""
        if not evaluates(_bind_code()):
            self.close()
            raise OSError("Hyprland would not take the binds")

    def poll(self) -> list[Clicked | Pressed]:
        if self._events is None:
            return []
        lines = (self._unfinished + self._read()).split(b"\n")
        self._unfinished = lines.pop()
        told = (_told(line.decode(errors="replace")) for line in lines)
        return [each for each in told if each is not None]

    def _read(self) -> bytes:
        """Everything waiting, without waiting for more."""
        read = b""
        try:
            while chunk := self._events.recv(4096):
                read += chunk
        except BlockingIOError:
            pass
        except OSError as problem:
            log.note(f"Note: Hyprland's events stopped: {problem}")
        return read

    def close(self) -> None:
        if self._events is None:
            return
        evaluates(_REMOVE)
        self._events.close()
        self._events = None
