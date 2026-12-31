"""What is asked of the programs Snipux starts."""

from __future__ import annotations

import os

# Enough to give way to a window somebody is using.
_NICE = 10


class ProcessOperations:
    def give_way(self, pid: int) -> None:
        """Let the process `pid` have the processor only where nothing on
        screen wants it. Best effort: it runs either way."""
        try:
            os.setpriority(os.PRIO_PROCESS, pid, _NICE)
        except OSError:
            pass
