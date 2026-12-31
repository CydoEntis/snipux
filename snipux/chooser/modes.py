"""The capture modes as the dropdown shows them."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from snipux.design import tokens
from snipux.i18n import tr

if TYPE_CHECKING:
    from .choices import Choices


class RowSpec(NamedTuple):
    """One mode's row. `aside` is what is read down the right-hand side: its
    key, with Last region's size, or why it cannot be picked."""

    value: str
    glyph: str
    label: str
    aside: str
    tooltip: str = ""
    disabled: bool = False


# In the dropdown's order, with `rail.icons` names.
MODE_GLYPHS = {
    "Region": "region",
    "Window": "window",
    "Full screen": "full",
    tokens.LAST_REGION_MODE: "last",
    tokens.ACTIVE_WINDOW_MODE: "windowActive",
    tokens.BROWSER_MODE: "panel",
    tokens.SCROLL_MODE: "scroll",
    tokens.FREEFORM_MODE: "lasso",
    tokens.WEBCAM_MODE: "camera",
}
LAST_REGION_KEY = "L"
SCROLL_KEY = "Shift S"
# Shift R was Last region before it had a letter of its own, and still is.
_SHIFTED = {"S": tokens.SCROLL_MODE, "R": tokens.LAST_REGION_MODE}


def mode_for_key(letter: str, shifted: bool) -> str | None:
    if shifted and letter in _SHIFTED:
        return _SHIFTED[letter]
    if letter == LAST_REGION_KEY:
        return tokens.LAST_REGION_MODE
    return tokens.MODE_KEYS.get(letter)


def mode_rows(choices: Choices) -> list[RowSpec]:
    notes = {label: note for label, _glyph, note in tokens.CAPTURE_MODES}
    notes[tokens.LAST_REGION_MODE] = tokens.LAST_REGION_NOTE
    if choices.kind == "record":
        notes.update(tokens.RECORD_MODE_NOTE)
    rows = []
    for mode, glyph in MODE_GLYPHS.items():
        reason = choices.unavailable_reason(mode)
        rows.append(
            RowSpec(
                mode, glyph, tokens.mode_label(mode), reason or _aside(mode, choices),
                tooltip=reason or notes[mode], disabled=reason is not None,
            )
        )
    return rows


def _aside(mode: str, choices: Choices) -> str:
    """How the mode is aimed, or the key that picks it."""
    if mode == "Region":
        return tr("Drag")
    if mode == "Window":
        return tr("Click")
    if mode == tokens.SCROLL_MODE:
        return SCROLL_KEY
    if mode != tokens.LAST_REGION_MODE:
        return next((key for key, each in tokens.MODE_KEYS.items() if each == mode), "")
    size = choices.last_region_size
    if size is None:
        return LAST_REGION_KEY
    return f"{round(size.width())} × {round(size.height())}   {LAST_REGION_KEY}"
