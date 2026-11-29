"""Snipux's ordinary windows: their title bars, maximising, minimising."""

from __future__ import annotations

import re
import shutil
import subprocess

from .ctl import evaluates, own_clients


def keep_second_title_bar_off(app_id: str) -> None:
    """Keep a second title bar off Snipux's own windows.

    Omarchy's floating workspaces draw a title bar, with its own
    minimise, maximise and close, on every window there. Snipux's
    windows already have one, so each showed two, stacked. `decorate`
    is the rule that plugin honours.

    Sent on every show, by name, so it is replaced rather than piled
    up: a Hyprland reload drops runtime rules, and a resident process
    outlives many reloads.
    """
    evaluates(
        "hl.window_rule({ name = 'snipux-own-chrome', enabled = true, "
        f"match = {{ class = '^{re.escape(app_id)}$' }}, "
        "decorate = false })"
    )


def maximised(widget) -> bool | None:
    """Hyprland tells every window it is maximised, tiled or floating,
    so that toolkits square their corners off. Qt believes it, which
    left Snipux's title bars showing Restore from the start and
    refusing to be dragged. What is true is what Snipux last asked
    Hyprland for."""
    return bool(getattr(widget, "_hyprland_maximised", False))


def window_of(widget) -> dict | None:
    """Hyprland's record of `widget`, or None when it cannot be told
    apart. Hyprland names no window by the process's own handle, so it
    is found among this process's windows by title and size; two
    editors showing the same file at the same size are settled by
    which was focused last, which is the one whose button was just
    clicked."""
    size = [widget.width(), widget.height()]
    matches = [
        client
        for client in own_clients()
        if client.get("title") == widget.windowTitle()
        and client.get("size") == size
    ]
    if not matches:
        return None
    return min(matches, key=lambda client: client.get("focusHistoryID", 0))


def address_of(widget) -> str | None:
    window = window_of(widget)
    return None if window is None else window["address"]


def toggle_maximised(widget) -> bool:
    """Maximise through Hyprland's own dispatcher.

    Omarchy suppresses the maximise request every client sends
    (`suppress_event = "maximize"`), so the title bar's button did
    nothing at all, and left Qt believing the window was maximised.
    """
    address = address_of(widget)
    if address is None:
        return False
    if not evaluates(
        "hl.dispatch(hl.dsp.window.fullscreen({ mode = 'maximized', "
        f"action = 'toggle', window = 'address:{address}' }}))"
    ):
        return False
    # Asked rather than flipped: Omarchy's own maximise key reaches
    # the same window without Snipux hearing about it.
    # By address: the widget has not been resized yet, so it can no
    # longer be found by its size.
    widget._hyprland_maximised = any(
        client["address"] == address and client.get("fullscreen") == 1
        for client in own_clients()
    )
    return True


def minimise(widget) -> bool:
    """Hyprland has no minimise of its own. Omarchy supplies one for
    its floating workspaces, where its dock brings the window back, and
    does nothing on a tiled one -- so where that exists it is used, and
    elsewhere the button stays Qt's, which Hyprland ignores."""
    if shutil.which("omarchy-hyprland-window-minimize") is None:
        return False
    address = address_of(widget)
    if address is None:
        return False
    try:
        subprocess.run(
            ["omarchy-hyprland-window-minimize", address],
            capture_output=True,
            timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return True
