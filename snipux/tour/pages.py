"""What the tour says, page by page. No widgets: the words, and which keys.

The shortcuts are handed in, as the controller found them bound, so a page
names the keys this user actually has -- and where one is off, or did not
take, says where in the tray to find the same thing instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from snipux.i18n import tr

# The jobs a page can name a shortcut for. The keys of what `tour_pages` takes.
SNIP, RECORD, RECENTS, TEXT = "snip", "record", "recents", "text"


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
            "panel", tr("The tray has the rest"),
            tr(
                "Click the Snipux icon in the tray for everything else: "
                "measure the screen, record steps, open the editor or change "
                "your settings."
            ),
            menu=_tray_rows(),
        ),
        Page(
            "check", tr("You're set"),
            tr(
                "Snipux waits in the tray until you need it. "
                "See this tour again from the tray menu or Settings."
            ),
        ),
    ]


def _tray_rows() -> tuple[str, ...]:
    """Rows of the tray menu the page about it draws, in the words the
    menu uses."""
    return (
        tr("Measure the screen"), tr("Record steps"), tr("Open editor"), tr("Settings..."),
    )


def _snip_page(shortcut: str | None) -> Page:
    title = tr("Snip anything")
    if shortcut is None:
        return Page("camera", title, tr(
            "Choose Snip in the tray menu to snip an area, a window or the "
            "whole screen. Then mark it up, copy it or save it."
        ))
    return Page("camera", title, tr(
        "Press {keys} to snip an area, a window or the whole screen. Then "
        "mark it up, copy it or save it.",
        keys=spoken(shortcut),
    ), key_caps(shortcut))


def _record_page(shortcut: str | None) -> Page:
    title = tr("Record your screen")
    if shortcut is None:
        return Page("record", title, tr(
            "Choose Snip in the tray menu, then pick Screen recording at the "
            "top. Trim it afterwards, then save it."
        ))
    return Page("record", title, tr(
        "Press {keys} to record an area or the whole screen. Trim it "
        "afterwards, then save it.",
        keys=spoken(shortcut),
    ), key_caps(shortcut))


def _recents_page(shortcut: str | None) -> Page:
    title = tr("Your recent snips")
    if shortcut is None:
        return Page("layers", title, tr(
            "Click the tray icon, or choose Show recents in its menu, to see "
            "everything you copied and saved lately."
        ))
    return Page("layers", title, tr(
        "Press {keys} to see everything you copied and saved lately. Or "
        "click the tray icon.",
        keys=spoken(shortcut),
    ), key_caps(shortcut))


def _text_page(shortcut: str | None) -> Page:
    title = tr("Copy text from anywhere")
    if shortcut is None:
        return Page("text", title, tr(
            "Choose Copy text from the screen in the tray menu, then drag a "
            "box round any words on the screen to copy them. QR codes too."
        ))
    return Page("text", title, tr(
        "Press {keys}, then drag a box round any words on the screen to copy "
        "them. QR codes too.",
        keys=spoken(shortcut),
    ), key_caps(shortcut))
