"""The lessons about what is done to a picture after it is taken."""

from __future__ import annotations

from snipux.i18n import tr
from snipux.tour import Page


def mark_up() -> list[Page]:
    return [
        Page("pen", tr("Draw on the picture"), tr(
            "After you drag a selection, a bar of tools appears beside it. Pick "
            "the pen, highlighter, rectangle, ellipse, line or arrow and draw "
            "straight on the picture. The highlighter snaps to lines of text."
        )),
        Page("text", tr("Add words and numbers"), tr(
            "Text types a label. Numbered steps count things off in order. A "
            "callout is a box with a tail that points at something, and stamps "
            "add a check, a cross, a star or a badge such as NEW or FIXED."
        )),
        Page("sliders", tr("Change how a mark looks"), tr(
            "Every tool keeps its own colour, fill, and solid, dashed or dotted "
            "line. In the editor you can also select a mark afterwards to move "
            "it, resize it, restyle it or retype it."
        )),
        Page("check", tr("Undo, then finish"), tr(
            "Undo and redo work the same in a snip and in the editor. When it "
            "looks right, copy it, save it, or do both at once."
        )),
    ]


def pin() -> list[Page]:
    return [
        Page("pin", tr("Keep it where it was cut"), tr(
            "Pin a snip and it stays on top of every other window, exactly "
            "where you cut it. Handy for a reference you want to read while you "
            "work in something else."
        )),
        Page("layers", tr("Pin from Recents too"), tr(
            "Open your recents and float any earlier copy or save on the "
            "screen the same way. Unpin it when you are done with it."
        )),
    ]


def beautify() -> list[Page]:
    return [
        Page("crop", tr("Open anything in the editor"), tr(
            "Choose Open editor in the tray menu, drop an image on it, or open "
            "a file with Snipux. Crop it, mark it up and save it, the same as a "
            "fresh snip."
        )),
        Page("image", tr("Put it on a backdrop"), tr(
            "Backdrop sets the picture on a background with round corners and a "
            "shadow, ready to share. Turn on the option to add it to every new "
            "capture."
        )),
    ]
