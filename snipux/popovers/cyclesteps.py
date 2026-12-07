"""Fill, line and snap: the states a click steps through, and their names."""

from __future__ import annotations

from snipux import design
from snipux.i18n import tr

from .stylekeys import LINE_STYLE_KEY


def cycle_step(cycle: list[tuple], name: str) -> tuple[tuple, tuple]:
    """The entry `name` is in a click-through `cycle`, and the one a click
    moves on to. A name the cycle does not know reads as its first entry.
    """
    names = [entry[0] for entry in cycle]
    index = names.index(name) if name in names else 0
    return cycle[index], cycle[(index + 1) % len(cycle)]


def cycle_of(kind: str) -> list[tuple]:
    """The click-through cycle a `_CycleButton` of `kind` steps through."""
    return {
        "fill": design.tokens.FILL_CYCLE,
        "dash": design.tokens.DASH_CYCLE,
        "snap": design.tokens.SNAP_CYCLE,
    }[kind]


def cycle_tooltip(kind: str, state: str) -> str:
    if kind == "fill":
        (_name, label), (_next, next_label) = cycle_step(design.tokens.FILL_CYCLE, state)
        return tr("Fill · {now} → click for {next}", now=label, next=next_label)
    if kind == "snap":
        (_name, label), (_next, next_label) = cycle_step(design.tokens.SNAP_CYCLE, state)
        return tr("{now} → click for {next}", now=label, next=next_label)
    (_name, _pattern, label), (_next, _next_pattern, next_label) = cycle_step(
        design.tokens.DASH_CYCLE, state
    )
    return tr(
        "Line · {now} → click for {next} — {key}",
        now=label, next=next_label, key=LINE_STYLE_KEY,
    )
