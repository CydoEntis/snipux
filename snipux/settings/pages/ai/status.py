"""Where an AI app stands with Snipux. No widgets."""

from __future__ import annotations

CONNECTED = "connected"
# Set up, but to start some other Snipux: one moved, or an older download.
STALE = "stale"
NOT_CONNECTED = "not connected"
# The app is not on this computer, or not where it is looked for.
MISSING = "missing"


class ConnectError(Exception):
    """Connecting or disconnecting did not work; `str()` says why, in a
    sentence for the user."""
