"""What there is to add, and how each one looks."""

from __future__ import annotations

from dataclasses import dataclass

from ...i18n import tr


@dataclass(frozen=True)
class Kind:
    """`length` is how long a new one lasts, in seconds; 0 for one that is
    never added from the shelf."""

    id: str
    name: str
    hint: str
    colour: str
    icon: str
    length: float
    # What its segment on the timeline says.
    label: str


KINDS = (
    Kind("cut", tr("Cut"), tr("Remove a stretch"), "#ff6b5e", "scissors", 1.2, tr("Cut")),
    Kind("speed", tr("Speed up"), tr("Play it at 2×"), "#ffb454", "faster", 2.0,
         tr("{times}× speed", times=2)),
    Kind("slow", tr("Slow down"), tr("Play it at ½×"), "#f472b6", "timer", 2.0, tr("½× slow")),
    Kind("zoom", tr("Zoom"), tr("Push in on part of it"), "#a78bfa", "zoom", 2.0, tr("Zoom")),
    Kind("hide", tr("Hide"), tr("Blur part of the frame"), "#5ad1e6", "blur", 2.5, tr("Hide")),
)
# The Snipux Pro feature each needs, where one does.
PRO_KINDS = {"zoom": "close_ups", "speed": "speed_up"}
# Any other mark, on the row only while it is selected, to say when it shows.
_MARK = Kind("mark", tr("Mark"), "", "#b6e34d", "pen", 0.0, tr("Mark"))
_BY_ID = {kind.id: kind for kind in (*KINDS, _MARK)}


def kind_of(kind_id: str) -> Kind:
    return _BY_ID[kind_id]
