"""Printing from a windowed-subsystem exe (SNX-100).

A windowed-subsystem process is never handed its parent's console just
because the parent happens to have one -- unlike a console-subsystem
process (plain `python.exe`, or the pip-installed `snipux` console
script), which inherits one automatically. That is exactly why a
windowed build is silent when double-clicked from Explorer (nothing to
inherit -- Explorer has no console either) but *also* silent when run
as `snipux --list-backends` from a terminal, unless it asks that
terminal for its console back itself. `AttachConsole(
ATTACH_PARENT_PROCESS)` is that ask: it succeeds when whatever started
this process had a console (a terminal), and fails when it didn't
(Explorer, a Start Menu/Startup shortcut) -- which is also how this
tells the two cases apart, rather than guessing from `sys.argv`.

`sys.stdout`/`sys.stderr` are reopened against the newly-attached
console's `CONOUT$` device on success -- PyInstaller's windowed
bootloader starts both as `None` (there was no console to hand them a
handle to yet), so a bare `print()` before this point would already
have crashed with an `AttributeError`, not merely gone missing.

Failing to attach is not reported as an error: it means precisely "no
console was available", the double-click/shortcut case this whole
function exists to keep silent. `sys.stdout`/`sys.stderr` are
still pointed at `os.devnull` in that case, not left as `None` --
setup_desktop.py and this module both fall back to a plain `print()`
for dozens of "here's what happened" notes, and every one of those
must have somewhere harmless to write instead of crashing the first
time it runs with nothing attached.

`packaging/windows/snipux.spec` builds that exe, and `app.py`'s `cli()` calls
`reattach_console()` before anything else. A bare function rather than a
`Platform` method because it has to run before `platform.current` is of any
use to anyone -- it is about whether `print()` itself works yet, not about
picking an implementation.
"""

from __future__ import annotations

import ctypes
import os
import sys

# AttachConsole's own pseudo-process-id (winbase.h: `((DWORD)-1)`) meaning
# "the console of whatever process started this one", not a real pid to
# look up.
_ATTACH_PARENT_PROCESS = -1

# The one AttachConsole failure that means "this process already has a
# console of its own" (GetLastError, winerror.h) rather than "there was
# nothing to attach to" -- see reattach_console()'s own docstring for why
# that distinction is the whole point.
_ERROR_ACCESS_DENIED = 5


def reattach_console(*, attach: bool = True) -> None:
    """SNX-100: let a *windowed*-subsystem snipux.exe (see
    `packaging/windows/snipux.spec`'s own comment on why it is built that
    way rather than `console=True`) still print to a terminal it was
    actually launched from, while never popping a console window of its
    own when it wasn't.

    A no-op everywhere but Windows, and a no-op on Windows too when this
    process already has a console of its own (`ERROR_ACCESS_DENIED`,
    e.g. `python -m snipux`, or the pip-installed console script, both of
    which start with a real, already-working console inherited the
    ordinary way) -- `sys.stdout`/`sys.stderr` are already good streams
    there, and reopening them would be redundant at best.

    `attach=False` (#52) never calls `AttachConsole` at all, and only
    fills in a stream that is `None` -- `pythonw`, `snipuxw` and the
    windowed build all start that way. `app._dispatch()` passes it for the
    resident app, which has nothing for a terminal to show and runs until
    Quit: a console it had attached itself to would take it down the
    moment that console closed.
    """
    if sys.platform != "win32":
        return
    if not attach:
        _fill_in_missing_streams()
    elif ctypes.windll.kernel32.AttachConsole(_ATTACH_PARENT_PROCESS):
        sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
        sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    elif ctypes.GetLastError() != _ERROR_ACCESS_DENIED:
        sys.stdout = open(os.devnull, "w")
        sys.stderr = open(os.devnull, "w")


def _fill_in_missing_streams() -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
