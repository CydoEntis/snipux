"""How pictures are put together."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ..i18n import tr

# More than this and none of them can be made out.
MOST = 9


class Between(Enum):
    """The values are ids as well as the English labels: translated where
    they are shown, never here."""

    NOTHING = "Plain"
    ARROWS = "Arrows"
    NAMES = "Names"


BETWEENS = tuple(Between)


@dataclass(frozen=True)
class Combo:
    stacked: bool = False
    between: Between = Between.NOTHING


def names(count: int) -> list[str]:
    """What each of them is called."""
    if count == 2:
        return [tr("Before"), tr("After")]
    return [str(number + 1) for number in range(count)]
