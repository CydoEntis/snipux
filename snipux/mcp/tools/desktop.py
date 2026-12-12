"""`list_screens` and `list_windows`: what is where on the desktop."""

from __future__ import annotations

import json

from PySide6.QtCore import QRectF
from PySide6.QtGui import QGuiApplication

from snipux.capture import screens as desktop

from ..toolbox import Tool, text_content
from .machine import Machine

_NO_ARGUMENTS = {"type": "object", "properties": {}, "additionalProperties": False}


def _rect(rect: QRectF) -> dict:
    return {"x": rect.x(), "y": rect.y(), "width": rect.width(), "height": rect.height()}


def list_screens(_arguments: dict) -> list[dict]:
    primary = QGuiApplication.primaryScreen()
    screens = [
        {
            "index": index,
            "name": screen.name(),
            "primary": screen == primary,
            **_rect(QRectF(screen.geometry())),
            "scale": screen.devicePixelRatio(),
        }
        for index, screen in enumerate(desktop.all_screens())
    ]
    listing = {"desktop": _rect(desktop.virtual_desktop_geometry()), "screens": screens}
    return [text_content(json.dumps(listing, indent=1))]


def list_windows(machine: Machine, _arguments: dict) -> list[dict]:
    windows = machine.windows()
    if windows is None:
        return [text_content(
            "This desktop does not let one program see where another's windows are "
            "(most Wayland desktops do not), so no windows can be listed. Use list_screens, "
            "and a screen or region, instead."
        )]
    listing = [{"title": title, **_rect(rect)} for title, rect in windows]
    return [text_content(json.dumps({"windows": listing}, indent=1))]


def desktop_tools(machine: Machine) -> list[Tool]:
    return [
        Tool(
            "list_screens",
            "List the screens of this computer: each one's index, name, and where it "
            "sits on the desktop as x, y, width and height in logical pixels, "
            "virtual-desktop coordinates -- the space every screen position the "
            "other tools take is in. 'scale' is physical pixels per logical pixel, so "
            "a screenshot of a screen is width*scale pixels wide. 'desktop' is the "
            "rectangle all of them cover.",
            _NO_ARGUMENTS,
            list_screens,
        ),
        Tool(
            "list_windows",
            "List the windows on screen, topmost first where the system says: each "
            "one's title and its rectangle in logical pixels, virtual-desktop "
            "coordinates. Works on Windows, X11 and Hyprland; most Wayland desktops do "
            "not let one program see another's windows, and the reply says so.",
            _NO_ARGUMENTS,
            lambda arguments: list_windows(machine, arguments),
        ),
    ]
