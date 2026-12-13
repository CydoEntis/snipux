"""Telling KDE that a desktop entry changed.

KDE reads desktop entries from its own cache, KSycoca, and both KWin's
screenshot check and the shortcut service ask that cache, not the folder.
`kbuildsycoca6` (`kbuildsycoca5` on Plasma 5) brings it up to date, and the
shortcut service picks up what changed when it is.
"""

from __future__ import annotations

import shutil
import subprocess

from ... import log

_BUILDERS = ("kbuildsycoca6", "kbuildsycoca5")
# It rereads every entry on the system; a slow disk takes seconds.
_TIMEOUT_S = 30


def rebuild(run=subprocess.run) -> bool:
    """Whether the cache was rebuilt. Never raises: with no builder, KDE
    notices the change by itself sooner or later, at the latest at login."""
    for builder in _BUILDERS:
        path = shutil.which(builder)
        if path is None:
            continue
        try:
            run([path], capture_output=True, timeout=_TIMEOUT_S, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            log.note(f"Note: {builder} failed: {exc}")
            return False
        return True
    return False
