"""Where updates stand, for Settings to show."""

from __future__ import annotations

import dataclasses

from snipux import __version__, updates
from snipux.app.updating.stages import Offer, Stage
from snipux.i18n import tr


@dataclasses.dataclass(frozen=True)
class Standing:
    heading: str
    note: str
    # What pressing the row's button does next.
    button: str
    # The version there is to update to, or empty.
    version: str = ""
    busy: bool = False


def standing(stage: Stage | None, version: str, checked_at: str) -> Standing:
    """`checked_at` is the time of the last answer, as the user writes it."""
    if stage is None:
        have = tr("You have {version}.", version=updates.shown(__version__))
        return Standing(tr("Check for updates"), have, tr("Check now"), version)
    note = stage.detail
    if checked_at and not version and stage.offer is None and not stage.working:
        note = f"{note} " + tr("Last checked at {time}.", time=checked_at)
    return Standing(
        stage.heading, note.strip(), _button(stage, version),
        version, busy=stage.working,
    )


def _button(stage: Stage, version: str) -> str:
    if stage.offer in (Offer.UPDATE, Offer.RETRY):
        return stage.offer.label()
    return Offer.UPDATE.label() if version else tr("Check now")
