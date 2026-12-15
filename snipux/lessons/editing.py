"""The lessons about the editor and the tools for the live screen."""

from __future__ import annotations

from typing import Mapping

from snipux.i18n import tr
from snipux.tour.pages import key_caps

from .model import DRAW_KEYS, EDITOR, TEXT_KEYS, Scene, Step


def beautify(keys: Mapping[str, str | None]) -> list[Step]:
    return [
        Step(tr("Open the editor"), tr(
            "Choose Open editor in the tray menu, then drop a picture on it or "
            "pick a recent one. Edit, beside Copy on a fresh snip, opens it too."
        ), Scene("tray", "editor"), action=EDITOR),
        Step(tr("Add a backdrop"), tr(
            "Press Backdrop under the picture. It sits on a background with "
            "round corners and a shadow, ready to share. Crop and mark up from "
            "the bar at the side."
        ), Scene("editor", "backdrop", "backdrop"), action=EDITOR),
    ]


def screen_tools(keys: Mapping[str, str | None]) -> list[Step]:
    return [
        Step(tr("Measure anything"), tr(
            "In the tray menu, choose Tools, then Screen ruler. Hover to see how "
            "big something is, drag to measure a distance, and click to copy it."
        ), Scene("tray", "measure", "ruler"), action="measure"),
        Step(tr("Draw on the live screen"), tr(
            "Draw over whatever is showing, for a call or a recording. Marks "
            "fade like a laser pointer, or stay until you clear them."
        ), Scene("tray", "draw", "draw"), key_caps(keys.get(DRAW_KEYS)), "draw"),
        Step(tr("Copy text off the screen"), tr(
            "Choose Copy text from the screen, then drag a box round any words "
            "you can see, even in a picture, or round a QR code. Paste them "
            "anywhere."
        ), Scene("tray", "text", "text"), key_caps(keys.get(TEXT_KEYS)), "text"),
        Step(tr("Make a how-to guide"), tr(
            "Choose Make a how-to guide, then click through what you are "
            "showing. Snipux takes a numbered picture at each click, and you "
            "save them as one guide."
        ), Scene("tray", "steps", "guide"), action="steps"),
    ]
