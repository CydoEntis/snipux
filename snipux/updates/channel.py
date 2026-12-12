"""Which releases someone is offered: stable ones only, or nightlies too.

Nightly builds are published from `dev` as GitHub pre-releases (docs/
releasing.md), which the Releases API's "latest" never returns. So the
stable channel asks for that one release, exactly as before there were
nightlies, and the nightly channel asks for the list and takes whichever
is newest, nightly or stable.
"""

from __future__ import annotations

from ..design import tokens
from .versions import is_newer, is_nightly, sort_key

CHANNELS = tokens.UPDATE_CHANNELS
STABLE, NIGHTLY = CHANNELS


def should_offer(candidate: str, current: str, channel: str) -> bool:
    """Whether a release numbered `candidate` is worth offering to a build
    numbered `current` on `channel`.

    Newer is, on either channel. So is the newest stable release to a
    nightly build on the stable channel, even when its number is lower:
    that is someone who has switched back, and waiting for the next stable
    release to overtake the nightly would leave them on it for weeks.
    """
    if is_newer(candidate, current):
        return True
    if sort_key(candidate) is None:
        return False
    return channel == STABLE and is_nightly(current) and not is_nightly(candidate)

