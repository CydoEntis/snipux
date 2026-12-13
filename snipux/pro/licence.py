"""The key this computer holds, and what it is worth today.

No network here: what Lemon Squeezy said last is in `config.json`, and
`standing` reads it against the clock. Asking again is `lemonsqueezy`'s, and
only ever happens off the UI thread (`checking`).
"""

from __future__ import annotations

import enum
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Callable

from ..config import pro as stored

DAY_S = 24 * 60 * 60
# Asked again at most this often.
RECHECK_S = 30 * DAY_S
# Unanswered checks are forgiven for this long after the last answered one:
# a laptop that is offline for a month keeps working.
GRACE_S = 60 * DAY_S


class Standing(enum.Enum):
    NONE = "none"          # no key on this computer
    ACTIVE = "active"
    OFFLINE = "offline"    # not checked for longer than the grace allows
    REFUSED = "refused"    # Lemon Squeezy said the key is no good


@dataclass(frozen=True)
class Licence:
    key: str = ""
    instance_id: str = ""
    # The name this computer was activated under.
    computer: str = ""
    # When Lemon Squeezy last answered, in seconds since the epoch.
    checked_at: float = 0.0
    # What it said, the last time it said no.
    refused: str = ""

    @property
    def is_held(self) -> bool:
        return bool(self.key and self.instance_id)

    def standing(self, now: float | None = None) -> Standing:
        now = time.time() if now is None else now
        if not self.is_held:
            return Standing.NONE
        if self.refused:
            return Standing.REFUSED
        if now - self.checked_at > GRACE_S:
            return Standing.OFFLINE
        return Standing.ACTIVE

    def is_due(self, now: float | None = None) -> bool:
        """Whether to ask Lemon Squeezy again. A `checked_at` in the future
        is a clock that was moved, and is asked about rather than trusted."""
        now = time.time() if now is None else now
        if not self.is_held or self.refused:
            return False
        return now - self.checked_at >= RECHECK_S or self.checked_at > now + DAY_S

    def checked(self, now: float) -> Licence:
        return replace(self, checked_at=now, refused="")

    def turned_down(self, why: str) -> Licence:
        return replace(self, refused=why)


_listeners: list[Callable[[], None]] = []


def listen(callback: Callable[[], None]) -> None:
    """`callback` runs after every change this module writes."""
    _listeners.append(callback)


def load(config_dir: Path | None = None) -> Licence:
    return Licence(**stored.load_pro_licence(config_dir))


def save(licence: Licence, config_dir: Path | None = None) -> bool:
    saved = stored.save_pro_licence(asdict(licence), config_dir)
    _tell()
    return saved


def forget(config_dir: Path | None = None) -> bool:
    forgotten = stored.forget_pro_licence(config_dir)
    _tell()
    return forgotten


def _tell() -> None:
    for callback in list(_listeners):
        callback()
