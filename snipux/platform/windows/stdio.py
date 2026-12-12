"""Standard input and output for a windowed exe that was handed pipes.

`snipux mcp` speaks to the AI tool that started it over stdin and stdout, and
that tool starts it with a pipe for each. The installed `snipux.exe` is a
windowed-subsystem build (see `console.py`), and Python makes `sys.stdin` and
`sys.stdout` only from C runtime descriptors it finds valid at start-up -- in
a windowed process they can come up as None even though the pipes the client
passed are the process's standard handles all the same. So they are reopened
from `GetStdHandle`, where the client put them.

Not `reattach_console()`, which every other command goes through: joining the
parent's console would send the protocol to the terminal a client was started
from instead of down the pipe it is reading.

Unverified on a real Windows machine; the tests drive it against fakes.
"""

from __future__ import annotations

import ctypes
import os
import sys

_STD_INPUT_HANDLE = -10
_STD_OUTPUT_HANDLE = -11
_STD_ERROR_HANDLE = -12


def fill_in_standard_pipes() -> None:
    """Point whichever of `sys.stdin`, `sys.stdout` and `sys.stderr` is None
    at the handle the process was started with. One there is no handle for
    stays None, except stderr, which gets `os.devnull`: a note written to it
    must never be what fails. A no-op everywhere but Windows."""
    if sys.platform != "win32":
        return
    if sys.stdin is None:
        sys.stdin = _reopen(_STD_INPUT_HANDLE, "r")
    if sys.stdout is None:
        sys.stdout = _reopen(_STD_OUTPUT_HANDLE, "w")
    if sys.stderr is None:
        sys.stderr = _reopen(_STD_ERROR_HANDLE, "w") or open(os.devnull, "w")


def keep_children_off_stdout() -> None:
    """Hand a program started from here stderr's handle for its output.

    `snipux mcp` points descriptor 1 at stderr so nothing but the protocol
    reaches the client. Windows gives a child the process's standard
    *handles*, not its descriptors, and the C runtime moves the handle with
    the descriptor only in a console program -- not in the windowed exe. A
    no-op everywhere but Windows.
    """
    if sys.platform != "win32":
        return
    _set_std_handle(_STD_OUTPUT_HANDLE, _std_handle(_STD_ERROR_HANDLE))


def _reopen(which: int, mode: str):
    handle = _std_handle(which)
    if not handle or handle == ctypes.c_void_p(-1).value:
        return None
    flags = (os.O_RDONLY if mode == "r" else os.O_WRONLY) | getattr(os, "O_BINARY", 0)
    try:
        descriptor = _descriptor_for(handle, flags)
    except OSError:
        return None
    # Line-buffered for writing: what is said on stderr should be there to read
    # while the server runs, not when it stops.
    buffering = 1 if mode == "w" else -1
    return open(descriptor, mode, encoding="utf-8", errors="replace", buffering=buffering)


def _std_handle(which: int) -> int | None:
    # A prototype of its own: the shared `windll.kernel32.GetStdHandle`
    # returns a C int by default, which cuts a 64-bit handle in half.
    get_std_handle = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_uint32)(
        ("GetStdHandle", ctypes.windll.kernel32)
    )
    return get_std_handle(which & 0xFFFFFFFF)


def _set_std_handle(which: int, handle: int | None) -> None:
    set_std_handle = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint32, ctypes.c_void_p)(
        ("SetStdHandle", ctypes.windll.kernel32)
    )
    set_std_handle(which & 0xFFFFFFFF, handle)


def _descriptor_for(handle: int, flags: int) -> int:
    import msvcrt

    return msvcrt.open_osfhandle(handle, flags)
