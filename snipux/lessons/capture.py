"""The lessons about taking a picture of something special."""

from __future__ import annotations

from snipux.i18n import tr
from snipux.tour import Page


def hide_private() -> list[Page]:
    return [
        Page("blackout", tr("Blur, pixelate or black out"), tr(
            "Blur, Pixelate and Redact in the snip's tool bar cover whatever "
            "you drag over. Use them on a name, a face or an address before "
            "you share."
        )),
        Page("eyeOff", tr("Let Snipux find them"), tr(
            "Turn on Hide sensitive before you snip, and passwords, keys and "
            "card numbers it can read in the picture are blacked out for you. "
            "It needs Windows, or tesseract installed on Linux."
        )),
        Page("keyboard", tr("Add your own words"), tr(
            "Settings, under Privacy, takes words, field names and patterns "
            "of your own that are always hidden."
        )),
    ]


def scrolling_screenshot() -> list[Page]:
    return [
        Page("scroll", tr("Choose Scroll"), tr(
            "Pick Scroll in the capture mode, then drag around the part of the "
            "screen that scrolls: a long page, a chat, a document."
        )),
        Page("select", tr("Scroll it yourself"), tr(
            "Scroll down slowly while Snipux watches. You scroll, so it works "
            "in any program. If you go too fast it asks you to scroll back a "
            "little."
        )),
        Page("check", tr("One tall picture"), tr(
            "When you stop, the pieces are joined into a single picture that "
            "opens like any other snip. It scrolls down, not sideways, and is "
            "not on every desktop yet."
        )),
    ]


def screen_tools() -> list[Page]:
    return [
        Page("zoom", tr("Measure the screen"), tr(
            "Choose Screen ruler in the tray menu. Hover to see how big "
            "something is, drag to measure a distance, and click to copy it."
        )),
        Page("pen", tr("Draw on the live screen"), tr(
            "Draw with a pen, highlighter, arrow, box or ellipse right over "
            "what is on screen, for a call or a recording. Marks fade like a "
            "laser pointer, or stay until you clear them."
        )),
        Page("step", tr("Make a how-to guide"), tr(
            "Choose Make a how-to guide in the tray menu, then click through "
            "what you are showing. Snipux takes a numbered picture at each "
            "click, and you save the result as a guide."
        )),
    ]
