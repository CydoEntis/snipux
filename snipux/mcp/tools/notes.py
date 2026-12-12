"""Saying on stderr what the server did.

The user's consent is having added `snipux mcp` to their AI tool. This is the
record of what was done with it, where every client shows or logs a server's
stderr. Not a desktop notification: one would sit on the screen for the next
screenshot or the recording it announced to take in.
"""

from __future__ import annotations

import sys


def tell(action: str) -> None:
    if sys.stderr is None:
        return
    try:
        print(f"snipux mcp: {action}", file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass  # a closed stderr; the reply still says what was done
