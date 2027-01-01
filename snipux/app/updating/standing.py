"""Where updates stand, for Settings to show."""

from __future__ import annotations

import dataclasses

from snipux import __version__, updates
from snipux.app.updating.stages import Offer, Stage, progress_text
from snipux.i18n import tr


@dataclasses.dataclass(frozen=True)
class Standing:
    heading: str
    note: str
    # What pressing the row's button does next, or what is under way.
    button: str
    # The version there is to update to, or empty.
    version: str = ""
    busy: bool = False


def standing(
    stage: Stage | None, version: str, checked_at: str, received: int = 0, total: int = 0
) -> Standing:
    """`checked_at` is the time of the last answer, as the user writes it, and
    `received` of `total` bytes how far a download is."""
    if stage is None:
        have = tr("You have {version}.", version=updates.shown(__version__))
        return Standing(tr("Check for updates"), have, tr("Check now"), version)
    note = progress_text(received, total) if received else stage.detail
    percent = min(100, received * 100 // total) if total else None
    if checked_at and not version and stage.offer is None and not stage.working:
        note = f"{note} " + tr("Last checked at {time}.", time=checked_at)
    return Standing(
        stage.heading, note.strip(), _button(stage, version, percent),
        version, busy=stage.working,
    )


def _button(stage: Stage, version: str, percent: int | None) -> str:
    if stage.working:
        return stage.brief if percent is None else f"{stage.brief} {percent}%"
    if stage.offer in (Offer.UPDATE, Offer.RETRY):
        return stage.offer.label()
    return Offer.UPDATE.label() if version else tr("Check now")
