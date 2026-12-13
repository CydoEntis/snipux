"""What an answer from Lemon Squeezy changes about the key kept here.

On the UI thread, after `checking.LicenceCall` has brought the answer back:
only the request is made off it.
"""

from __future__ import annotations

import time

from . import licence
from .lemonsqueezy import Answer, Outcome
from .licence import Licence


def remember_activation(key: str, computer: str, answer: Answer, now: float | None = None) -> bool:
    if not answer.ok:
        return False
    now = time.time() if now is None else now
    return licence.save(Licence(key, answer.instance_id, computer, now))


def remember_check(answer: Answer, now: float | None = None) -> Licence:
    """The key as it stands after `answer`. An unanswered check changes
    nothing: `Licence.standing` is what forgives it, for a while."""
    held = licence.load()
    if answer.outcome is Outcome.OK:
        held = held.checked(time.time() if now is None else now)
        licence.save(held)
    elif answer.outcome is Outcome.REFUSED:
        held = held.turned_down(answer.problem)
        licence.save(held)
    return held


def remember_deactivation(answer: Answer) -> bool:
    """Whether the key is gone from here. Kept when Lemon Squeezy could not
    be asked: its place on the key would otherwise be lost to the user."""
    if answer.outcome is Outcome.UNANSWERED:
        return False
    licence.forget()
    return True
