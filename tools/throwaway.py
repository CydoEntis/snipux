"""For whatever opens Snipux's windows to look at them or to time them: its
settings are in a folder made for it, and never the ones of whoever sits here.

Before anything of `snipux` is imported:

    from tools import throwaway
    throwaway.use()
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def use() -> Path:
    """From here on, and in every process started from this one, another
    settings folder than a temporary one is an error (`config.store`)."""
    home = Path(tempfile.mkdtemp(prefix="snipux-throwaway-"))
    os.environ.update(SNIPUX_THROWAWAY="1", XDG_CONFIG_HOME=str(home))
    return home
