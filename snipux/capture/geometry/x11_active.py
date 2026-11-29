"""The X11 window that has focus, as `xprop` and `xwininfo` report it."""

from __future__ import annotations

import os
import re
import shutil

from PyQt6.QtCore import QRectF

from ..session import detect_session_type
from .furniture import is_furniture
from .x11_query import run_x11_query, xprop_extents, xprop_field


def active_window() -> "tuple[str, QRectF] | None":
    """`(title, rect)` of the X11 window that has focus, or None.

    What both X11 providers answer `active_window()` with. Named by
    `_NET_ACTIVE_WINDOW` and measured with `xwininfo -id`, rather than
    looked up in either provider's window list, because neither list is
    sure to hold it under that id. Mutter reparents a window with
    server-side decorations into a frame window, so `xwininfo -root
    -children` lists the frame while `_NET_ACTIVE_WINDOW` names the client
    inside it. Measured on GNOME 46 X11: Slack's client 0x3800004 sat
    14px inside frame 0x60003a, and was in no root-children list at all.

    The client rect is then adjusted to the frame the compositor draws. It
    grows by `_NET_FRAME_EXTENTS`, the server-side title bar the client
    does not include, and shrinks by `_GTK_FRAME_EXTENTS`, the transparent
    margin a client-decorated window draws its own shadow into. Measured on
    the same desktop: Slack 0,0,37,0, Nautilus 61,61,55,67 -- a client rect
    122px wider than the window anyone sees. A maximised Brave set neither,
    and its client rect was exactly its monitor.

    X11 root coordinates, used as absolute logical coordinates exactly as
    both X11 providers use `wmctrl`'s and `xwininfo`'s numbers, so this and
    a Window-mode pick agree about which space they are in.

    None, never an exception, for anything it cannot name: a session that
    is not X11 (Xwayland would only ever know about other X11 clients), no
    `xprop` or `xwininfo`, no focused window, a window of this process, a
    minimised or unmapped window, or the desktop or a dock -- clicking the
    desktop on GNOME focuses its desktop-icons window, which covers the
    whole monitor.
    """
    if detect_session_type() != "x11":
        return None
    if shutil.which("xprop") is None or shutil.which("xwininfo") is None:
        return None

    win_id = _active_window_id()
    if win_id is None:
        return None
    props = run_x11_query([
        "xprop", "-id", win_id,
        "_NET_WM_PID", "_NET_WM_STATE", "_NET_WM_WINDOW_TYPE",
        "_NET_FRAME_EXTENTS", "_GTK_FRAME_EXTENTS", "_NET_WM_NAME",
    ])
    if props is None or not _worth_capturing(props):
        return None
    client = _client_rect(win_id)
    if client is None:
        return None
    rect = _as_drawn(client, props)
    if rect.width() <= 0 or rect.height() <= 0:
        return None
    return _title(props), rect


def _active_window_id() -> "str | None":
    root = run_x11_query(["xprop", "-root", "_NET_ACTIVE_WINDOW"])
    match = re.search(r"window id # (0x[0-9a-fA-F]+)", root or "")
    if match is None or int(match.group(1), 16) == 0:
        return None
    return match.group(1)


def _worth_capturing(props: str) -> bool:
    """Not one of ours, not minimised, not the desktop or a dock."""
    if (xprop_field(props, "_NET_WM_PID") or "").strip() == str(os.getpid()):
        return False
    # Minimised, on GNOME, is this state and not an unmapped window: a
    # minimised Software Updater still reported `IsViewable`.
    if "_NET_WM_STATE_HIDDEN" in (xprop_field(props, "_NET_WM_STATE") or ""):
        return False
    return not is_furniture(xprop_field(props, "_NET_WM_WINDOW_TYPE") or "")


def _client_rect(win_id: str) -> "QRectF | None":
    """The client window's rect in X11 root coordinates, if it is mapped."""
    info = run_x11_query(["xwininfo", "-id", win_id])
    if info is None or not re.search(
        r"^\s*Map State:\s*IsViewable\s*$", info, re.MULTILINE
    ):
        return None
    fields = dict(re.findall(
        r"^\s*(Absolute upper-left X|Absolute upper-left Y|Width|Height):\s*(-?\d+)\s*$",
        info,
        re.MULTILINE,
    ))
    if len(fields) != 4:
        return None
    return QRectF(
        int(fields["Absolute upper-left X"]),
        int(fields["Absolute upper-left Y"]),
        int(fields["Width"]),
        int(fields["Height"]),
    )


def _as_drawn(client: QRectF, props: str) -> QRectF:
    """The frame the compositor draws around the client window."""
    frame_left, frame_right, frame_top, frame_bottom = xprop_extents(
        xprop_field(props, "_NET_FRAME_EXTENTS")
    )
    shadow_left, shadow_right, shadow_top, shadow_bottom = xprop_extents(
        xprop_field(props, "_GTK_FRAME_EXTENTS")
    )
    return QRectF(
        client.x() - frame_left + shadow_left,
        client.y() - frame_top + shadow_top,
        client.width() + frame_left + frame_right - shadow_left - shadow_right,
        client.height() + frame_top + frame_bottom - shadow_top - shadow_bottom,
    )


def _title(props: str) -> str:
    title = xprop_field(props, "_NET_WM_NAME") or ""
    if len(title) >= 2 and title.startswith('"') and title.endswith('"'):
        title = re.sub(r"\\(.)", r"\1", title[1:-1])
    return title
