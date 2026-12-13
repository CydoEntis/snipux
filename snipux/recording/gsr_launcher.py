"""How gpu-screen-recorder is started here: its own binary on `PATH`, or the
Flatpak's command line.

Bazzite and other image-based desktops ship gpu-screen-recorder as the Flatpak
`com.dec05eba.gpu_screen_recorder`, whose command line is its
`gpu-screen-recorder`. Two things differ when it runs that way. The sandbox
has a `/tmp` of its own, so the folder it writes into is handed in with
`--filesystem`. And `flatpak run` becomes bubblewrap, which does not pass a
signal on to what it runs: a SIGINT sent to it ends the sandbox, the recorder
dies unfinished and the MP4 is unplayable. So signals go to the recorder's
own process, found under it in `/proc`.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Callable

FLATPAK_ID = "com.dec05eba.gpu_screen_recorder"
COMMAND = "gpu-screen-recorder"
# What `/proc/<pid>/comm` holds for it: the kernel keeps 15 characters.
_COMM = COMMAND[:15]


def _flatpak_installs() -> tuple[Path, ...]:
    """Where an installed Flatpak app keeps its current version: the
    system's installation and this user's."""
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return (
        Path("/var/lib/flatpak/app") / FLATPAK_ID / "current" / "active",
        data_home / "flatpak" / "app" / FLATPAK_ID / "current" / "active",
    )


class GsrLauncher:
    """Which gpu-screen-recorder there is, and the start of its command."""

    def __init__(
        self,
        which: Callable[[str], str | None] | None = None,
        installed: Callable[[Path], bool] = Path.is_dir,
    ):
        self._which = which or shutil.which
        self._installed = installed

    def native(self) -> str | None:
        return self._which(COMMAND)

    def flatpak(self) -> str | None:
        """`flatpak`'s path, where the Flatpak is installed and it can run."""
        flatpak = self._which("flatpak")
        if flatpak is None:
            return None
        if not any(self._installed(path) for path in _flatpak_installs()):
            return None
        return flatpak

    def found(self) -> bool:
        return self.native() is not None or self.flatpak() is not None

    def is_flatpak(self) -> bool:
        return self.native() is None and self.flatpak() is not None

    def prefix(self, writes_into: Path) -> list[str] | None:
        """The command up to gpu-screen-recorder's own arguments; None
        where there is none. `writes_into` is the folder its output goes
        in, which the Flatpak's sandbox is given."""
        native = self.native()
        if native is not None:
            return [native]
        flatpak = self.flatpak()
        if flatpak is None:
            return None
        return [
            flatpak, "run", f"--command={COMMAND}",
            f"--filesystem={writes_into}", FLATPAK_ID,
        ]


def send_signal(process, number: int, flatpak: bool) -> None:
    """Send `number` to the recorder `process` started -- through the
    sandbox, for the Flatpak's, whose own process would only die of it."""
    if not flatpak:
        process.send_signal(number)
        return
    os.kill(recorder_pid(process.pid), number)


def recorder_pid(pid: int, proc: Path = Path("/proc")) -> int:
    """The gpu-screen-recorder process at or under `pid`: `pid` itself for
    the native one, its descendant inside the sandbox for the Flatpak's.
    `pid` when none is found, so a signal still goes somewhere."""
    children = _children(proc)
    waiting = [pid]
    while waiting:
        current = waiting.pop(0)
        if _comm(proc, current) == _COMM:
            return current
        waiting.extend(children.get(current, []))
    return pid


def _children(proc: Path) -> dict[int, list[int]]:
    found: dict[int, list[int]] = {}
    try:
        entries = [entry for entry in proc.iterdir() if entry.name.isdigit()]
    except OSError:
        return found
    for entry in entries:
        parent = _parent(entry)
        if parent is not None:
            found.setdefault(parent, []).append(int(entry.name))
    return found


def _parent(entry: Path) -> int | None:
    """The fourth field of `stat`, after the name, which may hold spaces
    and brackets of its own -- hence from the last ')'."""
    try:
        text = (entry / "stat").read_text(encoding="utf-8", errors="replace")
        return int(text[text.rindex(")") + 2 :].split()[1])
    except (OSError, ValueError, IndexError):
        return None


def _comm(proc: Path, pid: int) -> str:
    try:
        return (proc / str(pid) / "comm").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
