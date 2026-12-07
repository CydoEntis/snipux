"""What the tour says, page by page. No widgets: the words, and which keys.

The shortcuts are handed in, as the controller found them bound, so a page
names the keys this user actually has -- and where one is off, or did not
take, says where in the tray to find the same thing instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

# The jobs a page can name a shortcut for. The keys of what `tour_pages` takes.
SNIP, RECORD, RECENTS, TEXT = "snip", "record", "recents", "text"

# Rows of the tray menu the page about it draws: the words the menu uses.
TRAY_ROWS = ("Measure the screen", "Record steps", "Open editor", "Settings...")


@dataclass(frozen=True)
class Page:
    icon: str                       # a design icon, drawn big
    title: str
    text: str
    keys: tuple[str, ...] = ()      # key caps under the icon: ("Ctrl", "Alt", "S")
    menu: tuple[str, ...] = ()      # tray rows drawn in place of the icon


def key_caps(shortcut: str | None) -> tuple[str, ...]:
    """`Control+Alt+S` as the caps a keyboard has: Ctrl, Alt, S."""
    if not shortcut:
        return ()
    return tuple("Ctrl" if part == "Control" else part for part in shortcut.split("+"))


def spoken(shortcut: str | None) -> str:
    return "+".join(key_caps(shortcut))


def tour_pages(shortcuts: Mapping[str, str | None]) -> list[Page]:
    """`shortcuts` maps each job to its bound combination, or None."""
    return [
        _snip_page(shortcuts.get(SNIP)),
        _record_page(shortcuts.get(RECORD)),
        _recents_page(shortcuts.get(RECENTS)),
        _text_page(shortcuts.get(TEXT)),
        Page(
            "panel", "The tray has the rest",
            "Click the Snipux icon in the tray for everything else: "
            "measure the screen, record steps, open the editor or change your settings.",
            menu=TRAY_ROWS,
        ),
        Page(
            "check", "You're set",
            "Snipux waits in the tray until you need it. "
            "See this tour again from the tray menu or Settings.",
        ),
    ]


def _snip_page(shortcut: str | None) -> Page:
    what = "snip an area, a window or the whole screen. Then mark it up, copy it or save it."
    if shortcut is None:
        return Page("camera", "Snip anything", f"Choose Snip in the tray menu to {what}")
    return Page(
        "camera", "Snip anything", f"Press {spoken(shortcut)} to {what}", key_caps(shortcut)
    )


def _record_page(shortcut: str | None) -> Page:
    what = "Trim it afterwards, then save it."
    if shortcut is None:
        return Page(
            "record", "Record your screen",
            f"Choose Snip in the tray menu, then pick Screen recording at the top. {what}",
        )
    return Page(
        "record", "Record your screen",
        f"Press {spoken(shortcut)} to record an area or the whole screen. {what}",
        key_caps(shortcut),
    )


def _recents_page(shortcut: str | None) -> Page:
    what = "everything you copied and saved lately"
    if shortcut is None:
        return Page(
            "layers", "Your recent snips",
            f"Click the tray icon, or choose Show recents in its menu, to see {what}.",
        )
    return Page(
        "layers", "Your recent snips",
        f"Press {spoken(shortcut)} to see {what}. Or click the tray icon.",
        key_caps(shortcut),
    )


def _text_page(shortcut: str | None) -> Page:
    what = "drag a box round any words on the screen to copy them. QR codes too."
    if shortcut is None:
        return Page(
            "text", "Copy text from anywhere",
            f"Choose Copy text from the screen in the tray menu, then {what}",
        )
    return Page(
        "text", "Copy text from anywhere",
        f"Press {spoken(shortcut)}, then {what}",
        key_caps(shortcut),
    )
