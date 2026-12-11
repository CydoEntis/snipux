"""Which part of the desktop a tool is asked about: a screen, a region or a
window, or all of it. Every rect here is in logical pixels, virtual-desktop
coordinates -- the space `QScreen.geometry()` and `Frame.crop` share."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF

from snipux.capture import screens as desktop

from ..toolbox import ToolError
from . import arguments as read
from .machine import Machine

_SPACE = "logical pixels in virtual-desktop coordinates, as list_screens reports them"

TARGET_PROPERTIES = {
    "screen": {
        "type": "integer",
        "minimum": 0,
        "description": "Only this screen, by its index in list_screens.",
    },
    "region": {
        **read.RECT_SCHEMA,
        "description": f"Only this rectangle of the desktop, in {_SPACE}.",
    },
    "window": {
        "type": "string",
        "description": (
            "Only the window whose title contains this text (case does not matter), "
            "as list_windows gives it. Not available where list_windows is not."
        ),
    },
}


@dataclass(frozen=True)
class Area:
    """`rect` is None for the whole desktop. `name` says what it is, for a
    reply and for the note on stderr."""

    rect: QRectF | None
    name: str


def chosen_area(arguments: dict, machine: Machine) -> Area:
    given = [name for name in TARGET_PROPERTIES if arguments.get(name) is not None]
    if len(given) > 1:
        raise ToolError("Give at most one of screen, region or window.")
    if not given:
        return Area(None, "the whole desktop")
    if given[0] == "screen":
        return _screen(arguments)
    if given[0] == "region":
        return _region(arguments)
    return _window(arguments, machine)


def _screen(arguments: dict) -> Area:
    screens = desktop.all_screens()
    if not screens:
        raise ToolError("Qt reports no screens on this computer.")
    index = read.whole_number(arguments, "screen", None, 0, len(screens) - 1)
    screen = screens[index]
    return Area(QRectF(screen.geometry()), f"screen {index} ({screen.name()})")


def _region(arguments: dict) -> Area:
    asked = read.rect(arguments["region"], "'region'")
    return Area(_on_the_desktop(asked, "region"), "the region " + describe(asked))


def _window(arguments: dict, machine: Machine) -> Area:
    wanted = read.text(arguments, "window") or ""
    windows = machine.windows()
    if windows is None:
        raise ToolError(
            "This desktop does not let one program see where another's windows are "
            "(most Wayland desktops do not), so a window cannot be picked by its title. "
            "Use 'screen' or 'region' instead."
        )
    matches = [(title, rect) for title, rect in windows if wanted.lower() in title.lower()]
    if not matches:
        titles = "; ".join(title for title, _rect in windows[:20] if title) or "none"
        raise ToolError(f"No window's title contains {wanted!r}. Windows open now: {titles}.")
    title, rect = matches[0]
    return Area(_on_the_desktop(rect, "window"), f"the window {title!r}")


def _on_the_desktop(rect: QRectF, name: str) -> QRectF:
    """The part of `rect` on a screen. A window half off the desktop is cut
    to what can be seen, rather than padded with pixels nobody has."""
    whole = desktop.virtual_desktop_geometry()
    visible = rect.intersected(whole)
    if visible.isEmpty():
        raise ToolError(
            f"The {name} {describe(rect)} is off the desktop, which is {describe(whole)}."
        )
    return visible


def describe(rect: QRectF) -> str:
    return (
        f"x={rect.x():g}, y={rect.y():g}, "
        f"width={rect.width():g}, height={rect.height():g}"
    )
