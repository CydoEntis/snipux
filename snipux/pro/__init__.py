"""Snipux Pro: which features need a key, and whether this computer has one.

Behind a switch that is off (`switch.ENFORCED`): until it is turned on every
feature is unlocked and nothing here touches the network. docs/design/
pro-licensing.md says how it fits together and what to fill in at launch.

This module and `features`, `licence`, `lemonsqueezy`, `shop` and `switch`
build no widget: `snipux mcp` asks here too. The views are `gate` (the card a
locked feature shows), `badges` and `checking` (asking off the UI thread).
"""

from __future__ import annotations

import socket

from ..i18n import tr
from . import licence
from .features import PRO_FEATURES, is_pro, name_of
from .licence import Licence, Standing
from .switch import is_enforced


def is_unlocked(feature: str) -> bool:
    """Whether `feature` may be used here and now. Always, while Pro is not
    enforced or the feature is free."""
    if not is_enforced() or not is_pro(feature):
        return True
    return licence.load().standing() is Standing.ACTIVE


def is_locked(feature: str) -> bool:
    return not is_unlocked(feature)


def badge_text(feature: str) -> str:
    """"Pro" where `feature` is locked, for a menu row or a settings row;
    empty everywhere else."""
    return tr("Pro") if is_locked(feature) else ""


def computer_name() -> str:
    """What this computer is called in the customer's list of activations."""
    try:
        name = socket.gethostname().split(".")[0]
    except OSError:
        name = ""
    return name or "Snipux"


__all__ = [
    "PRO_FEATURES", "Licence", "Standing", "badge_text", "computer_name",
    "is_enforced", "is_locked", "is_pro", "is_unlocked", "name_of",
]
