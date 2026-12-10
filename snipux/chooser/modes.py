"""The capture modes as the chooser shows them: their glyphs, and the menu's
rows for what has been chosen so far."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from snipux.design import tokens

if TYPE_CHECKING:
    from .choices import Choices


class RowSpec(NamedTuple):
    """One row of the mode menu.

    `subtitle` is Last region's dimensions or, for a row that cannot be
    picked, the reason -- one slot for both, so a greyed row explains itself
    where Last region says what it would restore. No row carries a note:
    what a mode does is its tooltip, and the hint pill once it is chosen.
    """

    value: str
    glyph: str
    label: str
    shortcut: str
    subtitle: str = ""
    subtitle_mono: bool = False
    tooltip: str = ""
    disabled: bool = False


MODE_GLYPHS = {
    **{label: glyph for label, glyph, _note in tokens.CAPTURE_MODES},
    tokens.LAST_REGION_MODE: tokens.LAST_REGION_GLYPH,
}


def mode_rows(choices: Choices) -> tuple[list[RowSpec], RowSpec]:
    """The menu's capture modes, and Last region for under the rule."""
    keys = {mode: key for key, mode in tokens.MODE_KEYS.items()}
    notes = tokens.RECORD_MODE_NOTE if choices.kind == "record" else {}
    rows = []
    for label, glyph, note in tokens.CAPTURE_MODES:
        reason = choices.unavailable_reason(label)
        rows.append(
            RowSpec(
                label, glyph, tokens.mode_label(label), keys.get(label, ""),
                subtitle=reason or "", tooltip=notes.get(label, note),
                disabled=reason is not None,
            )
        )
    return rows, _last_region_row(choices)


def _last_region_row(choices: Choices) -> RowSpec:
    reason = choices.unavailable_reason(tokens.LAST_REGION_MODE)
    subtitle = reason or ""
    size = choices.last_region_size
    if reason is None and size is not None:
        subtitle = f"{round(size.width())} × {round(size.height())}"
    return RowSpec(
        tokens.LAST_REGION_MODE, tokens.LAST_REGION_GLYPH,
        tokens.mode_label(tokens.LAST_REGION_MODE),
        tokens.LAST_REGION_SHORTCUT,
        subtitle=subtitle, subtitle_mono=reason is None,
        tooltip=tokens.LAST_REGION_NOTE, disabled=reason is not None,
    )
