"""What both requests share."""

from __future__ import annotations

# GitHub rejects requests with no User-Agent outright.
USER_AGENT = "snipux-update-check"


def network_errors() -> tuple[type[BaseException], ...]:
    """What a request can fail with. `HTTPException` is not an `OSError`: a
    reply cut off mid-body (`IncompleteRead`) or a garbled status line
    raises it, and letting it out kills the worker thread before it reports
    -- the tray then says "Checking for updates..." and nothing ever
    follows. (`URLError` is an `OSError`.)

    A function, and `urllib`, `http.client` and `hashlib` imported where
    they are used, because `app` imports this module at startup and
    those three cost it 19 ms of a 150 ms import -- `ssl` and `email`
    among them -- for a request made once a day, off the UI thread.
    """
    import http.client

    return (OSError, http.client.HTTPException)
