"""The live recording's own chrome: its control bar and its boundary."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from typing import Callable

from PySide6.QtCore import QCoreApplication, QEventLoop, QPoint, QSize, Qt
from PySide6.QtGui import QGuiApplication

from .ctl import evaluates
from .rules import retire_rules_code

_BeforeMap = Callable[[str], None]

# Mapping reaches Hyprland asynchronously, so `find` looks this many times.
_MAP_ATTEMPTS = 12


def _static_rule_code(screen, top_left: QPoint, size: QSize, title: str, role: str) -> str:
    """Lua that opens the window titled `title` at `top_left`, floating."""
    geometry = screen.geometry()
    local_x = top_left.x() - geometry.x()
    local_y = top_left.y() - geometry.y()
    title_pattern = f"^{re.escape(title)}$"
    # One rule per role, replaced each time, not one per geometry: the
    # geometry is a region somebody dragged, so no two recordings share
    # one, and Hyprland kept every rule ever made until it restarted.
    variable = "snipux_recording_v2_" + re.sub(r"[^A-Za-z0-9_]", "_", role)
    return (
        retire_rules_code("snipux_recording_rule_") + "\n"
        f"if _G.{variable} then "
        f"pcall(function() _G.{variable}:set_enabled(false) end) end\n"
        f"_G.{variable} = hl.window_rule({{ "
        # Named for the role alone, so Hyprland -- which keys a rule
        # by name -- updates the last one; `enabled` because that one
        # was just switched off.
        f"name = {json.dumps('snipux-recording-' + role)}, enabled = true, "
        f"match = {{ title = {json.dumps(title_pattern)} }}, "
        "no_anim = true, animation = 'none', float = true, pin = true, "
        "no_initial_focus = true, no_blur = true, no_shadow = true, "
        f"monitor = {json.dumps(screen.name() + ' silent')}, "
        f"move = {{ {local_x}, {local_y} }}, "
        f"size = {{ {size.width()}, {size.height()} }}, "
        # Omarchy's floating workspaces put a title bar on every
        # window; on the outline that is a bar reading
        # "snipux-recording-frame-0-..." across the top of the region.
        "border_size = 0, rounding = 0, decorate = false })"
    )


def prepare(
    widget, top_left: QPoint, size: QSize, *, role: str, before_map: _BeforeMap
) -> bool:
    """Install exact static geometry before recording chrome maps, and tell
    `before_map` the title it will map under."""
    screen = QGuiApplication.screenAt(
        QPoint(
            top_left.x() + size.width() // 2,
            top_left.y() + size.height() // 2,
        )
    )
    if screen is None or not screen.name():
        return False

    identity = (
        f"{role}-{screen.name()}-{top_left.x()}-{top_left.y()}-"
        f"{size.width()}-{size.height()}"
    )
    title = f"snipux-recording-{identity}"
    if not evaluates(_static_rule_code(screen, top_left, size, title, role)):
        return False

    # Qt Tool surfaces publish an empty title to Hyprland.  Once the
    # selection overlay has closed these can be ordinary frameless
    # windows; WindowStaysOnTopHint and the compositor rule keep their HUD
    # behaviour while making the exact initial-title match available.
    flags = widget.windowFlags()
    flags &= ~Qt.WindowType.Tool
    flags |= Qt.WindowType.Window
    widget.setWindowFlags(flags)
    widget.setWindowTitle(title)
    before_map(title)
    return True


def place(selector: str, top_left: QPoint, size: QSize) -> bool:
    """Float, pin, size and place one already-identified client."""
    selector_lua = json.dumps(selector)
    return evaluates(
        f"local w={selector_lua}; "
        "hl.dispatch(hl.dsp.window.set_prop({prop='no_anim', value='1', window=w})); "
        "hl.dispatch(hl.dsp.window.set_prop({prop='no_blur', value='1', window=w})); "
        "hl.dispatch(hl.dsp.window.set_prop({prop='no_shadow', value='1', window=w})); "
        "hl.dispatch(hl.dsp.window.set_prop({prop='decorate', value='0', window=w})); "
        "hl.dispatch(hl.dsp.window.set_prop({prop='rounding', value='0', window=w})); "
        # 'on', never 'set': Hyprland takes any action it does not know
        # as a toggle and says "ok". The bar is placed again on every
        # tick of a recording, so 'set' tiled it every other second --
        # across the whole workspace, in the middle of the recording --
        # and left the finished bar tiled as often as not.
        "hl.dispatch(hl.dsp.window.float({action='on', window=w})); "
        "hl.dispatch(hl.dsp.window.pin({action='on', window=w})); "
        f"hl.dispatch(hl.dsp.window.resize({{x={size.width()}, "
        f"y={size.height()}, relative=false, window=w}})); "
        f"hl.dispatch(hl.dsp.window.move({{x={top_left.x()}, y={top_left.y()}, "
        "relative=false, window=w})); "
        "hl.dispatch(hl.dsp.window.alter_zorder({mode='top', window=w}))"
    )


def _clients() -> list | None:
    """Every window Hyprland has; None when it could not be asked."""
    try:
        result = subprocess.run(
            ["hyprctl", "clients", "-j"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        return json.loads(result.stdout) if result.returncode == 0 else []
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return None


def _address_by_title(clients: list, title: str) -> str | None:
    return _only_address(
        client
        for client in clients
        if title
        and client.get("pid") == os.getpid()
        and title in (client.get("title"), client.get("initialTitle"))
    )


def _address_by_size(clients: list, size: QSize) -> str | None:
    return _only_address(
        client
        for client in clients
        if client.get("pid") == os.getpid()
        and client.get("floating") is True
        and client.get("size") == [size.width(), size.height()]
    )


def _only_address(clients) -> str | None:
    """The address of the one client that has one, or None."""
    addresses = [client["address"] for client in clients if client.get("address")]
    return addresses[0] if len(addresses) == 1 else None


def find(size: QSize, *, title: str = "") -> str | None:
    """Return the address selector for this process's mapped HUD.

    The Hyprland path changes the original Qt ``Tool`` into an ordinary
    frameless window before its first map, so its private initial title
    is the stable identity even while the bar changes size between live
    and finished states.  Keep the exact-size lookup as a fallback for
    older/tool surfaces whose Wayland title Hyprland reports as empty.

    Mapping reaches Hyprland asynchronously.  Give it a short bounded
    window to appear instead of declaring failure on the first IPC read
    and removing controls that would have existed one frame later.
    """
    for attempt in range(_MAP_ATTEMPTS):
        clients = _clients()
        if clients is None:
            return None
        address = _address_by_title(clients, title) or _address_by_size(clients, size)
        if address is not None:
            return f"address:{address}"
        if attempt < _MAP_ATTEMPTS - 1:
            time.sleep(0.025)
            QCoreApplication.processEvents(
                QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            )
    return None


def place_controls(
    widget, top_left: QPoint, size: QSize, before_map: _BeforeMap
) -> bool:
    """Place the live-recording bar.

    Wayland intentionally ignores a client's requested top-left.  Unlike
    GNOME, Hyprland exposes an IPC dispatcher for placing a particular
    floating window, so use that narrow compositor capability without
    claiming that arbitrary Qt windows are placeable.  The title is
    private to this one frameless control window and there can only be
    one active recording, making the selector exact and unambiguous.

    Pinning keeps Stop reachable if the user changes workspace while a
    recording is live.  Every failure degrades to False; the controller
    then removes the bar rather than risk filming it.
    """
    # The first placement happens before the live HUD is mapped.  Giving
    # Hyprland its floating geometry then prevents the ordinary tiled
    # configure that would otherwise resize every window on the workspace
    # for a frame.  Later calls reposition the already-visible HUD as its
    # controls change width.
    if hasattr(widget, "isVisible") and not widget.isVisible():
        return prepare(
            widget, top_left, size, role="controls", before_map=before_map
        )

    selector = find(size, title=widget.windowTitle())
    if selector is None:
        return False
    return place(selector, top_left, size)


def show_frame(widgets, before_map: _BeforeMap) -> bool:
    """Place and map each live-recording edge.

    Each edge gets an exact static rule before it maps.  It therefore
    enters the compositor already floating at its final geometry instead
    of briefly joining the tiled layout and making the desktop jump.

    Only the four narrow border windows reach this path.  The portable
    live scrim uses monitor-sized translucent panels; leaving those off
    Hyprland avoids making a large compositor surface part of recording
    startup merely for decoration.
    """
    for number, widget in enumerate(widgets):
        top_left = QPoint(widget.pos())
        size = QSize(widget.size())
        role = f"frame-{number}"
        if not prepare(widget, top_left, size, role=role, before_map=before_map):
            return False
        widget.show()
    return True
