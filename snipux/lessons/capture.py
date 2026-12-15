"""The lessons about taking and marking up a picture."""

from __future__ import annotations

from typing import Mapping

from snipux.i18n import tr
from snipux.tour.pages import key_caps

from .model import PAGE_PREFIX, SNIP, SNIP_KEYS, Scene, Step


def drag_a_box(keys: Mapping[str, str | None]) -> Step:
    return Step(
        tr("Drag around what you want"),
        tr(
            "Press the snip shortcut, or choose Snip in the tray menu. The "
            "screen freezes: drag a box around the part you want, and the "
            "rest dims."
        ),
        Scene("select"), key_caps(keys.get(SNIP_KEYS)), SNIP,
    )


def mark_up(keys: Mapping[str, str | None]) -> list[Step]:
    return [
        drag_a_box(keys),
        Step(tr("Pick a tool and draw"), tr(
            "The bar under the box has the tools. Pick one, like the arrow, and "
            "drag on the picture. Shapes, numbers and blur each hold a few: "
            "choose one in the drawer that slides out."
        ), Scene("rail", "arrow", "arrow"), action=SNIP),
        Step(tr("Number things in order"), tr(
            "Numbers puts 1, 2, 3 wherever you click, to show the order to do "
            "things in. Text types a label, and stamps add a check, a cross or "
            "a star."
        ), Scene("rail", "step", "numbers"), action=SNIP),
        Step(tr("Copy it, or finish another way"), tr(
            "Copy puts it on the clipboard, ready to paste anywhere. The arrow "
            "beside it saves it, opens it in the editor or pins it instead. "
            "Ctrl+Z takes back the last mark."
        ), Scene("finish", "copy", "copied"), ("Ctrl", "C"), SNIP),
    ]


def hide_private(keys: Mapping[str, str | None]) -> list[Step]:
    return [
        Step(tr("Blur what you drag over"), tr(
            "Pick Blur on the bar and drag over a name, a face or an address. "
            "Press B to switch between blur, pixelate, black out and spotlight."
        ), Scene("rail", "blur", "blur"), ("B",), SNIP),
        Step(tr("Let Snipux find secrets"), tr(
            "Turn on Hide sensitive in the bar at the top before you drag. "
            "Passwords, keys and card numbers it can read are blacked out for "
            "you. It needs Windows, or tesseract installed on Linux."
        ), Scene("chooser", "hide", "secrets"), action=SNIP),
        Step(tr("Add words of your own"), tr(
            "Settings, under Privacy, takes words, field names and patterns "
            "that are always hidden, like a project's code name."
        ), Scene("settings", "words", "typed"), action=PAGE_PREFIX + "privacy"),
    ]


def scrolling_screenshot(keys: Mapping[str, str | None]) -> list[Step]:
    return [
        Step(tr("Choose Scroll"), tr(
            "Start a snip, open the menu in the bar at the top and pick Scroll, "
            "or just press Shift+S."
        ), Scene("modes", "scroll"), ("Shift", "S"), SNIP),
        Step(tr("Drag around what scrolls"), tr(
            "Drag a box around the part that scrolls, such as a web page, a "
            "chat or a document. Leave out anything that stays still."
        ), Scene("select", effect="page"), action=SNIP),
        Step(tr("Scroll slowly, then press Done"), tr(
            "Scroll down with the wheel while Snipux watches. Too fast and it "
            "asks you to go back a little. Press Done and the pieces become "
            "one tall picture."
        ), Scene("scrolling", "done"), action=SNIP),
    ]


def pin(keys: Mapping[str, str | None]) -> list[Step]:
    return [
        Step(tr("Choose Pin"), tr(
            "Snip something, then open the arrow beside Copy and choose Pin."
        ), Scene("finish", "pin", "pinned"), action=SNIP),
        Step(tr("It stays on top"), tr(
            "The picture floats over every window, right where you cut it. "
            "Drag it anywhere. Press Esc or its close button when you are done. "
            "Recents can pin an earlier snip too."
        ), Scene("pin"), action=SNIP),
    ]
