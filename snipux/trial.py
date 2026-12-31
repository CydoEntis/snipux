"""Trying a Snipux out beside the one that is installed.

`SNIPUX_TRIAL=1` keeps this one to itself: settings in a folder of its own, a
place of its own to listen, nothing written to the Start menu or to what
starts at login, and nothing asked of the network by itself. The installed
one is as it was once this one is closed.

Only the standard library: `handoff` reads it before Qt is loaded.
"""

from __future__ import annotations

import os

VARIABLE = "SNIPUX_TRIAL"


def is_on() -> bool:
    return os.environ.get(VARIABLE) == "1"
